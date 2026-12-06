"""
Runtime RAG Policy Cache
------------------------
Bridges MongoDB `PlatformConfig` (edited dynamically via the Admin Panel) with
synchronous and asynchronous RAG retrieval and vault-quota enforcement without
introducing database-startup or circular-import overhead.
"""

from dataclasses import dataclass
from typing import Optional

from app.rag.configuration.settings import settings as rag_settings


@dataclass
class RuntimeRAGPolicy:
    rag_top_k: int = rag_settings.top_k
    max_vault_storage_mb: int = 500


_runtime_policy = RuntimeRAGPolicy()


def get_runtime_rag_policy() -> RuntimeRAGPolicy:
    return _runtime_policy


def update_runtime_rag_policy(
    *,
    rag_top_k: Optional[int] = None,
    max_vault_storage_mb: Optional[int] = None,
) -> RuntimeRAGPolicy:
    if rag_top_k is not None and int(rag_top_k) > 0:
        _runtime_policy.rag_top_k = int(rag_top_k)
    if max_vault_storage_mb is not None and int(max_vault_storage_mb) > 0:
        _runtime_policy.max_vault_storage_mb = int(max_vault_storage_mb)
    return _runtime_policy
