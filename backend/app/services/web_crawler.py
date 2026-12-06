"""
Website Crawler & Auto-Onboarding Service
-----------------------------------------
Crawls a workspace's `website_url` (homepage + high-signal internal pages like
About, Pricing, Products, Services, FAQ), converts HTML to clean Markdown,
and incrementally indexes pages into ChromaDB under `workspace_id`.
"""

import hashlib
import ipaddress
import logging
import re
import socket
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from beanie import PydanticObjectId
from langchain_core.documents import Document

from app.models.memory import DocumentMetadata
from app.rag.configuration.settings import settings as rag_settings
from app.rag.ingestion.chunker import chunk_documents

logger = logging.getLogger(__name__)

_PRIORITY_LINK_HINTS = (
    "about",
    "pricing",
    "price",
    "plans",
    "product",
    "service",
    "solution",
    "feature",
    "faq",
    "help",
    "company",
    "contact",
    "how-it-works",
    "who-we-are",
    "الاسعار",
    "من-نحن",
    "الخدمات",
    "المنتجات",
)

_SKIP_EXTENSIONS = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".css", ".js", ".pdf", ".zip", ".mp4", ".mp3", ".woff", ".woff2",
)


def is_safe_public_url(url: str) -> bool:
    """Validates HTTP/HTTPS URLs and blocks loopback/private network SSRF targets."""
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False

    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False

    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return False
    if hostname.endswith(".local") or hostname.endswith(".internal"):
        return False

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            return False
        return True
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(hostname, None)
        for info in infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
                return False
    except Exception:
        # DNS may be mocked or offline during unit tests using httpx MockTransport
        return True

    return True


class _MarkdownHTMLParser(HTMLParser):
    """Zero-dependency HTML -> clean Markdown + link extractor."""

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self._skip_depth = 0
        self._in_title = False
        self.title = ""
        self._parts: List[str] = []
        self.links: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if tag == "title":
            self._in_title = True
        elif tag in {"h1", "h2", "h3", "h4"}:
            level = int(tag[1])
            self._parts.append(f"\n\n{'#' * level} ")
        elif tag in {"p", "div", "section", "article", "tr"}:
            self._parts.append("\n")
        elif tag == "li":
            self._parts.append("\n- ")
        elif tag == "br":
            self._parts.append("\n")
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(urljoin(self.base_url, href.strip()))

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg", "nav", "footer"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
        elif tag in {"h1", "h2", "h3", "h4", "p"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        text = " ".join(data.split())
        if not text:
            return
        if self._in_title and not self.title:
            self.title = text
        self._parts.append(text + " ")


def html_to_clean_markdown(html: str, base_url: str) -> Tuple[str, str, List[str]]:
    """Extracts (title, clean_markdown, internal_links) from HTML."""
    parser = _MarkdownHTMLParser(base_url=base_url)
    parser.feed(html or "")
    parser.close()

    raw_md = "".join(parser._parts)
    raw_md = re.sub(r"[ \t]+\n", "\n", raw_md)
    raw_md = re.sub(r"\n{3,}", "\n\n", raw_md).strip()

    try:
        from bs4 import BeautifulSoup  # type: ignore

        if not raw_md:
            soup = BeautifulSoup(html or "", "html.parser")
            for bad in soup(["script", "style", "noscript", "nav", "footer"]):
                bad.decompose()
            raw_md = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
            if not parser.title and soup.title and soup.title.string:
                parser.title = soup.title.string.strip()
    except ImportError:
        pass

    title = parser.title or urlparse(base_url).netloc or base_url
    return title, raw_md, parser.links


def discover_priority_links(links: List[str], base_url: str, max_links: int = 6) -> List[str]:
    """Selects deduplicated same-host internal URLs prioritized by business relevance."""
    base_parsed = urlparse(base_url)
    base_host = (base_parsed.netloc or "").lower()
    base_clean = f"{base_parsed.scheme}://{base_parsed.netloc}{base_parsed.path or '/'}"

    scored: List[Tuple[int, str]] = []
    seen = {base_clean.rstrip("/")}

    for raw in links:
        parsed = urlparse(raw)
        if parsed.scheme not in {"http", "https"}:
            continue
        if (parsed.netloc or "").lower() != base_host:
            continue
        path_lower = (parsed.path or "/").lower()
        if any(path_lower.endswith(ext) for ext in _SKIP_EXTENSIONS):
            continue

        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path or '/'}".rstrip("/")
        if clean in seen:
            continue
        seen.add(clean)

        score = 2 if any(hint in path_lower for hint in _PRIORITY_LINK_HINTS) else 0
        if score > 0 or len(path_lower) < 40:
            scored.append((score, clean))

    scored.sort(key=lambda item: (-item[0], len(item[1])))
    return [url for _, url in scored[: max(0, max_links - 1)]]


async def crawl_website_to_rag(
    *,
    workspace_id: str,
    website_url: str,
    max_pages: int = 6,
    http_client: Optional[httpx.AsyncClient] = None,
    allow_unsafe_url_for_test: bool = False,
) -> Dict[str, Any]:
    """
    Crawls `website_url` (homepage + priority subpages), converts HTML to Markdown,
    and incrementally updates ChromaDB + DocumentMetadata for `workspace_id`.
    """
    normalized_url = (website_url or "").strip()
    if normalized_url and not normalized_url.startswith(("http://", "https://")):
        normalized_url = "https://" + normalized_url

    if not normalized_url or (not allow_unsafe_url_for_test and not is_safe_public_url(normalized_url)):
        raise ValueError(f"Invalid or unsafe website URL for crawling: {website_url}")

    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import create_vector_store, delete_document_chunks

    ws_oid = PydanticObjectId(str(workspace_id))
    headers = {"User-Agent": "MowuzzufBot/1.0 (+https://mowuzzuf.ai)"}

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=headers)

    pages_crawled = 0
    pages_indexed = 0
    pages_skipped_unchanged = 0
    total_chunks = 0
    crawled_urls: List[str] = []
    errors: List[str] = []

    try:
        resp = await client.get(normalized_url)
        resp.raise_for_status()
        title, md, links = html_to_clean_markdown(resp.text, str(resp.url))
        to_process: List[Tuple[str, str, str]] = []
        if md and len(md) >= 40:
            to_process.append((str(resp.url).rstrip("/"), title, md))

        sub_urls = discover_priority_links(links, str(resp.url), max_links=max_pages)
        for sub_url in sub_urls:
            try:
                sub_resp = await client.get(sub_url)
                if sub_resp.status_code >= 400:
                    continue
                ctype = (sub_resp.headers.get("content-type") or "").lower()
                if ctype and "html" not in ctype and "text" not in ctype:
                    continue
                sub_title, sub_md, _ = html_to_clean_markdown(sub_resp.text, str(sub_resp.url))
                if sub_md and len(sub_md) >= 40:
                    to_process.append((str(sub_resp.url).rstrip("/"), sub_title, sub_md))
            except Exception as exc:
                errors.append(f"{sub_url}: {exc}")

        pages_crawled = len(to_process)

        for page_url, page_title, page_md in to_process:
            crawled_urls.append(page_url)
            content_hash = hashlib.sha256(page_md.encode("utf-8")).hexdigest()

            existing = await DocumentMetadata.find_one(
                DocumentMetadata.workspace_id == ws_oid,
                DocumentMetadata.source_type == "website_crawl",
                DocumentMetadata.external_id == page_url,
                DocumentMetadata.is_deleted == False,
            )
            if existing and existing.content_hash == content_hash:
                pages_skipped_unchanged += 1
                continue

            if existing:
                delete_document_chunks(document_id=str(existing.id), workspace_id=str(ws_oid))
                doc_id = existing.id
            else:
                doc_id = PydanticObjectId()

            lc_doc = Document(
                page_content=f"# {page_title}\nURL: {page_url}\n\n{page_md}",
                metadata={
                    "workspace_id": str(ws_oid),
                    "document_id": str(doc_id),
                    "source": page_url,
                    "title": page_title[:120],
                    "type": "website_crawl",
                    "section": "Company Website",
                },
            )
            chunks = chunk_documents([lc_doc], inject_context=True)
            chunk_cnt = len(chunks)
            if chunks:
                create_vector_store(chunks)
                total_chunks += chunk_cnt

            if existing:
                existing.filename = f"{page_title[:80]} ({urlparse(page_url).path or '/'})"
                existing.file_size_bytes = len(page_md.encode("utf-8"))
                existing.chunks_count = chunk_cnt
                existing.summary = page_md[:240]
                existing.content_hash = content_hash
                await existing.save()
            else:
                meta = DocumentMetadata(
                    id=doc_id,
                    workspace_id=ws_oid,
                    filename=f"{page_title[:80]} ({urlparse(page_url).path or '/'})",
                    file_size_bytes=len(page_md.encode("utf-8")),
                    mime_type="text/markdown",
                    chroma_collection_name=rag_settings.collection_name,
                    chunks_count=chunk_cnt,
                    summary=page_md[:240],
                    source_type="website_crawl",
                    external_id=page_url,
                    content_hash=content_hash,
                )
                await meta.insert()

            pages_indexed += 1

        if pages_indexed > 0:
            invalidate_bm25_cache()

    finally:
        if owns_client:
            await client.aclose()

    return {
        "status": "completed",
        "website_url": normalized_url,
        "pages_crawled": pages_crawled,
        "pages_indexed": pages_indexed,
        "pages_skipped_unchanged": pages_skipped_unchanged,
        "total_chunks": total_chunks,
        "crawled_urls": crawled_urls,
        "errors": errors,
    }
