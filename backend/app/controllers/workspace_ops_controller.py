"""
Workspace Operations Controller (Integrations & Billing)
--------------------------------------------------------
Handles third-party workspace integrations (Notion, Google Drive, Slack, WhatsApp, LinkedIn)
and subscription plan / billing calculations ($0 Free, $5/seat Pay-As-You-Hire, $50 Scale).
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import parse_object_id, verify_workspace_access
from app.enums import AgentStatus, IntegrationStatus, IntegrationType, PlanType
from app.models.agent import HiredAgent
from app.models.integration import UserIntegration
from app.models.subscription import WorkspaceSubscription
from app.models.user import User
from app.models.workspace import Workspace
from app.routes.schemas import (
    BillingSummaryResponse,
    GmailOAuthCallbackRequest,
    GmailOAuthUrlResponse,
    IntegrationConnectRequest,
    IntegrationResponse,
    PlanUpdateRequest,
)
from app.services.google_oauth import GMAIL_CONNECT_SCOPES, GoogleOAuthService
from app.services.notion_oauth import NotionOAuthService


def _to_integration_response(item: UserIntegration) -> IntegrationResponse:
    return IntegrationResponse(
        id=str(item.id),
        workspace_id=str(item.workspace_id),
        provider=item.provider,
        status=item.status,
        account_name=item.account_name,
        config=item.config,
        updated_at=item.updated_at,
    )


class WorkspaceOpsController:
    """Encapsulates Integrations and Subscription Billing operations."""

    @staticmethod
    async def list_integrations(
        workspace_id: str, current_user: User
    ) -> List[IntegrationResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        items = await UserIntegration.find(
            UserIntegration.workspace_id == ws.id,
            UserIntegration.is_deleted == False,
        ).to_list()
        return [_to_integration_response(i) for i in items]

    @staticmethod
    async def connect_integration(
        workspace_id: str,
        current_user: User,
        request: IntegrationConnectRequest,
    ) -> IntegrationResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        existing = await UserIntegration.find_one(
            UserIntegration.workspace_id == ws.id,
            UserIntegration.provider == request.provider,
            UserIntegration.is_deleted == False,
        )

        if existing:
            existing.status = IntegrationStatus.CONNECTED
            existing.account_name = request.account_name or existing.account_name
            if request.access_token is not None:
                existing.access_token = request.access_token
            if request.config:
                existing.config = request.config
            await existing.save()
            return _to_integration_response(existing)

        integration = UserIntegration(
            workspace_id=ws.id,
            provider=request.provider,
            status=IntegrationStatus.CONNECTED,
            account_name=request.account_name or f"{ws.name} ({request.provider.value})",
            access_token=request.access_token,
            config=request.config,
        )
        await integration.insert()
        return _to_integration_response(integration)

    @staticmethod
    async def disconnect_integration(
        workspace_id: str,
        provider: IntegrationType,
        current_user: User,
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        existing = await UserIntegration.find_one(
            UserIntegration.workspace_id == ws.id,
            UserIntegration.provider == provider,
            UserIntegration.is_deleted == False,
        )
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Integration '{provider.value}' is not configured in this workspace.",
            )
        existing.status = IntegrationStatus.DISCONNECTED
        existing.access_token = None
        existing.refresh_token = None
        await existing.save()
        return {"message": f"{provider.value} disconnected successfully."}

    @staticmethod
    async def get_gmail_oauth_url(
        workspace_id: str,
        current_user: User,
        redirect_uri: Optional[str] = None,
    ) -> GmailOAuthUrlResponse:
        """Builds Google Consent Popup URL so the founder picks their Gmail account."""
        ws = await verify_workspace_access(workspace_id, current_user)
        target_redirect = (redirect_uri or settings.GOOGLE_GMAIL_REDIRECT_URI).strip()
        state = GoogleOAuthService.create_state(
            purpose="gmail_connect",
            extra={"workspace_id": str(ws.id), "user_id": str(current_user.id)},
        )
        auth_url = GoogleOAuthService.build_authorization_url(
            scopes=GMAIL_CONNECT_SCOPES,
            redirect_uri=target_redirect,
            state=state,
            offline=True,
        )
        return GmailOAuthUrlResponse(
            authorization_url=auth_url,
            state=state,
            redirect_uri=target_redirect,
        )

    @staticmethod
    async def _save_gmail_oauth_integration(
        ws_id,
        code: str,
        redirect_uri: str,
    ) -> IntegrationResponse:
        token_data = await GoogleOAuthService.exchange_code(code=code, redirect_uri=redirect_uri)
        access_token = token_data["access_token"]
        refresh_token = token_data.get("refresh_token")
        expires_in = int(token_data.get("expires_in", 3600))
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()

        profile = await GoogleOAuthService.get_user_info(access_token)
        gmail_email = str(profile["email"]).strip().lower()

        existing = await UserIntegration.find_one(
            UserIntegration.workspace_id == ws_id,
            UserIntegration.provider == IntegrationType.GMAIL,
            UserIntegration.is_deleted == False,
        )
        oauth_config = {
            "auth_type": "oauth2",
            "token_expires_at": expires_at,
            "scope": token_data.get("scope", "gmail.send"),
        }

        if existing:
            existing.status = IntegrationStatus.CONNECTED
            existing.account_name = gmail_email
            existing.access_token = access_token
            if refresh_token:
                existing.refresh_token = refresh_token
            existing.config = {**(existing.config or {}), **oauth_config}
            await existing.save()
            return _to_integration_response(existing)

        integration = UserIntegration(
            workspace_id=ws_id,
            provider=IntegrationType.GMAIL,
            status=IntegrationStatus.CONNECTED,
            account_name=gmail_email,
            access_token=access_token,
            refresh_token=refresh_token,
            config=oauth_config,
        )
        await integration.insert()
        return _to_integration_response(integration)

    @staticmethod
    async def complete_gmail_oauth(
        workspace_id: str,
        current_user: User,
        request: GmailOAuthCallbackRequest,
    ) -> IntegrationResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        if request.state:
            state_payload = GoogleOAuthService.verify_state(request.state, expected_purpose="gmail_connect")
            if state_payload.get("workspace_id") != str(ws.id):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="OAuth state does not match target workspace.",
                )
        redirect_uri = (request.redirect_uri or settings.GOOGLE_GMAIL_REDIRECT_URI).strip()
        return await WorkspaceOpsController._save_gmail_oauth_integration(
            ws.id, request.code, redirect_uri
        )

    @staticmethod
    async def _verify_redirect_workspace(state: str, expected_purpose: str) -> Workspace:
        state_payload = GoogleOAuthService.verify_state(state, expected_purpose=expected_purpose)
        raw_ws_id = state_payload.get("workspace_id")
        raw_user_id = state_payload.get("user_id")
        if not raw_ws_id or not raw_user_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed OAuth state.")

        ws_obj_id = parse_object_id(raw_ws_id, label="workspace_id")
        user_obj_id = parse_object_id(raw_user_id, label="user_id")
        ws = await Workspace.get(ws_obj_id)
        if not ws or ws.is_deleted or ws.owner_id != user_obj_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Workspace ownership mismatch.")
        return ws

    @staticmethod
    async def complete_gmail_oauth_from_redirect(
        code: str,
        state: str,
    ) -> IntegrationResponse:
        """Handles direct browser OAuth callback using HMAC-signed state token."""
        ws = await WorkspaceOpsController._verify_redirect_workspace(state, "gmail_connect")
        return await WorkspaceOpsController._save_gmail_oauth_integration(
            ws.id, code, settings.GOOGLE_GMAIL_REDIRECT_URI.strip()
        )

    @staticmethod
    async def get_notion_oauth_url(
        workspace_id: str,
        current_user: User,
        redirect_uri: Optional[str] = None,
    ) -> GmailOAuthUrlResponse:
        """Builds Notion OAuth consent popup URL so the founder selects their workspace & pages."""
        ws = await verify_workspace_access(workspace_id, current_user)
        target_redirect = (redirect_uri or settings.NOTION_REDIRECT_URI).strip()
        state = NotionOAuthService.create_state(workspace_id=str(ws.id), user_id=str(current_user.id))
        auth_url = NotionOAuthService.build_authorization_url(
            redirect_uri=target_redirect,
            state=state,
        )
        return GmailOAuthUrlResponse(
            authorization_url=auth_url,
            state=state,
            redirect_uri=target_redirect,
        )

    @staticmethod
    async def _save_notion_oauth_integration(
        ws_id,
        code: str,
        redirect_uri: str,
    ) -> IntegrationResponse:
        token_data = await NotionOAuthService.exchange_code(code=code, redirect_uri=redirect_uri)
        access_token = token_data["access_token"]
        workspace_name = token_data.get("workspace_name") or "Notion Workspace"

        target_id, ptype = await NotionOAuthService.discover_default_target(access_token)
        notion_config = {
            "auth_type": "oauth2",
            "notion_workspace_id": token_data.get("workspace_id"),
            "bot_id": token_data.get("bot_id"),
        }
        if target_id and ptype:
            notion_config["database_id" if ptype == "database_id" else "parent_page_id"] = target_id
        elif token_data.get("duplicated_template_id"):
            notion_config["parent_page_id"] = token_data["duplicated_template_id"]

        existing = await UserIntegration.find_one(
            UserIntegration.workspace_id == ws_id,
            UserIntegration.provider == IntegrationType.NOTION,
            UserIntegration.is_deleted == False,
        )
        if existing:
            existing.status = IntegrationStatus.CONNECTED
            existing.account_name = workspace_name
            existing.access_token = access_token
            existing.config = {**(existing.config or {}), **notion_config}
            await existing.save()
            return _to_integration_response(existing)

        integration = UserIntegration(
            workspace_id=ws_id,
            provider=IntegrationType.NOTION,
            status=IntegrationStatus.CONNECTED,
            account_name=workspace_name,
            access_token=access_token,
            config=notion_config,
        )
        await integration.insert()
        return _to_integration_response(integration)

    @staticmethod
    async def complete_notion_oauth(
        workspace_id: str,
        current_user: User,
        request: GmailOAuthCallbackRequest,
    ) -> IntegrationResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        if request.state:
            state_payload = NotionOAuthService.verify_state(request.state)
            if state_payload.get("workspace_id") != str(ws.id):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="OAuth state does not match target workspace.",
                )
        redirect_uri = (request.redirect_uri or settings.NOTION_REDIRECT_URI).strip()
        return await WorkspaceOpsController._save_notion_oauth_integration(
            ws.id, request.code, redirect_uri
        )

    @staticmethod
    async def complete_notion_oauth_from_redirect(
        code: str,
        state: str,
    ) -> IntegrationResponse:
        ws = await WorkspaceOpsController._verify_redirect_workspace(state, "notion_connect")
        return await WorkspaceOpsController._save_notion_oauth_integration(
            ws.id, code, settings.NOTION_REDIRECT_URI.strip()
        )

    @staticmethod
    async def get_billing_summary(
        workspace_id: str, current_user: User
    ) -> BillingSummaryResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        active_agents = await HiredAgent.find(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.status == AgentStatus.ACTIVE,
            HiredAgent.is_deleted == False,
        ).to_list()

        sub = await WorkspaceSubscription.find_one(
            WorkspaceSubscription.workspace_id == ws.id,
            WorkspaceSubscription.is_deleted == False,
        )
        if not sub:
            sub = WorkspaceSubscription(workspace_id=ws.id, plan=PlanType.FREE)
            sub.calculate_bill(len(active_agents))
            await sub.insert()
        else:
            sub.calculate_bill(len(active_agents))
            await sub.save()

        line_items = [
            {
                "agent_id": str(a.id),
                "name": a.name,
                "title": a.title,
                "monthly_price": a.monthly_price,
            }
            for a in active_agents
        ]

        return BillingSummaryResponse(
            workspace_id=str(ws.id),
            plan=sub.plan,
            hired_agents_count=sub.hired_agents_count,
            monthly_amount=sub.monthly_amount,
            is_active=sub.is_active,
            next_billing_date=sub.next_billing_date,
            line_items=line_items,
        )

    @staticmethod
    async def update_billing_plan(
        workspace_id: str,
        current_user: User,
        request: PlanUpdateRequest,
    ) -> BillingSummaryResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        active_count = await HiredAgent.find(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.status == AgentStatus.ACTIVE,
            HiredAgent.is_deleted == False,
        ).count()

        if request.plan == PlanType.FREE and active_count > 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Free tier allows at most 2 active agents. Pause or remove extra agents first.",
            )

        sub = await WorkspaceSubscription.find_one(
            WorkspaceSubscription.workspace_id == ws.id,
            WorkspaceSubscription.is_deleted == False,
        )
        if not sub:
            sub = WorkspaceSubscription(workspace_id=ws.id, plan=request.plan)
        else:
            sub.plan = request.plan

        sub.calculate_bill(active_count)
        await sub.save()
        return await WorkspaceOpsController.get_billing_summary(workspace_id, current_user)
