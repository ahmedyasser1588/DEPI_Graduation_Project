"""
Auto-Indexing Service (Brand Memory, Approved Deliverables & Chat Facts)
-------------------------------------------------------------------------
Closes the loop between conversational work and semantic RAG retrieval:
1. `BrandMemory` entries -> automatically chunked & indexed into ChromaDB (`memory_<id>`).
2. `APPROVED` `Deliverable` artifacts -> automatically indexed into ChromaDB (`deliverable_<id>`).
3. Explicit durable founder updates in chat (pricing changes, audience pivots, policies)
   -> automatically persisted as `BrandMemory` and semantically indexed.
"""

import logging
import re
from typing import Optional
from beanie import PydanticObjectId
from langchain_core.documents import Document

from app.models.deliverable import Deliverable
from app.models.memory import BrandMemory
from app.rag.ingestion.chunker import chunk_documents

logger = logging.getLogger(__name__)

_FACT_TRIGGER_PATTERNS = [
    (
        "pricing",
        re.compile(
            r"(?:غيرنا\s+سعر|زودنا\s+سعر|قللنا\s+سعر|السعر\s+الجديد|سعر\s+الباقة|سعرنا\s+بقى|"
            r"changed\s+(?:our\s+)?pric|new\s+pric(?:e|ing)|raised\s+pric|updated\s+(?:our\s+)?pric|price\s+is\s+now)",
            re.IGNORECASE,
        ),
    ),
    (
        "target_market",
        re.compile(
            r"(?:جمهورنا\s+المستهدف|الفئة\s+المستهدفة|العميل\s+المستهدف|target\s+audience\s+(?:is|changed)|ideal\s+customer\s+is)",
            re.IGNORECASE,
        ),
    ),
    (
        "guidelines",
        re.compile(
            r"(?:سياستنا\s+الجديدة|سياسة\s+الاسترجاع|قواعد\s+البراند|احفظ\s+المعلومة|تذكر\s+أن|خلي\s+عندك\s+معلومة|"
            r"remember\s+that|save\s+(?:this\s+)?(?:to|in)\s+memory|our\s+new\s+policy|brand\s+guideline)",
            re.IGNORECASE,
        ),
    ),
]


def _memory_doc_id(memory_id: Any) -> str:
    return f"memory_{memory_id}"


def _deliverable_doc_id(deliv_id: Any) -> str:
    return f"deliverable_{deliv_id}"


async def index_brand_memory(memory: BrandMemory) -> int:
    """Indexes or re-indexes a BrandMemory document into ChromaDB under its workspace scope."""
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import create_vector_store, delete_document_chunks

    ws_id = str(memory.workspace_id)
    doc_id = _memory_doc_id(memory.id)
    delete_document_chunks(document_id=doc_id, workspace_id=ws_id)

    tags_line = f"Tags: {', '.join(memory.tags)}\n" if memory.tags else ""
    text = (
        f"Brand Memory: {memory.title}\n"
        f"Category: {memory.category}\n"
        f"{tags_line}\n"
        f"{memory.content.strip()}"
    )
    lc_doc = Document(
        page_content=text,
        metadata={
            "workspace_id": ws_id,
            "document_id": doc_id,
            "source": f"brand_memory:{memory.title}",
            "title": memory.title,
            "type": "brand_memory",
            "section": f"Brand Memory ({memory.category})",
        },
    )
    chunks = chunk_documents([lc_doc], inject_context=True)
    if chunks:
        create_vector_store(chunks)
        invalidate_bm25_cache()

    if not memory.chroma_indexed:
        memory.chroma_indexed = True
        await memory.save()
    return len(chunks)


async def remove_indexed_brand_memory(memory: BrandMemory) -> int:
    """Purges ChromaDB vector chunks when a BrandMemory is deleted."""
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import delete_document_chunks

    removed = delete_document_chunks(
        document_id=_memory_doc_id(memory.id),
        workspace_id=str(memory.workspace_id),
    )
    if removed > 0:
        invalidate_bm25_cache()
    return removed


async def index_approved_deliverable(deliv: Deliverable) -> int:
    """Indexes an approved Deliverable into ChromaDB so agents learn from past approved work."""
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import create_vector_store, delete_document_chunks

    ws_id = str(deliv.workspace_id)
    doc_id = _deliverable_doc_id(deliv.id)
    delete_document_chunks(document_id=doc_id, workspace_id=ws_id)

    dtype = deliv.deliverable_type.value if hasattr(deliv.deliverable_type, "value") else str(deliv.deliverable_type)
    code = deliv.tracking_code or str(deliv.id)
    text = (
        f"Approved Deliverable [{code}]: {deliv.title}\n"
        f"Type: {dtype}\n"
        f"Summary: {deliv.summary}\n\n"
        f"{deliv.content_markdown.strip()}"
    )
    lc_doc = Document(
        page_content=text,
        metadata={
            "workspace_id": ws_id,
            "document_id": doc_id,
            "source": f"deliverable:{code}",
            "title": f"[{code}] {deliv.title}",
            "type": "approved_deliverable",
            "section": f"Approved Deliverable ({dtype})",
        },
    )
    chunks = chunk_documents([lc_doc], inject_context=True)
    if chunks:
        create_vector_store(chunks)
        invalidate_bm25_cache()
    return len(chunks)


async def remove_indexed_deliverable(deliv: Deliverable) -> int:
    """Removes deliverable chunks from ChromaDB if unapproved or deleted."""
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import delete_document_chunks

    removed = delete_document_chunks(
        document_id=_deliverable_doc_id(deliv.id),
        workspace_id=str(deliv.workspace_id),
    )
    if removed > 0:
        invalidate_bm25_cache()
    return removed


def detect_durable_chat_fact(user_prompt: str) -> Optional[dict]:
    """Deterministically detects explicit founder updates worth storing as durable BrandMemory."""
    cleaned = (user_prompt or "").strip()
    if len(cleaned) < 15 or len(cleaned) > 1500:
        return None
    # Ignore pure questions unless they clearly state a fact update first
    for category, pattern in _FACT_TRIGGER_PATTERNS:
        if pattern.search(cleaned):
            short_title = cleaned[:72].rstrip(".,!? ")
            return {
                "category": category,
                "title": f"Auto-captured {category}: {short_title}",
                "content": cleaned,
                "tags": ["auto_captured", "chat_fact", category],
            }
    return None


async def extract_and_index_chat_facts(
    workspace_id: PydanticObjectId,
    user_prompt: str,
) -> Optional[BrandMemory]:
    """Saves explicit founder updates from chat into BrandMemory and indexes them in ChromaDB."""
    fact = detect_durable_chat_fact(user_prompt)
    if not fact:
        return None

    mem = BrandMemory(
        workspace_id=workspace_id,
        title=fact["title"],
        content=fact["content"],
        category=fact["category"],
        tags=fact["tags"],
    )
    await mem.insert()
    try:
        await index_brand_memory(mem)
    except Exception as exc:
        logger.warning("Failed indexing auto-captured BrandMemory %s: %s", mem.id, exc)
    return mem
