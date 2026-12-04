"""
Langfuse Observability & Tracing Service
----------------------------------------
Provides non-blocking LangChain / LangGraph callback handlers and evaluation
score logging to Langfuse Cloud (compatible with Langfuse SDK v5+ OpenTelemetry
and earlier v2/v3 releases).
Gracefully no-ops when LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are unset.
"""

import logging
import os
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


def _sync_langfuse_env() -> None:
    """Propagates Langfuse keys from Pydantic settings into os.environ for OTel/SDK."""
    if settings.LANGFUSE_PUBLIC_KEY.strip():
        os.environ["LANGFUSE_PUBLIC_KEY"] = settings.LANGFUSE_PUBLIC_KEY.strip()
    if settings.LANGFUSE_SECRET_KEY.strip():
        os.environ["LANGFUSE_SECRET_KEY"] = settings.LANGFUSE_SECRET_KEY.strip()
    if settings.LANGFUSE_HOST.strip():
        host = settings.LANGFUSE_HOST.strip()
        os.environ["LANGFUSE_HOST"] = host
        os.environ["LANGFUSE_BASE_URL"] = host


class ObservabilityService:
    """Centralized Langfuse tracing & scoring integration."""

    @staticmethod
    def is_enabled() -> bool:
        return bool(
            settings.LANGFUSE_PUBLIC_KEY.strip()
            and settings.LANGFUSE_SECRET_KEY.strip()
        )

    @staticmethod
    def get_client() -> Optional[Any]:
        """Returns a configured Langfuse client instance or None if disabled."""
        if not ObservabilityService.is_enabled():
            return None
        try:
            _sync_langfuse_env()
            from langfuse import Langfuse

            return Langfuse(
                public_key=settings.LANGFUSE_PUBLIC_KEY.strip(),
                secret_key=settings.LANGFUSE_SECRET_KEY.strip(),
                host=settings.LANGFUSE_HOST.strip(),
            )
        except Exception as exc:
            logger.warning("Failed to initialize Langfuse client: %s", exc)
            return None

    @staticmethod
    def get_langfuse_callbacks(
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        trace_name: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
    ) -> List[Any]:
        """
        Returns a list containing a configured Langfuse CallbackHandler if active,
        or an empty list if Langfuse keys are not configured.
        """
        if not ObservabilityService.is_enabled():
            return []

        try:
            _sync_langfuse_env()
            # Ensure global Langfuse client is initialized with current credentials
            ObservabilityService.get_client()

            try:
                from langfuse.langchain import CallbackHandler
                return [CallbackHandler(public_key=settings.LANGFUSE_PUBLIC_KEY.strip())]
            except TypeError:
                from langfuse.langchain import CallbackHandler
                return [CallbackHandler()]
            except ImportError:
                from langfuse.callback import CallbackHandler as LegacyHandler
                return [
                    LegacyHandler(
                        public_key=settings.LANGFUSE_PUBLIC_KEY.strip(),
                        secret_key=settings.LANGFUSE_SECRET_KEY.strip(),
                        host=settings.LANGFUSE_HOST.strip(),
                        user_id=user_id,
                        session_id=session_id,
                        trace_name=trace_name,
                        metadata=metadata or {},
                        tags=tags or [],
                    )
                ]
        except Exception as exc:
            logger.warning("Langfuse CallbackHandler unavailable (%s). Continuing without trace.", exc)
            return []

    @staticmethod
    def log_evaluation_score(
        name: str,
        value: float,
        trace_id: Optional[str] = None,
        comment: Optional[str] = None,
    ) -> bool:
        """Logs a numeric evaluation metric (0.0 - 1.0) to Langfuse if enabled."""
        client = ObservabilityService.get_client()
        if client is None:
            return False

        try:
            if hasattr(client, "create_score"):
                if trace_id:
                    client.create_score(
                        trace_id=trace_id,
                        name=name,
                        value=float(value),
                        comment=comment,
                    )
                else:
                    with client.start_as_current_observation(
                        as_type="span",
                        name="mowuzzuf_evaluation_run",
                    ):
                        client.score_current_trace(
                            name=name,
                            value=float(value),
                            comment=comment,
                        )
            else:
                # Legacy Langfuse v2 compatibility
                if not trace_id:
                    trace_id = client.trace(name="mowuzzuf_evaluation_run").id
                client.score(
                    trace_id=trace_id,
                    name=name,
                    value=float(value),
                    comment=comment,
                )

            client.flush()
            return True
        except Exception as exc:
            logger.warning("Could not log Langfuse score '%s': %s", name, exc)
            return False
