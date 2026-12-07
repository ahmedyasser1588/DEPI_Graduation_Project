from typing import List
from fastapi import APIRouter, Depends, File, Request, UploadFile, status

from app.controllers.admin_controller import AdminController
from app.core.security import get_current_admin
from app.models.user import User
from app.routes.schemas import (
    AdminAgentCrawlRequest,
    AdminAgentCrawlResponse,
    AdminAgentItemResponse,
    AdminAgentToggleRequest,
    AdminCreateUserRequest,
    AdminLogsResponse,
    AdminOverviewResponse,
    AdminUserItemResponse,
    AdminUserRoleRequest,
    AdminUserStatusRequest,
    AdminWorkspaceItemResponse,
    AgentGlobalRagFileResponse,
    PublicSiteControlsResponse,
    RotateMasterKeyResponse,
    SiteControlsPayload,
    SystemSettingsResponse,
    SystemSettingsUpdateRequest,
    TrackPageVisitRequest,
    TrackPageVisitResponse,
)

admin_router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Platform Administration"],
)


# ---------------------------------------------------------------------------
# Public Policy Snapshot & Route Telemetry
# ---------------------------------------------------------------------------

@admin_router.get("/controls/public", response_model=PublicSiteControlsResponse)
async def get_public_site_controls():
    """Publicly readable platform maintenance, signup, hiring, and banner policy flags."""
    return await AdminController.get_public_site_controls()


@admin_router.post("/telemetry/visit", response_model=TrackPageVisitResponse)
async def track_page_visit(body: TrackPageVisitRequest, request: Request):
    """Records deduplicated page route visits for the Admin Overview dashboard."""
    client_host = request.client.host if request.client else "anonymous"
    return await AdminController.track_page_visit(body, fallback_visitor_key=client_host)


# ---------------------------------------------------------------------------
# Overview KPIs
# ---------------------------------------------------------------------------

@admin_router.get("/overview", response_model=AdminOverviewResponse)
async def get_admin_overview(_admin: User = Depends(get_current_admin)):
    """Aggregates platform-wide KPIs across users, agents, workspaces, documents, and telemetry."""
    return await AdminController.get_overview()


# ---------------------------------------------------------------------------
# Agent Management & Global RAG Vault
# ---------------------------------------------------------------------------

@admin_router.get("/agents", response_model=List[AdminAgentItemResponse])
async def list_agents_admin(_admin: User = Depends(get_current_admin)):
    """Lists all catalog agents with usage metrics, toggle state, and global RAG files."""
    return await AdminController.get_agents_admin()


@admin_router.patch("/agents/{catalog_id}/toggle", response_model=AdminAgentItemResponse)
async def toggle_agent_availability(
    catalog_id: str,
    body: AdminAgentToggleRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Globally enables or pauses an AI specialist template in the marketplace."""
    return await AdminController.toggle_agent(catalog_id, body.is_enabled, admin_user)


@admin_router.get("/agents/{catalog_id}/rag", response_model=List[AgentGlobalRagFileResponse])
async def list_agent_global_rag(
    catalog_id: str,
    _admin: User = Depends(get_current_admin),
):
    """Lists global RAG documents uploaded by Admin for a catalog agent."""
    return await AdminController.list_agent_rag_files(catalog_id)


@admin_router.post(
    "/agents/{catalog_id}/rag/upload",
    response_model=AgentGlobalRagFileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_agent_global_rag(
    catalog_id: str,
    file: UploadFile = File(...),
    admin_user: User = Depends(get_current_admin),
):
    """Uploads and vectorizes a global RAG knowledge document scoped to an AI specialist."""
    return await AdminController.upload_agent_rag_file(catalog_id, file, admin_user)


@admin_router.post(
    "/agents/{catalog_id}/rag/crawl",
    response_model=AdminAgentCrawlResponse,
    status_code=status.HTTP_201_CREATED,
)
async def crawl_agent_global_rag_url(
    catalog_id: str,
    body: AdminAgentCrawlRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Crawls a public URL/playbook into Markdown and indexes it into an agent's Global RAG vault."""
    return await AdminController.crawl_agent_rag_url(catalog_id, body, admin_user)


@admin_router.delete("/agents/{catalog_id}/rag/{doc_id}")
async def delete_agent_global_rag(
    catalog_id: str,
    doc_id: str,
    admin_user: User = Depends(get_current_admin),
):
    """Deletes a global agent RAG document and removes its ChromaDB chunks."""
    return await AdminController.delete_agent_rag_file(catalog_id, doc_id, admin_user)


# ---------------------------------------------------------------------------
# User & Workspace Governance
# ---------------------------------------------------------------------------

@admin_router.get("/users", response_model=List[AdminUserItemResponse])
async def list_users_admin(_admin: User = Depends(get_current_admin)):
    """Lists all registered platform accounts with roles, workspace counts, and login metrics."""
    return await AdminController.list_users()


@admin_router.post(
    "/users",
    response_model=AdminUserItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_user_admin(
    body: AdminCreateUserRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Provisions a new USER or ADMIN account directly from the Admin panel."""
    return await AdminController.create_user(body, admin_user)


@admin_router.patch("/users/{user_id}/status", response_model=AdminUserItemResponse)
async def toggle_user_status_admin(
    user_id: str,
    body: AdminUserStatusRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Activates or suspends a platform user account."""
    return await AdminController.toggle_user_status(user_id, body.is_active, admin_user)


@admin_router.patch("/users/{user_id}/role", response_model=AdminUserItemResponse)
async def toggle_user_role_admin(
    user_id: str,
    body: AdminUserRoleRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Promotes or demotes an account between USER and ADMIN roles."""
    return await AdminController.toggle_user_role(user_id, body.role, admin_user)


@admin_router.delete("/users/{user_id}")
async def delete_user_admin(
    user_id: str,
    admin_user: User = Depends(get_current_admin),
):
    """Permanently deletes a non-root user account."""
    return await AdminController.delete_user(user_id, admin_user)


@admin_router.get("/workspaces", response_model=List[AdminWorkspaceItemResponse])
async def list_all_workspaces_admin(_admin: User = Depends(get_current_admin)):
    """Lists all tenant workspaces across the platform."""
    return await AdminController.list_all_workspaces()


# ---------------------------------------------------------------------------
# Security Logs, Site Controls & System Settings
# ---------------------------------------------------------------------------

@admin_router.get("/logs", response_model=AdminLogsResponse)
async def get_admin_logs(_admin: User = Depends(get_current_admin)):
    """Retrieves auth security events, page traffic stats, and admin audit trail."""
    return await AdminController.get_logs()


@admin_router.delete("/logs/auth")
async def clear_auth_logs_admin(admin_user: User = Depends(get_current_admin)):
    """Clears stored authentication activity logs."""
    return await AdminController.clear_auth_logs(admin_user)


@admin_router.get("/controls", response_model=PublicSiteControlsResponse)
async def get_site_controls_admin(_admin: User = Depends(get_current_admin)):
    """Retrieves global platform feature flags and policy controls."""
    return await AdminController.get_site_controls()


@admin_router.put("/controls", response_model=PublicSiteControlsResponse)
async def update_site_controls_admin(
    body: SiteControlsPayload,
    admin_user: User = Depends(get_current_admin),
):
    """Updates global maintenance mode, signup, hiring, HITL, and announcement controls."""
    return await AdminController.update_site_controls(body, admin_user)


@admin_router.get("/settings", response_model=SystemSettingsResponse)
async def get_system_settings_admin(_admin: User = Depends(get_current_admin)):
    """Retrieves runtime AI, RAG, security policy settings and masked master API key."""
    return await AdminController.get_system_settings()


@admin_router.patch("/settings", response_model=SystemSettingsResponse)
async def update_system_settings_admin(
    body: SystemSettingsUpdateRequest,
    admin_user: User = Depends(get_current_admin),
):
    """Updates platform runtime AI/RAG parameters and security thresholds."""
    return await AdminController.update_system_settings(body, admin_user)


@admin_router.post("/settings/rotate-key", response_model=RotateMasterKeyResponse)
async def rotate_master_api_key(admin_user: User = Depends(get_current_admin)):
    """Rotates the platform master system API key and returns the new key once."""
    return await AdminController.rotate_master_key(admin_user)
