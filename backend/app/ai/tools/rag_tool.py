"""
RAG Retrieval Tool
------------------
Wraps the existing RAGService (`app.rag.application.rag_service`) into a LangChain tool
and reusable function for retrieving brand guidelines, customer personas, product details,
and indexed workspace documents from ChromaDB.
"""

import logging
from typing import Optional, Dict, Any, List
from langchain_core.tools import tool
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


def query_workspace_knowledge(
    query: str,
    workspace_id: Optional[str] = None,
    limit: int = 4,
    strategy: Optional[str] = None,
) -> str:
    """
    Retrieves the most relevant text chunks for a given query from workspace brand documents
    indexed in ChromaDB.

    Args:
        query: Search question or topic.
        workspace_id: Optional workspace ID to filter documents belonging to a specific brand.
        limit: Maximum number of chunks to return (default: 4).
        strategy: Retrieval strategy ('hybrid', 'rerank', 'bm25', 'mmr', or None for default).

    Returns:
        Formatted context string containing retrieved document citations and content.
    """
    try:
        # Lazy import RAGService to avoid heavy startup and gRPC DLL overhead
        from app.rag import RAGService

        rag_service = RAGService()
        metadata_filter: Optional[Dict[str, Any]] = None
        if workspace_id:
            metadata_filter = {"workspace_id": str(workspace_id)}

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
            context_blocks.append(
                f"[Source {i}: {title} | Section: {section}]\n{doc.page_content.strip()}"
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
