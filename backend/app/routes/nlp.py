from fastapi import APIRouter, Depends

from app.controllers import KnowledgeController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import RAGEvalRequest, RAGQueryRequest, RAGQueryResponse, SearchRequest
from app.services.evaluation import EvaluationService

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


@nlp_router.post("/evaluate/{workspace_id}")
async def evaluate_workspace_rag(
    workspace_id: str,
    request: RAGEvalRequest,
    current_user: User = Depends(get_current_user),
):
    """Run quantitative RAG retrieval metrics (Hit Rate, MRR, Coverage) for this workspace."""
    return await KnowledgeController.evaluate_rag(workspace_id, current_user, request)


@nlp_router.get("/evaluate/agents/benchmark")
async def run_sales_agent_benchmark():
    """Run the deterministic benchmark suite for Karim (Sales Agent) and log scores to Langfuse."""
    return EvaluationService.evaluate_sales_agent()
