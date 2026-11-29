"""
Unified LLM Provider Factory
-----------------------------
Centralized factory for creating and configuring LangChain chat models across
all AI employees (Karim, Nora, Tarek, Salma, Youssef, Alex).

Supports:
- Explicit provider selection (Groq, OpenAI, Google) via LLMProvider Enum.
- Automatic provider auto-detection from available API keys in .env.
- Built-in LangChain native fallback chaining (`with_fallbacks`) for rate-limit resilience.
"""

import logging
from enum import Enum
from typing import Optional, Union, List, Dict, Any

from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Supported LLM Providers across the AgentSquad AI workforce."""
    GROQ = "groq"
    OPENAI = "openai"
    GOOGLE = "google"
    AUTO = "auto"


class LLMFactory:
    """
    Factory class responsible for instantiating Chat Models with consistent
    hyperparameters and error handling.
    """

    # Default model identifiers per provider
    DEFAULT_MODELS: Dict[LLMProvider, str] = {
        LLMProvider.GROQ: "openai/gpt-oss-120b",
        LLMProvider.OPENAI: "gpt-4o-mini",
        LLMProvider.GOOGLE: "gemini-1.5-pro",
    }

    # Backup / Secondary models for failover
    FALLBACK_MODELS: Dict[LLMProvider, str] = {
        LLMProvider.GROQ: "qwen/qwen3.8-27b",
        LLMProvider.OPENAI: "gpt-3.5-turbo",
        LLMProvider.GOOGLE: "gemini-1.5-flash",
    }

    @classmethod
    def detect_available_provider(cls) -> LLMProvider:
        """Auto-detects the optimal available provider based on configured API keys."""
        if settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip():
            return LLMProvider.GROQ
        if settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip():
            return LLMProvider.OPENAI
        if settings.GOOGLE_API_KEY and settings.GOOGLE_API_KEY.strip():
            return LLMProvider.GOOGLE
        raise ValueError(
            "No LLM credentials detected! Please add GROQ_API_KEY, OPENAI_API_KEY, or GOOGLE_API_KEY in .env"
        )

    @classmethod
    def create(
        cls,
        provider: Optional[Union[LLMProvider, str]] = None,
        model_name: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 4096,
        **kwargs
    ) -> BaseChatModel:
        """
        Creates a single BaseChatModel instance for the requested provider.
        """
        # Resolve provider
        if not provider or provider == LLMProvider.AUTO:
            active_provider = cls.detect_available_provider()
        elif isinstance(provider, str):
            try:
                active_provider = LLMProvider(provider.lower())
            except ValueError:
                active_provider = cls.detect_available_provider()
        else:
            active_provider = provider

        # Resolve model name
        resolved_model = model_name or cls.DEFAULT_MODELS.get(active_provider)

        # 1. Groq Provider
        if active_provider == LLMProvider.GROQ:
            from langchain_groq import ChatGroq
            return ChatGroq(
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
                api_key=settings.GROQ_API_KEY,
                **kwargs
            )

        # 2. OpenAI Provider
        elif active_provider == LLMProvider.OPENAI:
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                model=resolved_model,
                temperature=temperature,
                max_tokens=max_tokens,
                api_key=settings.OPENAI_API_KEY,
                **kwargs
            )

        # 3. Google Gemini Provider
        elif active_provider == LLMProvider.GOOGLE:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                return ChatGoogleGenerativeAI(
                    model=resolved_model,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                    google_api_key=settings.GOOGLE_API_KEY,
                    **kwargs
                )
            except ImportError:
                logger.warning("langchain-google-genai not installed. Falling back to Groq.")
                return cls.create(provider=LLMProvider.GROQ, temperature=temperature, max_tokens=max_tokens, **kwargs)

        raise ValueError(f"Unsupported LLM provider: {active_provider}")

    @classmethod
    def create_resilient(
        cls,
        primary_provider: Optional[Union[LLMProvider, str]] = None,
        primary_model: Optional[str] = None,
        temperature: float = 0.4,
        max_tokens: int = 4096,
        **kwargs
    ) -> BaseChatModel:
        """
        Creates an LLM with native LangChain automatic failover.
        If primary model encounters 429 rate limits or network issues,
        the request automatically switches to the secondary fallback model.
        """
        primary_llm = cls.create(
            provider=primary_provider,
            model_name=primary_model,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs
        )

        # Build list of potential fallbacks
        fallbacks: List[BaseChatModel] = []

        # If primary is Groq, fallback to secondary Groq model, then OpenAI
        try:
            if settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip():
                fallbacks.append(cls.create(provider=LLMProvider.OPENAI, temperature=temperature, max_tokens=max_tokens))
        except Exception:
            pass

        # If primary has a secondary model on the same provider
        try:
            resolved_provider = cls.detect_available_provider() if not primary_provider else LLMProvider(str(primary_provider).lower())
            alt_model = cls.FALLBACK_MODELS.get(resolved_provider)
            if alt_model and alt_model != primary_model:
                fallbacks.append(cls.create(provider=resolved_provider, model_name=alt_model, temperature=temperature, max_tokens=max_tokens))
        except Exception:
            pass

        if fallbacks:
            return primary_llm.with_fallbacks(fallbacks)
        return primary_llm


# ==============================================================================
# Convenience Helper Function
# ==============================================================================

def get_llm(
    provider: Optional[Union[LLMProvider, str]] = None,
    model_name: Optional[str] = None,
    temperature: float = 0.4,
    max_tokens: int = 4096,
    with_fallback: bool = True,
    **kwargs
) -> BaseChatModel:
    """
    Unified entry point to get an LLM instance for any agent:
    Usage:
        from app.ai.llm_factory import get_llm
        llm = get_llm(temperature=0.3)
    """
    if with_fallback:
        return LLMFactory.create_resilient(
            primary_provider=provider,
            primary_model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs
        )
    return LLMFactory.create(
        provider=provider,
        model_name=model_name,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs
    )
