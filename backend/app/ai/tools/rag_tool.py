"""
RAG Retrieval Tool
------------------
Wraps the existing RAGService (`app.rag.application.rag_service`) into a LangChain tool
and reusable function for retrieving brand guidelines, customer personas, product details,
and indexed workspace documents from ChromaDB.
"""

import logging
from contextvars import ContextVar
from typing import Optional, Dict, Any, List
from langchain_core.tools import tool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Scopes tool-based RAG calls to the active AI specialist's catalog ID (Admin Global RAG)
active_agent_catalog_id_ctx: ContextVar[Optional[str]] = ContextVar(
    "active_agent_catalog_id_ctx", default=None
)


def build_rag_scope_filter(
    workspace_id: Optional[str] = None,
    catalog_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Builds a joint Chroma/BM25 metadata filter combining the user's private workspace
    and the specialist agent's Admin Global RAG Vault (`global_agent_<catalog_id>`).
    """
    effective_catalog_id = catalog_id or active_agent_catalog_id_ctx.get()
    scopes: List[str] = []
    if workspace_id:
        scopes.append(str(workspace_id))
    if effective_catalog_id:
        scopes.append(f"global_agent_{effective_catalog_id}")

    if not scopes:
        return None
    if len(scopes) == 1:
        return {"workspace_id": scopes[0]}
    return {"workspace_id": {"$in": scopes}}


def query_workspace_knowledge(
    query: str,
    workspace_id: Optional[str] = None,
    limit: int = 4,
    strategy: Optional[str] = None,
    catalog_id: Optional[str] = None,
) -> str:
    """
    Retrieves the most relevant text chunks from BOTH the workspace brand documents
    and the active specialist's Admin Global RAG Vault indexed in ChromaDB.
    """
    try:
        # Lazy import RAGService to avoid heavy startup and gRPC DLL overhead
        from app.rag import RAGService

        rag_service = RAGService()
        metadata_filter = build_rag_scope_filter(
            workspace_id=workspace_id,
            catalog_id=catalog_id,
        )

        docs = rag_service.retrieve(
            question=query,
            strategy=strategy,
            top_k=limit,
            metadata_filter=metadata_filter,
        )

        if not docs:
            return "No documents have been uploaded for this brand workspace yet."

        context_blocks = []
        for i, doc in enumerate(docs, start=1):
            title = (
                doc.metadata.get("title")
                or doc.metadata.get("document_id")
                or f"Document {i}"
            )
            section = doc.metadata.get("section", "General")
            ws_scope = str(doc.metadata.get("workspace_id", ""))
            origin = "Global Agent Playbook" if ws_scope.startswith("global_agent_") else "Brand Workspace"
            context_blocks.append(
                f"[Source {i} ({origin}): {title} | Section: {section}]\n{doc.page_content.strip()}"
            )

        return "\n\n---\n\n".join(context_blocks)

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
        description="The unique workspace ID of the brand whose documents should be queried.",
    )
    limit: int = Field(
        default=4,
        description="Maximum number of relevant document passages to retrieve.",
    )


@tool("query_workspace_knowledge", args_schema=RAGToolInput)
def rag_tool(query: str, workspace_id: Optional[str] = None, limit: int = 4) -> str:
    """
    Search and retrieve grounded brand guidelines, customer profiles, product specifications,
    and business documents uploaded to the workspace knowledge base in ChromaDB.
    Use this tool whenever you need specific facts or guidelines about the user's company or brand.
    """
    return query_workspace_knowledge(query=query, workspace_id=workspace_id, limit=limit)


# Aliases for flexible imports
query_workspace_knowledge_tool = rag_tool
