from typing import List, Optional
from fastapi import APIRouter, Depends, Query

from app.controllers import WorkspaceOpsController
from app.core.security import get_current_user
from app.enums import IntegrationType
from app.models.user import User
from app.routes.schemas import (
    BillingSummaryResponse,
    GmailOAuthCallbackRequest,
    GmailOAuthUrlResponse,
    IntegrationConnectRequest,
    IntegrationResponse,
    PlanUpdateRequest,
)

ops_router = APIRouter(
    prefix="/api/v1/ops",
    tags=["Integrations & Billing"],
)


@ops_router.get("/integrations/{workspace_id}", response_model=List[IntegrationResponse])
async def list_integrations(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List connected third-party tools (Notion, Drive, Slack, WhatsApp, LinkedIn)."""
    return await WorkspaceOpsController.list_integrations(workspace_id, current_user)


@ops_router.post("/integrations/{workspace_id}/connect", response_model=IntegrationResponse)
async def connect_integration(
    workspace_id: str,
    request: IntegrationConnectRequest,
    current_user: User = Depends(get_current_user),
):
    """Connect or update configuration for a third-party integration."""
    return await WorkspaceOpsController.connect_integration(workspace_id, current_user, request)


@ops_router.get(
    "/integrations/{workspace_id}/gmail/oauth-url",
    response_model=GmailOAuthUrlResponse,
)
async def get_gmail_oauth_url(
    workspace_id: str,
    redirect_uri: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
):
    """Generate Google OAuth 2.0 popup URL for founder to select their Gmail account."""
    return await WorkspaceOpsController.get_gmail_oauth_url(
        workspace_id, current_user, redirect_uri=redirect_uri
    )


@ops_router.post(
    "/integrations/{workspace_id}/gmail/oauth-callback",
    response_model=IntegrationResponse,
)
async def connect_gmail_oauth_callback(
    workspace_id: str,
    request: GmailOAuthCallbackRequest,
    current_user: User = Depends(get_current_user),
):
    """Exchange Google OAuth code for Gmail send tokens for the specified workspace."""
    return await WorkspaceOpsController.complete_gmail_oauth(
        workspace_id, current_user, request
    )


@ops_router.get("/integrations/gmail/oauth-callback", response_model=IntegrationResponse)
async def connect_gmail_oauth_browser_callback(
    code: str = Query(...),
    state: str = Query(...),
):
    """Browser redirect endpoint for completing Gmail OAuth without a frontend page."""
    return await WorkspaceOpsController.complete_gmail_oauth_from_redirect(code=code, state=state)


@ops_router.get(
    "/integrations/{workspace_id}/notion/oauth-url",
    response_model=GmailOAuthUrlResponse,
)
async def get_notion_oauth_url(
    workspace_id: str,
    redirect_uri: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
):
    """Generate Notion OAuth 2.0 popup URL for founder to select Notion workspace & pages."""
    return await WorkspaceOpsController.get_notion_oauth_url(
        workspace_id, current_user, redirect_uri=redirect_uri
    )


@ops_router.post(
    "/integrations/{workspace_id}/notion/oauth-callback",
    response_model=IntegrationResponse,
)
async def connect_notion_oauth_callback(
    workspace_id: str,
    request: GmailOAuthCallbackRequest,
    current_user: User = Depends(get_current_user),
):
    """Exchange Notion OAuth code for workspace access token & target page/database."""
    return await WorkspaceOpsController.complete_notion_oauth(
        workspace_id, current_user, request
    )


@ops_router.get("/integrations/notion/oauth-callback", response_model=IntegrationResponse)
async def connect_notion_oauth_browser_callback(
    code: str = Query(...),
    state: str = Query(...),
):
    """Browser redirect endpoint for completing Notion OAuth directly."""
    return await WorkspaceOpsController.complete_notion_oauth_from_redirect(code=code, state=state)


@ops_router.delete("/integrations/{workspace_id}/{provider}")
async def disconnect_integration(
    workspace_id: str,
    provider: IntegrationType,
    current_user: User = Depends(get_current_user),
):
    """Disconnect a third-party integration and purge stored access tokens."""
    return await WorkspaceOpsController.disconnect_integration(workspace_id, provider, current_user)


@ops_router.get("/billing/{workspace_id}", response_model=BillingSummaryResponse)
async def get_billing_summary(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """Retrieve current subscription plan, active AI seats, and itemized monthly bill."""
    return await WorkspaceOpsController.get_billing_summary(workspace_id, current_user)


@ops_router.post("/billing/{workspace_id}/plan", response_model=BillingSummaryResponse)
async def update_billing_plan(
    workspace_id: str,
    request: PlanUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Switch workspace subscription tier (free, pay_as_you_hire, or scale)."""
    return await WorkspaceOpsController.update_billing_plan(workspace_id, current_user, request)
