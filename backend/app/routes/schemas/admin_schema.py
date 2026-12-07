from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

from app.enums import AgentCategory, AgentSource


class AgentGlobalRagFileResponse(BaseModel):
    id: str
    catalog_id: str
    agent_name: str
    filename: str
    mime_type: str
    size_bytes: int
    file_size_bytes: int = 0
    chunks_count: int
    uploaded_by: str
    created_at: datetime


class AdminAgentCrawlRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=500, description="Public website or article URL to crawl")
    max_pages: int = Field(default=3, ge=1, le=10)


class AdminAgentCrawlResponse(BaseModel):
    status: str
    catalog_id: str
    agent_name: str
    url: str
    pages_crawled: int
    total_chunks: int
    created_docs: List[AgentGlobalRagFileResponse] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


class AdminAgentItemResponse(BaseModel):
    id: str
    name: str
    title: str
    category: AgentCategory
    source: AgentSource
    avatar_url: str
    short_bio: str
    monthly_price: float
    is_official: bool
    is_star_agent: bool
    is_enabled: bool
    hired_count: int = 0
    active_hires: int = 0
    conversations_count: int = 0
    deliverables_count: int = 0
    global_rag_count: int = 0
    rag_docs_count: int = 0
    global_rag_files: List[AgentGlobalRagFileResponse] = Field(default_factory=list)


class AdminAgentToggleRequest(BaseModel):
    is_enabled: bool


class AdminUserItemResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: Literal["ADMIN", "USER"] = "USER"
    is_active: bool
    is_superuser: bool = False
    sign_in_count: int = 0
    last_seen_at: Optional[datetime] = None
    created_at: datetime
    workspaces_count: int = 0
    current_active_workspace_id: Optional[str] = None


class AdminCreateUserRequest(BaseModel):
    email: str = Field(..., min_length=2, description="User email or username")
    password: str = Field(..., min_length=8, description="Initial password (min 8 chars)")
    full_name: str = Field(..., min_length=2)
    role: Literal["ADMIN", "USER"] = "USER"


class AdminUserStatusRequest(BaseModel):
    is_active: bool


class AdminUserRoleRequest(BaseModel):
    role: Literal["ADMIN", "USER"]


class AdminWorkspaceItemResponse(BaseModel):
    id: str
    name: str
    industry: Optional[str] = None
    owner_id: str
    owner_email: Optional[str] = None
    hired_agents_count: int = 0
    documents_count: int = 0
    created_at: datetime


class AuthLogItemResponse(BaseModel):
    id: str
    email: str
    full_name: str
    event_type: Literal["SIGN_IN", "REGISTER", "GOOGLE_AUTH", "BLOCKED_LOGIN", "SIGN_OUT"]
    status: Literal["SUCCESS", "BLOCKED"]
    ip_address: str
    device: str
    detail: str
    created_at: datetime


class PageTrafficItemResponse(BaseModel):
    id: str
    route: str
    label: str
    views: int
    unique_visitors: int
    updated_at: datetime


class AdminAuditEntryResponse(BaseModel):
    id: str
    actor: str
    action: str
    target: str
    created_at: datetime


class AdminLogsResponse(BaseModel):
    auth_logs: List[AuthLogItemResponse]
    page_traffic: List[PageTrafficItemResponse]
    audit_logs: List[AdminAuditEntryResponse]


class TrackPageVisitRequest(BaseModel):
    route: str = Field(..., min_length=1, max_length=200)
    label: Optional[str] = Field(default=None, max_length=100)
    visitor_key: Optional[str] = Field(default=None, max_length=120)


class TrackPageVisitResponse(BaseModel):
    route: str
    label: str
    views: int
    unique_visitors: int


class SiteControlsPayload(BaseModel):
    maintenance_mode: bool = False
    allow_public_signup: bool = True
    allow_agent_hiring: bool = True
    strict_hitl_enforcement: bool = True
    default_seat_price_usd: float = Field(default=5.0, ge=0.0, le=10000.0)
    max_vault_storage_mb: int = Field(default=500, ge=10, le=100000)
    announcement_enabled: bool = False
    announcement_message: str = (
        "Platform operating nominally. All ChromaDB Vector Vaults & AI specialists online."
    )


class PublicSiteControlsResponse(BaseModel):
    maintenance_mode: bool
    allow_public_signup: bool
    allow_agent_hiring: bool
    strict_hitl_enforcement: bool
    default_seat_price_usd: float
    max_vault_storage_mb: int
    announcement_enabled: bool
    announcement_message: str


class SystemSettingsUpdateRequest(BaseModel):
    default_llm_model: Optional[str] = Field(default=None, min_length=2, max_length=120)
    embedding_model: Optional[str] = Field(default=None, min_length=2, max_length=120)
    rag_top_k: Optional[int] = Field(default=None, ge=1, le=50)
    cosine_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    log_retention_days: Optional[str] = Field(default=None, min_length=2, max_length=40)
    enforce_strong_passwords: Optional[bool] = None
    auto_block_repeated_failures: Optional[bool] = None
    max_failed_login_attempts: Optional[int] = Field(default=None, ge=1, le=50)


class SystemSettingsResponse(BaseModel):
    default_llm_model: str
    embedding_model: str
    rag_top_k: int
    cosine_threshold: float
    log_retention_days: str
    enforce_strong_passwords: bool
    auto_block_repeated_failures: bool
    max_failed_login_attempts: int
    master_api_key_masked: str
    langfuse_enabled: bool
    updated_at: datetime


class RotateMasterKeyResponse(BaseModel):
    master_api_key: str
    master_api_key_masked: str
    rotated_at: datetime


class AdminOverviewResponse(BaseModel):
    total_users: int
    active_users: int
    suspended_users: int
    total_sign_ins: int
    blocked_logins: int
    total_page_views: int
    total_unique_visitors: int
    total_agents: int
    enabled_agents: int
    paused_agents: int
    total_hires: int
    total_conversations: int
    total_deliverables: int
    total_workspaces: int
    total_documents: int
    total_global_rag_docs: int
    top_visited_pages: List[PageTrafficItemResponse]
    site_controls: PublicSiteControlsResponse
    recent_auth_logs: List[AuthLogItemResponse]
    recent_audit_logs: List[AdminAuditEntryResponse]
