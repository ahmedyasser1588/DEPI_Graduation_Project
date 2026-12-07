import io
import json
import logging
import zipfile
from pathlib import Path
from typing import List, Dict, Any, Optional
from xml.etree import ElementTree as ET
from langchain_core.documents import Document
from langchain_community.document_loaders import DirectoryLoader, TextLoader, PyPDFLoader
from app.rag.configuration.settings import settings

logger = logging.getLogger(__name__)


def inspect_documents(docs: List[Document], min_length: int = 10) -> Dict[str, Any]:
    """Inspect loaded documents for quality, reporting empty or suspicious docs."""
    empty_docs = 0
    suspicious_docs = 0

    for doc in docs:
        content = doc.page_content.strip()
        if not content:
            empty_docs += 1
        elif len(content) < min_length:
            suspicious_docs += 1

    return {
        "total_docs": len(docs),
        "empty_docs": empty_docs,
        "suspicious_docs": suspicious_docs,
    }


def _load_metadata_map() -> Dict[str, Dict[str, Any]]:
    """Loads document metadata indexed by document_id from metadata_path."""
    if not settings.metadata_path.exists():
        return {}

    try:
        with open(settings.metadata_path, "r", encoding="utf-8") as f:
            metadata_list = json.load(f)
            return {
                item["document_id"]: item
                for item in metadata_list
                if "document_id" in item
            }
    except Exception as e:
        logger.warning(f"Failed to read metadata file {settings.metadata_path}: {e}")
        return {}


def load_documents(filter_empty: bool = True) -> List[Document]:
    """Loads all TXT, PDF, and Markdown documents, enriches with metadata, and inspects quality."""
    documents: List[Document] = []

    txt_loader = DirectoryLoader(
        str(settings.data_dir),
        loader_cls=TextLoader,
        glob="**/*.txt",
        show_progress=True,
    )

    pdf_loader = DirectoryLoader(
        str(settings.data_dir),
        loader_cls=PyPDFLoader,
        glob="**/*.pdf",
        show_progress=True,
    )

    md_loader = DirectoryLoader(
        str(settings.data_dir),
        loader_cls=TextLoader,
        glob="**/*.md",
        show_progress=True,
    )

    documents.extend(txt_loader.load())
    documents.extend(pdf_loader.load())
    documents.extend(md_loader.load())

    metadata_map = _load_metadata_map()
    valid_documents: List[Document] = []

    for doc in documents:
        content = doc.page_content.strip()
        if filter_empty and not content:
            continue

        source_path = doc.metadata.get("source", "")
        doc_id = Path(source_path).stem if source_path else ""

        if doc_id in metadata_map:
            for key, val in metadata_map[doc_id].items():
                doc.metadata[key] = val
        elif doc_id:
            doc.metadata["document_id"] = doc_id

        valid_documents.append(doc)

    stats = inspect_documents(valid_documents)
    logger.info(f"Loaded {len(valid_documents)} documents. Stats: {stats}")

    return valid_documents


def _register_uploaded_metadata(doc_id: str, title: str, source_format: str):
    """Registers new uploaded document metadata into documents.json."""
    if not settings.metadata_path.exists():
        return
    try:
        with open(settings.metadata_path, "r", encoding="utf-8") as f:
            metadata_list = json.load(f)

        existing_ids = {item.get("document_id") for item in metadata_list}
        if doc_id not in existing_ids:
            metadata_list.append({
                "document_id": doc_id,
                "title": title,
                "type": "uploaded_doc",
                "version": "1.0",
                "language": "en",
                "section": "User Uploads",
                "source_format": source_format,
            })
            with open(settings.metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata_list, f, indent=2)
            logger.info(f"Registered {doc_id} into {settings.metadata_path}")
    except Exception as e:
        logger.warning(f"Could not update metadata file: {e}")


def _load_docx_documents(file_path: Path) -> List[Document]:
    """Extracts paragraphs and tables from a .docx file with a stdlib ZIP/XML fallback."""
    try:
        import docx  # type: ignore

        doc = docx.Document(str(file_path))
        blocks: List[str] = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
        combined = "\n".join(blocks).strip()
        return [Document(page_content=combined, metadata={"page": 1})] if combined else []
    except ImportError:
        pass

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    blocks = []
    with zipfile.ZipFile(str(file_path)) as zf:
        if "word/document.xml" not in zf.namelist():
            return []
        root = ET.fromstring(zf.read("word/document.xml"))
        for p in root.iter(f"{ns}p"):
            texts = [t.text for t in p.iter(f"{ns}t") if t.text]
            line = "".join(texts).strip()
            if line:
                blocks.append(line)
    combined = "\n".join(blocks).strip()
    return [Document(page_content=combined, metadata={"page": 1})] if combined else []


def _ocr_image_bytes(image_bytes: bytes) -> str:
    """
    Runs OCR on scanned PDF image bytes using RapidOCR, Tesseract, or Vision LLM
    when configured, failing gracefully to empty string if no OCR backend exists.
    """
    # 1. RapidOCR (lightweight ONNX offline OCR)
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
        import numpy as np  # type: ignore
        from PIL import Image

        ocr = RapidOCR()
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        result, _ = ocr(np.array(img))
        if result:
            lines = [item[1] for item in result if len(item) >= 2 and item[1]]
            text = "\n".join(lines).strip()
            if text:
                return text
    except Exception:
        pass

    # 2. Tesseract OCR
    try:
        import pytesseract  # type: ignore
        from PIL import Image

        img = Image.open(io.BytesIO(image_bytes))
        text = pytesseract.image_to_string(img, lang="ara+eng")
        if text and text.strip():
            return text.strip()
    except Exception:
        pass

    # 3. Multimodal Vision LLM fallback (OpenAI / Google if API key configured)
    try:
        import base64
        from app.core.config import settings as app_settings

        if app_settings.OPENAI_API_KEY and app_settings.OPENAI_API_KEY.strip():
            import httpx

            b64 = base64.b64encode(image_bytes).decode("ascii")
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {app_settings.OPENAI_API_KEY.strip()}"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "Transcribe all readable text in this document page verbatim (Arabic or English)."},
                                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                            ],
                        }
                    ],
                    "max_tokens": 1500,
                },
                timeout=25.0,
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"]
                if content and content.strip():
                    return content.strip()
    except Exception:
        pass

    return ""


def _load_pdf_with_ocr_fallback(file_path: Path) -> List[Document]:
    """
    Loads text pages via PyPDFLoader and applies OCR fallback to any scanned page
    that yields little/no selectable text while containing embedded page images.
    """
    loader = PyPDFLoader(str(file_path))
    docs = loader.load()

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(file_path))
        by_page: Dict[int, Document] = {}
        for d in docs:
            p_idx = int(d.metadata.get("page", 0))
            by_page[p_idx] = d

        for page_idx, page in enumerate(reader.pages):
            existing_doc = by_page.get(page_idx)
            existing_text = existing_doc.page_content.strip() if existing_doc else ""
            if len(existing_text) >= 25:
                continue

            images = getattr(page, "images", []) or []
            if not images:
                continue

            ocr_parts: List[str] = []
            for img_obj in images[:4]:
                raw_img = getattr(img_obj, "data", None)
                if raw_img:
                    ocr_text = _ocr_image_bytes(raw_img)
                    if ocr_text:
                        ocr_parts.append(ocr_text)

            if ocr_parts:
                combined_ocr = "\n".join(ocr_parts).strip()
                if existing_doc is not None:
                    existing_doc.page_content = (existing_text + "\n" + combined_ocr).strip()
                    existing_doc.metadata["ocr_applied"] = True
                else:
                    docs.append(
                        Document(
                            page_content=combined_ocr,
                            metadata={"source": str(file_path), "page": page_idx, "ocr_applied": True},
                        )
                    )
    except Exception as exc:
        logger.debug("PDF OCR inspection skipped for %s: %s", file_path.name, exc)

    return docs


def _read_text_with_fallback(file_path: Path) -> str:
    """Reads TXT/MD/CSV files safely across UTF-8 BOM, UTF-8, UTF-16, Windows Arabic (cp1256), and Latin-1."""
    raw = file_path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1256", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if "\x00" not in text:
                return text
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def load_workspace_file(
    file_path: Path,
    workspace_id: str,
    document_id: str,
    original_filename: str,
) -> List[Document]:
    """
    Loads a single saved workspace file (PDF with OCR fallback, TXT, MD, CSV, or DOCX)
    and tags every Document with strict multi-tenant `workspace_id` and `document_id`.
    """
    ext = Path(original_filename).suffix.lower()
    title = Path(original_filename).stem.replace("_", " ").replace("-", " ")

    if ext == ".pdf":
        loaded_docs = _load_pdf_with_ocr_fallback(file_path)
    elif ext in {".txt", ".md", ".csv"}:
        text_content = _read_text_with_fallback(file_path)
        loaded_docs = (
            [Document(page_content=text_content, metadata={"source": str(file_path)})]
            if text_content.strip()
            else []
        )
    elif ext == ".docx":
        loaded_docs = _load_docx_documents(file_path)
    else:
        raise ValueError(f"Unsupported file format: {ext}")

    valid_docs: List[Document] = []
    for doc in loaded_docs:
        if not doc.page_content or not doc.page_content.strip():
            continue
        doc.metadata["workspace_id"] = str(workspace_id)
        doc.metadata["document_id"] = str(document_id)
        doc.metadata["source"] = original_filename
        doc.metadata["title"] = title
        doc.metadata["type"] = "uploaded_doc"
        doc.metadata["section"] = "Knowledge Base"
        doc.metadata["source_format"] = ext.lstrip(".")
        valid_docs.append(doc)

    return valid_docs


def load_uploaded_files(uploaded_files: list) -> List[Document]:
    """Loads and parses files uploaded via Streamlit (PDF, TXT, MD) and registers them in metadata."""
    import tempfile

    documents: List[Document] = []

    for uploaded_file in uploaded_files:
        file_name = uploaded_file.name
        file_ext = Path(file_name).suffix.lower()
        doc_id = Path(file_name).stem
        title = doc_id.replace("_", " ").replace("-", " ")
        fmt = file_ext.replace(".", "")

        with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as tmp_file:
            tmp_file.write(uploaded_file.getvalue())
            tmp_path = tmp_file.name

        try:
            if file_ext == ".pdf":
                loader = PyPDFLoader(tmp_path)
                loaded_docs = loader.load()
            elif file_ext in [".txt", ".md"]:
                loader = TextLoader(tmp_path, encoding="utf-8")
                loaded_docs = loader.load()
            else:
                logger.warning(f"Unsupported file format: {file_ext}")
                continue

            for doc in loaded_docs:
                doc.metadata["source"] = file_name
                doc.metadata["document_id"] = doc_id
                doc.metadata["title"] = title
                doc.metadata["type"] = "uploaded_doc"
                doc.metadata["section"] = "User Uploads"
                doc.metadata["source_format"] = fmt
                documents.append(doc)

            _register_uploaded_metadata(doc_id, title, fmt)

        except Exception as e:
            logger.error(f"Error loading uploaded file {file_name}: {e}")
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    return [doc for doc in documents if doc.page_content.strip()]

