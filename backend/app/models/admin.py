"""
Admin Control Plane, Telemetry & Audit Models
---------------------------------------------
Persists:
- `PlatformConfig`: Singleton site controls & runtime AI/security settings + master API key.
- `AuthActivityLog`: Security ledger of logins, signups, Google logins, and blocked attempts.
- `PageTrafficStat`: Deduplicated route telemetry counters.
- `AdminAuditEntry`: Immutable audit trail of admin actions.
- `AgentGlobalDocument`: Global RAG knowledge base documents uploaded by Admin per AgentCatalog ID.
"""

import secrets
from datetime import datetime
from typing import List, Literal, Optional
from beanie import PydanticObjectId
from pydantic import Field
from app.models.base import AppBaseDocument, utc_now


class PlatformConfig(AppBaseDocument):
    """Singleton platform configuration managed via the Admin Control Plane."""
    config_key: str = Field(default="global", unique=True)

    # Site Controls
    maintenance_mode: bool = Field(default=False)
    allow_public_signup: bool = Field(default=True)
    allow_agent_hiring: bool = Field(default=True)
    strict_hitl_enforcement: bool = Field(default=True)
    default_seat_price_usd: float = Field(default=5.0)
    max_vault_storage_mb: int = Field(default=500)
    announcement_enabled: bool = Field(default=False)
    announcement_message: str = Field(
        default="Platform operating nominally. All ChromaDB Vector Vaults & AI specialists online."
    )

    # AI Runtime & Security Settings
    default_llm_model: str = Field(default="openai/gpt-oss-120b")
    embedding_model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    rag_top_k: int = Field(default=5)
    cosine_threshold: float = Field(default=0.75)
    log_retention_days: str = Field(default="90 Days")
    enforce_strong_passwords: bool = Field(default=True)
    auto_block_repeated_failures: bool = Field(default=True)
    max_failed_login_attempts: int = Field(default=5)
    master_api_key: str = Field(
        default_factory=lambda: f"mwz_admin_sys_{secrets.token_hex(12)}"
    )

    class Settings:
        name = "platform_config"


class AuthActivityLog(AppBaseDocument):
    """Security & authentication audit entry."""
    email: str = Field(..., index=True)
    full_name: str = Field(default="User")
    event_type: Literal["SIGN_IN", "REGISTER", "GOOGLE_AUTH", "BLOCKED_LOGIN", "SIGN_OUT"] = Field(...)
    status: Literal["SUCCESS", "BLOCKED"] = Field(...)
    ip_address: str = Field(default="API Client")
    device: str = Field(default="Web Client")
    detail: str = Field(default="")

    class Settings:
        name = "auth_activity_logs"


class PageTrafficStat(AppBaseDocument):
    """Route-level visitor analytics persisted for the Admin Overview."""
    route: str = Field(..., unique=True)
    label: str = Field(...)
    views: int = Field(default=0)
    unique_visitors: int = Field(default=0)
    visitor_keys: List[str] = Field(default_factory=list)

    class Settings:
        name = "page_traffic_stats"


class AdminAuditEntry(AppBaseDocument):
    """Audit trail entry for administrative operations."""
    actor: str = Field(...)
    action: str = Field(...)
    target: str = Field(...)

    class Settings:
        name = "admin_audit_trail"


class AgentGlobalDocument(AppBaseDocument):
    """Global knowledge document uploaded by Admin for a specific AgentCatalog template."""
    catalog_id: PydanticObjectId = Field(..., index=True)
    agent_name: str = Field(...)
    filename: str = Field(...)
    mime_type: str = Field(default="application/pdf")
    size_bytes: int = Field(...)
    chunks_count: int = Field(default=0)
    uploaded_by: str = Field(default="admin")

    class Settings:
        name = "agent_global_documents"
