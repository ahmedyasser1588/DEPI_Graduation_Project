from fastapi import APIRouter, Depends

from app.controllers import KnowledgeController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import RAGQueryRequest, RAGQueryResponse, SearchRequest

nlp_router = APIRouter(
    prefix="/api/v1/nlp",
    tags=["NLP & Multi-Tenant RAG"],
)


@nlp_router.post("/index/search/{workspace_id}")
async def search_index(
    workspace_id: str,
    request: SearchRequest,
    current_user: User = Depends(get_current_user),
):
    """Tenant-isolated semantic + keyword vector search across workspace documents."""
    return await KnowledgeController.search_knowledge(workspace_id, current_user, request)


@nlp_router.post("/index/answer/{workspace_id}", response_model=RAGQueryResponse)
async def answer_rag_question(
    workspace_id: str,
    request: RAGQueryRequest,
    current_user: User = Depends(get_current_user),
):
    """Tenant-isolated end-to-end RAG answer grounded in workspace Knowledge Base."""
    return await KnowledgeController.answer_question(workspace_id, current_user, request)
