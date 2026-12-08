"""
RAG Retrieval Tool
------------------
Wraps the hybrid retriever (`app.rag.retrivar.retriver`) into a LangChain tool and
reusable multi-tenant helper for retrieving:
1. Private workspace brand documents, crawled website pages, and auto-indexed memory/deliverables.
2. Specialist Admin Global Playbooks (`global_agent_<catalog_id>`).

Uses separate Brand vs Global quotas so neither source crowds out the other, and enforces
workspace isolation via `active_workspace_id_ctx`.
"""

import logging
from contextvars import ContextVar
from typing import Optional, Dict, Any, List
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.rag.configuration.runtime_policy import get_runtime_rag_policy

logger = logging.getLogger(__name__)

# Scopes tool-based RAG calls to the active tenant workspace and active AI specialist catalog ID
active_workspace_id_ctx: ContextVar[Optional[str]] = ContextVar(
    "active_workspace_id_ctx", default=None
)
active_agent_catalog_id_ctx: ContextVar[Optional[str]] = ContextVar(
    "active_agent_catalog_id_ctx", default=None
)
active_turn_sources_ctx: ContextVar[Optional[List[Dict[str, Any]]]] = ContextVar(
    "active_turn_sources_ctx", default=None
)


def record_turn_source(
    *,
    title: str,
    url: Optional[str] = None,
    kind: str = "rag_file",
    document_id: Optional[str] = None,
    catalog_id: Optional[str] = None,
    snippet: str = "",
) -> None:
    """Records a deduplicated source citation for the current chat turn if tracking is active."""
    bucket = active_turn_sources_ctx.get()
    if bucket is None or len(bucket) >= 10:
        return
    clean_title = (title or url or document_id or "Source").strip()
    clean_url = (url or "").strip() or None
    dedupe_key = (clean_url or str(document_id or clean_title)).lower()
    for existing in bucket:
        ex_key = (existing.get("url") or existing.get("document_id") or existing.get("title") or "").lower()
        if ex_key == dedupe_key:
            return
    bucket.append(
        {
            "title": clean_title[:140],
            "url": clean_url,
            "kind": kind,
            "document_id": str(document_id) if document_id else None,
            "catalog_id": str(catalog_id) if catalog_id else None,
            "snippet": " ".join((snippet or "").split())[:240],
        }
    )


def build_rag_scope_filter(
    workspace_id: Optional[str] = None,
    catalog_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Builds a Chroma/BM25 metadata filter combining the user's private workspace
    and/or the specialist agent's Admin Global RAG Vault (`global_agent_<catalog_id>`).
    """
    effective_workspace_id = workspace_id or active_workspace_id_ctx.get()
    effective_catalog_id = catalog_id or active_agent_catalog_id_ctx.get()
    scopes: List[str] = []
    if effective_workspace_id:
        scopes.append(str(effective_workspace_id))
    if effective_catalog_id:
        scopes.append(f"global_agent_{effective_catalog_id}")

    if not scopes:
        return None
    if len(scopes) == 1:
        return {"workspace_id": scopes[0]}
    return {"workspace_id": {"$in": scopes}}


_CACHED_RAG_SERVICE: Optional[Any] = None


def _get_rag_service():
    """Returns patched RAGService in tests, or a cached singleton in production (lazy LLM)."""
    global _CACHED_RAG_SERVICE
    from app.rag import RAGService

    if isinstance(RAGService, type) and getattr(RAGService, "__module__", "").startswith("app.rag"):
        if _CACHED_RAG_SERVICE is None:
            _CACHED_RAG_SERVICE = RAGService()
        return _CACHED_RAG_SERVICE
    return RAGService()


def _filter_docs_by_allowed_scopes(
    docs: List[Any],
    effective_workspace_id: Optional[str],
    effective_catalog_id: Optional[str],
) -> List[Any]:
    """Defense-in-depth tenant filter: discards any chunk carrying a mismatched workspace_id."""
    allowed_scopes: set[str] = set()
    if effective_workspace_id:
        allowed_scopes.add(str(effective_workspace_id))
    if effective_catalog_id:
        allowed_scopes.add(f"global_agent_{effective_catalog_id}")

    safe_docs: List[Any] = []
    for doc in docs:
        meta = getattr(doc, "metadata", {}) or {}
        doc_ws = meta.get("workspace_id")
        if doc_ws is not None:
            doc_ws_str = str(doc_ws)
            is_valid = (doc_ws_str in allowed_scopes) or (
                bool(effective_catalog_id) and doc_ws_str.startswith("global_agent_")
            )
            if not is_valid:
                logger.warning(
                    "Discarding cross-tenant RAG chunk (expected %s, got %s).",
                    allowed_scopes,
                    doc_ws_str,
                )
                continue
        safe_docs.append(doc)
    return safe_docs


def _retrieve_scoped_docs(
    query: str,
    scope_value: str,
    top_k: int,
    strategy: Optional[str] = None,
) -> List[Any]:
    """Runs lightweight hybrid retrieval via RAGService without instantiating an LLM."""
    if top_k <= 0:
        return []
    service = _get_rag_service()
    return service.retrieve(
        question=query,
        strategy=strategy,
        top_k=top_k,
        metadata_filter={"workspace_id": scope_value},
    )


def _doc_dedup_key(doc: Any) -> str:
    meta = getattr(doc, "metadata", {}) or {}
    chunk_id = meta.get("chunk_id")
    if chunk_id:
        return str(chunk_id)
    doc_id = meta.get("document_id", "")
    title = meta.get("title", "")
    content = (getattr(doc, "page_content", "") or "")[:120]
    return f"{doc_id}:{title}:{content}"


def _format_retrieved_blocks(docs: List[Any], *, include_origin: bool = False) -> str:
    context_blocks = []
    for i, doc in enumerate(docs, start=1):
        meta = getattr(doc, "metadata", {}) or {}
        title = meta.get("title") or meta.get("source") or meta.get("document_id") or f"Document {i}"
        section = meta.get("section", "General")
        ws_scope = str(meta.get("workspace_id", ""))
        source_type = meta.get("type", "")

        origin_label = ""
        if ws_scope.startswith("global_agent_"):
            origin_label = "Global Agent Playbook"
        elif source_type == "website_crawl":
            origin_label = "Brand Website"
        elif source_type in {"brand_memory", "approved_deliverable"}:
            origin_label = "Brand Memory/Deliverable"
        elif source_type == "structured_dataset_schema":
            origin_label = "Structured Table Schema"
        elif include_origin or ws_scope:
            origin_label = "Brand Workspace"

        if origin_label and (include_origin or ws_scope.startswith("global_agent_") or source_type in {
            "website_crawl", "brand_memory", "approved_deliverable", "structured_dataset_schema"
        }):
            header = f"[Source {i} ({origin_label}): {title} | Section: {section}]"
        else:
            header = f"[Source {i}: {title} | Section: {section}]"
        context_blocks.append(f"{header}\n{doc.page_content.strip()}")
    return "\n\n---\n\n".join(context_blocks)


def query_workspace_knowledge(
    query: str,
    workspace_id: Optional[str] = None,
    limit: Optional[int] = None,
    strategy: Optional[str] = None,
    catalog_id: Optional[str] = None,
) -> str:
    """
    Retrieves relevant text chunks from BOTH the private Brand Workspace and the
    active specialist's Admin Global RAG Vault using separated priority quotas
    so neither source crowds out the other.
    """
    try:
        effective_workspace_id = active_workspace_id_ctx.get() or workspace_id
        effective_catalog_id = catalog_id if catalog_id is not None else active_agent_catalog_id_ctx.get()

        # Fail closed when neither workspace nor specialist catalog scope is present
        if not effective_workspace_id and not effective_catalog_id:
            return "No active workspace scope is available for knowledge retrieval."

        total_limit = int(limit) if limit is not None else get_runtime_rag_policy().rag_top_k
        total_limit = max(1, min(total_limit, 20))

        brand_docs: List[Any] = []
        global_docs: List[Any] = []

        if effective_workspace_id and effective_catalog_id:
            # Guarantee dedicated slots for Brand docs (priority) and Global Agent Playbook
            if total_limit == 1:
                brand_quota, global_quota = 1, 0
            else:
                brand_quota = max(1, (total_limit * 2 + 1) // 3)
                global_quota = max(1, total_limit - brand_quota)

            brand_docs = _retrieve_scoped_docs(
                query=query,
                scope_value=str(effective_workspace_id),
                top_k=total_limit,  # fetch up to total_limit so empty Global can backfill
                strategy=strategy,
            )
            global_docs = _retrieve_scoped_docs(
                query=query,
                scope_value=f"global_agent_{effective_catalog_id}",
                top_k=total_limit,  # fetch up to total_limit so empty Brand can backfill
                strategy=strategy,
            )

            selected: List[Any] = []
            seen: set[str] = set()

            # 1) Take guaranteed Brand quota first
            for d in brand_docs:
                if len(selected) >= brand_quota:
                    break
                key = _doc_dedup_key(d)
                if key not in seen:
                    seen.add(key)
                    selected.append(d)

            # 2) Take guaranteed Global Playbook quota
            global_added = 0
            for d in global_docs:
                if global_added >= global_quota or len(selected) >= total_limit:
                    break
                key = _doc_dedup_key(d)
                if key not in seen:
                    seen.add(key)
                    selected.append(d)
                    global_added += 1

            # 3) Backfill any remaining capacity up to total_limit (Brand priority first)
            for d in brand_docs + global_docs:
                if len(selected) >= total_limit:
                    break
                key = _doc_dedup_key(d)
                if key not in seen:
                    seen.add(key)
                    selected.append(d)

            docs = selected
        elif effective_workspace_id:
            docs = _retrieve_scoped_docs(
                query=query,
                scope_value=str(effective_workspace_id),
                top_k=total_limit,
                strategy=strategy,
            )
        else:
            docs = _retrieve_scoped_docs(
                query=query,
                scope_value=f"global_agent_{effective_catalog_id}",
                top_k=total_limit,
                strategy=strategy,
            )

        if not docs:
            return "No documents have been uploaded for this brand workspace yet."

        docs = _filter_docs_by_allowed_scopes(docs, effective_workspace_id, effective_catalog_id)
        if not docs:
            return "No documents have been uploaded for this brand workspace yet."

        for d in docs:
            meta = getattr(d, "metadata", {}) or {}
            raw_source = str(meta.get("source") or meta.get("url") or "").strip()
            is_http = raw_source.startswith(("http://", "https://"))
            ws_scope = str(meta.get("workspace_id") or "")
            if is_http:
                kind = "rag_web"
            elif ws_scope.startswith("global_agent_"):
                kind = "rag_global"
            else:
                kind = "rag_file"
            record_turn_source(
                title=str(meta.get("title") or raw_source or meta.get("document_id") or "Workspace Document"),
                url=raw_source if is_http else None,
                kind=kind,
                document_id=meta.get("document_id"),
                catalog_id=effective_catalog_id if ws_scope.startswith("global_agent_") else None,
                snippet=getattr(d, "page_content", "") or "",
            )

        return _format_retrieved_blocks(docs, include_origin=bool(effective_catalog_id))

    except Exception as e:
        logger.error(f"Error querying workspace knowledge RAG: {e}", exc_info=True)
        return f"Error retrieving brand knowledge documents: {str(e)}"


class RAGToolInput(BaseModel):
    query: str = Field(
        ...,
        description="The semantic search query, topic, or question to look up in the brand's knowledge base and documents.",
    )
    workspace_id: Optional[str] = Field(
        default=None,
        description="Optional workspace ID (overridden automatically by the active authenticated workspace scope).",
    )
    limit: Optional[int] = Field(
        default=None,
        description="Maximum number of relevant document passages to retrieve (defaults to Admin RAG Top-K setting).",
    )


@tool("query_workspace_knowledge", args_schema=RAGToolInput)
def rag_tool(query: str, workspace_id: Optional[str] = None, limit: Optional[int] = None) -> str:
    """
    Search and retrieve grounded brand guidelines, customer profiles, crawled website pages,
    approved deliverables, and specialist playbooks indexed in ChromaDB.
    """
    return query_workspace_knowledge(query=query, workspace_id=workspace_id, limit=limit)


# Aliases for flexible imports
query_workspace_knowledge_tool = rag_tool

