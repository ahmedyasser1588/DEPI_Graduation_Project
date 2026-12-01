"""
RAG LLM Provider
----------------
Uses the centralized LLMFactory (`app.ai.llm_factory`) so RAG generation
shares active API keys and resilient model selection across providers.
Falls back to a placeholder ChatGroq instance if no keys are configured
(preserving offline unit test initialization).
"""

import logging
from langchain_groq import ChatGroq
from app.rag.configuration.settings import settings

logger = logging.getLogger(__name__)


def get_llm():
    """Return a configured chat model for RAG generation."""
    try:
        from app.ai.llm_factory import get_llm as get_factory_llm
        return get_factory_llm(temperature=0.2, with_fallback=True)
    except ValueError:
        # Offline / unit test fallback when no provider key is configured
        api_key = settings.llm_api_key or "gsk_test_placeholder_key"
        return ChatGroq(
            api_key=api_key,
            model=settings.llm_model_name,
        )
    except Exception as exc:
        logger.warning("Falling back to default RAG ChatGroq wrapper: %s", exc)
        api_key = settings.llm_api_key or "gsk_test_placeholder_key"
        return ChatGroq(
            api_key=api_key,
            model=settings.llm_model_name,
        )
