from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class PushRequest(BaseModel):
    page_size: int = Field(default=50, description="Batch size for vector ingestion")
    do_reset: bool = Field(default=False, description="Reset vector collection before ingestion")


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Semantic search query text")
    limit: int = Field(default=5, ge=1, le=20, description="Maximum number of chunks to retrieve")
    strategy: Optional[str] = Field(default=None, description="Retrieval strategy: hybrid, rerank, mmr, similarity, bm25")


class SearchResultItem(BaseModel):
    content: str
    metadata: Dict[str, Any]


class RAGQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, description="User query / question for RAG")
    limit: int = Field(default=5, ge=1, le=20, description="Number of context passages to retrieve")
    strategy: Optional[str] = Field(default=None, description="Retrieval strategy override")


class RAGQueryResponse(BaseModel):
    signal: str
    answer: str
    sources: List[Dict[str, Any]]
    total_sources: int


class RAGEvalCase(BaseModel):
    question: str = Field(..., min_length=2)
    expected_keywords: List[str] = Field(default_factory=list)


class RAGEvalRequest(BaseModel):
    cases: Optional[List[RAGEvalCase]] = Field(
        default=None,
        description="Optional custom workspace test cases; falls back to golden benchmark if omitted",
    )
    strategy: Optional[str] = Field(default=None, description="hybrid, rerank, mmr, similarity, or bm25")
    top_k: int = Field(default=4, ge=1, le=20)
    run_generation: bool = Field(default=False, description="Also evaluate full LLM answer generation")
