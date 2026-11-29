"""
Sales Agent Configuration
-------------------------
Defines runtime settings for Karim (Sales Specialist & Deal Closer).
Includes model selection, sampling parameters, and RAG retrieval settings.
Supports dynamic model resolution via LLMFactory based on active provider credentials.
"""

from typing import Optional
from pydantic import BaseModel, Field


class SalesAgentConfig(BaseModel):
    """Runtime configuration for Karim's execution."""

    provider: str = Field(
        default="auto",
        description="LLM provider: 'auto', 'groq', 'openai', or 'google'. 'auto' picks based on available API keys in .env"
    )
    model_name: Optional[str] = Field(
        default=None,
        description="Specific model identifier. If None, dynamically resolved by LLMFactory for the active provider"
    )
    fallback_model_name: Optional[str] = Field(
        default=None,
        description="Specific fallback model. If None, dynamically resolved by LLMFactory"
    )
    temperature: float = Field(
        default=0.4,
        ge=0.0,
        le=1.0,
        description="Balanced temperature: persuasive & creative while strictly grounded in facts"
    )
    max_tokens: int = Field(
        default=4096,
        description="Maximum tokens allowed for generation to support comprehensive sales playbooks"
    )
    top_p: float = Field(
        default=0.9,
        description="Nucleus sampling probability"
    )
    enable_rag: bool = Field(
        default=True,
        description="Whether to retrieve workspace brand context from ChromaDB before answering"
    )
    rag_k: int = Field(
        default=4,
        description="Number of relevant brand documents/chunks to retrieve"
    )


# Default singleton instance for easy import
sales_config = SalesAgentConfig()
