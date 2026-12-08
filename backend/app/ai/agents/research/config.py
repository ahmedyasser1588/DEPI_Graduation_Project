"""Bounded research budgets. Existing project LLM factory selects the provider."""
from pydantic import BaseModel, Field

class ResearchConfig(BaseModel):
    temperature: float = Field(0.2, ge=0, le=1)
    max_tokens: int = Field(4096, ge=1024, le=8192)
    max_queries: int = Field(5, ge=1, le=8)
    results_per_query: int = Field(5, ge=1, le=10)
    max_sources: int = Field(16, ge=1, le=30)
    max_parallel_searches: int = Field(3, ge=1, le=5)
    search_timeout: float = Field(40, gt=0, le=120)
    rag_timeout: float = Field(20, gt=0, le=120)
    model_timeout: float = Field(90, gt=0, le=180)

research_config = ResearchConfig()
