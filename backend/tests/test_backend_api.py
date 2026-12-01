"""
Comprehensive Backend Core, Auth, RAG Pipeline & API Tests
----------------------------------------------------------
Verifies:
1. Security layer: bcrypt password hashing & verification, RFC 7519 HS256 JWT tokens.
2. FastAPI app startup, OpenAPI schema integrity, and all mounted router endpoints.
3. Protected endpoint authentication guards (401 on missing/invalid JWT).
4. Multi-tenant RAG file loading, custom chunking, and live active hired roles ContextVar.
5. Approval Center, Deliverables Hub, Billing, and Auth Controller unit verification.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from beanie import PydanticObjectId
from fastapi import HTTPException

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    parse_object_id,
    verify_password,
)
from app.main import app
from app.rag.ingestion.chunker import chunk_documents
from app.rag.ingestion.loader import load_workspace_file
from app.ai.agents.sales.tools import (
    active_hired_roles_ctx,
    check_specialist_availability,
)


def _asgi_request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _call():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_call())


# ==============================================================================
# 1. Security & JWT Authentication Tests
# ==============================================================================

def test_password_hashing_and_verification():
    raw = "StrongFounderPass!2026"
    hashed = hash_password(raw)

    assert hashed != raw
    assert hashed.startswith("$2")
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(raw, "corrupted_not_bcrypt") is False


def test_jwt_create_and_decode_roundtrip():
    token = create_access_token(
        subject="65f1a2b3c4d5e6f7a8b9c0d1",
        extra_claims={"email": "founder@daz.com"},
    )
    payload = decode_access_token(token)

    assert payload["sub"] == "65f1a2b3c4d5e6f7a8b9c0d1"
    assert payload["email"] == "founder@daz.com"
    assert "exp" in payload


def test_jwt_rejects_tampered_and_expired_tokens():
    token = create_access_token(subject="65f1a2b3c4d5e6f7a8b9c0d1")
    tampered = token[:-4] + "XXXX"

    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(tampered)
    assert exc_info.value.status_code == 401

    expired = create_access_token(
        subject="65f1a2b3c4d5e6f7a8b9c0d1",
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(HTTPException) as exp_info:
        decode_access_token(expired)
    assert exp_info.value.status_code == 401
    assert "expired" in exp_info.value.detail.lower()


def test_parse_object_id_validation():
    valid_id = str(PydanticObjectId())
    parsed = parse_object_id(valid_id, label="workspace_id")
    assert str(parsed) == valid_id

    with pytest.raises(HTTPException) as exc_info:
        parse_object_id("not-an-object-id", label="workspace_id")
    assert exc_info.value.status_code == 400


# ==============================================================================
# 2. FastAPI App Routes, OpenAPI & Auth Guard Tests
# ==============================================================================

def test_fastapi_routes_and_openapi_schema():
    health = _asgi_request("GET", "/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    openapi = app.openapi()
    paths = openapi["paths"]

    expected_paths = [
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/google/url",
        "/api/v1/auth/google",
        "/api/v1/auth/google/callback",
        "/api/v1/auth/me",
        "/api/v1/auth/change-password",
        "/api/v1/auth/switch-workspace",
        "/api/v1/workspaces/",
        "/api/v1/workspaces/{workspace_id}",
        "/api/v1/workspaces/{workspace_id}/memories",
        "/api/v1/agents/catalog",
        "/api/v1/agents/hire",
        "/api/v1/agents/my-workforce/{workspace_id}",
        "/api/v1/data/upload/{workspace_id}",
        "/api/v1/data/documents/{workspace_id}",
        "/api/v1/data/process/{workspace_id}",
        "/api/v1/nlp/index/search/{workspace_id}",
        "/api/v1/nlp/index/answer/{workspace_id}",
        "/api/v1/chat/{workspace_id}/conversations",
        "/api/v1/chat/{workspace_id}/conversations/{conversation_id}/send",
        "/api/v1/chat/{workspace_id}/conversations/{conversation_id}/stream",
        "/api/v1/approvals/{workspace_id}",
        "/api/v1/approvals/{workspace_id}/{approval_id}/review",
        "/api/v1/deliverables/{workspace_id}",
        "/api/v1/deliverables/{workspace_id}/{deliverable_id}/export",
        "/api/v1/deliverables/{workspace_id}/{deliverable_id}/sync-notion",
        "/api/v1/ops/integrations/{workspace_id}",
        "/api/v1/ops/integrations/{workspace_id}/gmail/oauth-url",
        "/api/v1/ops/integrations/{workspace_id}/gmail/oauth-callback",
        "/api/v1/ops/integrations/gmail/oauth-callback",
        "/api/v1/ops/integrations/{workspace_id}/notion/oauth-url",
        "/api/v1/ops/integrations/{workspace_id}/notion/oauth-callback",
        "/api/v1/ops/integrations/notion/oauth-callback",
        "/api/v1/ops/billing/{workspace_id}",
    ]
    for path in expected_paths:
        assert path in paths, f"Missing expected endpoint: {path}"


def test_protected_routes_require_bearer_token():
    ws_id = str(PydanticObjectId())

    assert _asgi_request("GET", "/api/v1/auth/me").status_code == 401
    assert _asgi_request("GET", "/api/v1/workspaces/").status_code == 401
    assert _asgi_request("GET", f"/api/v1/approvals/{ws_id}").status_code == 401
    assert _asgi_request("GET", f"/api/v1/deliverables/{ws_id}").status_code == 401
    assert _asgi_request("GET", f"/api/v1/chat/{ws_id}/conversations").status_code == 401
    assert _asgi_request("GET", f"/api/v1/ops/billing/{ws_id}").status_code == 401
    assert _asgi_request("POST", f"/api/v1/nlp/index/search/{ws_id}", json={"query": "price"}).status_code == 401


# ==============================================================================
# 3. Live RAG Workspace Loader & Chunking Pipeline Tests
# ==============================================================================

def test_load_workspace_file_and_chunking(tmp_path: Path):
    sample_file = tmp_path / "pricing_sheet.md"
    sample_file.write_text(
        "# Enterprise Pricing\n\nStarter tier costs $5 per AI employee per month.\n" * 12,
        encoding="utf-8",
    )

    docs = load_workspace_file(
        file_path=sample_file,
        workspace_id="ws_alpha_99",
        document_id="doc_123",
        original_filename="pricing_sheet.md",
    )
    assert len(docs) == 1
    assert docs[0].metadata["workspace_id"] == "ws_alpha_99"
    assert docs[0].metadata["document_id"] == "doc_123"

    chunks = chunk_documents(docs, inject_context=True, chunk_size=220, chunk_overlap=20)
    assert len(chunks) > 1
    for c in chunks:
        assert c.metadata["workspace_id"] == "ws_alpha_99"
        assert c.metadata["document_id"] == "doc_123"
        assert "[Document: pricing sheet" in c.page_content


# ==============================================================================
# 4. Live Workspace Specialist Availability ContextVar Test
# ==============================================================================

def test_specialist_availability_respects_live_hired_roles():
    token1 = active_hired_roles_ctx.set({"sales_specialist"})
    try:
        res_unhired = check_specialist_availability.invoke({"requested_specialist_role": "marketing"})
        assert res_unhired["is_hired"] is False
        assert res_unhired["action"] == "marketplace_upsell"
        assert res_unhired["specialist"]["name"] == "Nora"
    finally:
        active_hired_roles_ctx.reset(token1)

    token2 = active_hired_roles_ctx.set({"sales_specialist", "marketing_specialist"})
    try:
        res_hired = check_specialist_availability.invoke({"requested_specialist_role": "marketing"})
        assert res_hired["is_hired"] is True
        assert res_hired["can_delegate"] is True
        assert res_hired["action"] == "handoff_allowed"
    finally:
        active_hired_roles_ctx.reset(token2)


# ==============================================================================
# 5. Controller Unit Tests (Auth, Approvals, Deliverables)
# ==============================================================================

def test_auth_controller_login_verifies_bcrypt_and_issues_jwt():
    from app.controllers.auth_controller import AuthController
    from app.routes.schemas import UserLoginRequest

    mock_user = MagicMock()
    mock_user.id = PydanticObjectId()
    mock_user.email = "founder@daz.com"
    mock_user.full_name = "Ziad Founder"
    mock_user.avatar_url = None
    mock_user.is_active = True
    mock_user.is_deleted = False
    mock_user.hashed_password = hash_password("Secret1234!")
    mock_user.current_active_workspace_id = PydanticObjectId()

    async def _run_valid():
        with patch("app.controllers.auth_controller.User") as MockUserCls:
            MockUserCls.email = "email"
            MockUserCls.find_one = AsyncMock(return_value=mock_user)
            return await AuthController.login(
                UserLoginRequest(email="founder@daz.com", password="Secret1234!")
            )

    token_res = asyncio.run(_run_valid())
    assert token_res.token_type == "bearer"
    assert token_res.user.email == "founder@daz.com"
    decoded = decode_access_token(token_res.access_token)
    assert decoded["sub"] == str(mock_user.id)

    async def _run_invalid():
        with patch("app.controllers.auth_controller.User") as MockUserCls:
            MockUserCls.email = "email"
            MockUserCls.find_one = AsyncMock(return_value=mock_user)
            return await AuthController.login(
                UserLoginRequest(email="founder@daz.com", password="WrongPassword!")
            )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(_run_invalid())
    assert exc_info.value.status_code == 401


def test_approval_review_controller_transitions():
    from app.controllers.approval_controller import ApprovalController
    from app.models.approval import ApprovalStatus, ExternalActionType
    from app.routes.schemas import ApprovalReviewRequest

    ws_id = PydanticObjectId()
    app_id = PydanticObjectId()
    mock_user = MagicMock()
    mock_user.id = PydanticObjectId()
    mock_user.is_superuser = False

    mock_ws = MagicMock()
    mock_ws.id = ws_id

    mock_approval = MagicMock()
    mock_approval.id = app_id
    mock_approval.workspace_id = ws_id
    mock_approval.proposed_by_employee_id = None
    mock_approval.proposed_by_name = "Karim"
    mock_approval.action_type = ExternalActionType.EMAIL_OUTREACH
    mock_approval.destination_platform = "Gmail"
    mock_approval.proposed_payload = {"subject": "Offer", "body": "Hello"}
    mock_approval.justification_reason = "Warm lead ready for outreach"
    mock_approval.context_summary = "Send outreach"
    mock_approval.status = ApprovalStatus.PENDING
    mock_approval.founder_modified_payload = None
    mock_approval.founder_feedback = None
    mock_approval.reviewed_at = None
    mock_approval.executed_at = None
    mock_approval.execution_result = None
    mock_approval.created_at = datetime.now(timezone.utc)
    mock_approval.save = AsyncMock()

    async def _run():
        mock_exec = {"dispatched": True, "mode": "live_smtp", "platform": "Gmail", "credential_source": "workspace_integration"}
        with patch("app.controllers.approval_controller.verify_workspace_access", AsyncMock(return_value=mock_ws)):
            with patch("app.controllers.approval_controller.ApprovalRequest") as MockApprovalCls:
                with patch("app.controllers.approval_controller.ExternalExecutionService.dispatch_email", AsyncMock(return_value=mock_exec)):
                    MockApprovalCls.find_one = AsyncMock(return_value=mock_approval)
                    req = ApprovalReviewRequest(decision="approve", feedback="Looks sharp, send it!")
                    return await ApprovalController.review_approval(str(ws_id), str(app_id), mock_user, req)

    result = asyncio.run(_run())
    assert result.status == ApprovalStatus.EXECUTED
    assert result.founder_feedback == "Looks sharp, send it!"
    assert result.execution_result["dispatched"] is True
    assert result.execution_result["credential_source"] == "workspace_integration"


def test_multi_tenant_gmail_and_notion_execution_service():
    from app.services.external_execution import ExternalExecutionService
    from app.enums import IntegrationStatus, IntegrationType

    ws_id = PydanticObjectId()
    mock_gmail = MagicMock()
    mock_gmail.account_name = "founder@dazbrand.com"
    mock_gmail.access_token = "abcd efgh ijkl mnop"
    mock_gmail.config = {}

    async def _run_gmail():
        with patch("app.services.external_execution.UserIntegration") as MockUI:
            MockUI.workspace_id = "workspace_id"
            MockUI.provider = "provider"
            MockUI.status = "status"
            MockUI.is_deleted = "is_deleted"
            MockUI.find_one = AsyncMock(return_value=mock_gmail)
            with patch("app.services.external_execution._send_smtp_ssl_blocking") as mock_smtp:
                res = await ExternalExecutionService.dispatch_email(
                    ws_id,
                    {
                        "recipient_email": "lead@client.com",
                        "recipient_name": "Sara",
                        "subject": "Enterprise Proposal",
                        "body": "Hello Sara, attached is our plan.",
                    },
                )
                mock_smtp.assert_called_once()
                return res

    gmail_res = asyncio.run(_run_gmail())
    assert gmail_res["dispatched"] is True
    assert gmail_res["mode"] == "live_smtp"
    assert gmail_res["credential_source"] == "workspace_integration"
    assert gmail_res["sender_email"] == "founder@dazbrand.com"

    # Unconfigured Notion gracefully guides founder without crashing
    async def _run_unconfigured_notion():
        mock_deliv = MagicMock()
        mock_deliv.tracking_code = "SALE-1"
        mock_deliv.title = "Playbook"
        mock_deliv.content_markdown = "# Hello"
        with patch("app.services.external_execution.UserIntegration") as MockUI:
            MockUI.workspace_id = "workspace_id"
            MockUI.provider = "provider"
            MockUI.status = "status"
            MockUI.is_deleted = "is_deleted"
            MockUI.find_one = AsyncMock(return_value=None)
            with patch("app.services.external_execution.settings.NOTION_API_KEY", ""):
                return await ExternalExecutionService.sync_deliverable_to_notion(ws_id, mock_deliv)

    notion_res = asyncio.run(_run_unconfigured_notion())
    assert notion_res["synced"] is False
    assert notion_res["requires_integration_setup"] is True


def test_google_oauth_url_state_and_gmail_api_dispatch():
    from app.services.google_oauth import GoogleOAuthService, GMAIL_CONNECT_SCOPES
    from app.services.external_execution import ExternalExecutionService

    with patch("app.services.google_oauth.settings.GOOGLE_CLIENT_ID", "demo-client-id.apps.googleusercontent.com"):
        state = GoogleOAuthService.create_state("gmail_connect", {"workspace_id": "ws1", "user_id": "u1"})
        verified = GoogleOAuthService.verify_state(state, "gmail_connect")
        assert verified["workspace_id"] == "ws1"

        popup_url = GoogleOAuthService.build_authorization_url(
            scopes=GMAIL_CONNECT_SCOPES,
            redirect_uri="http://localhost:4200/integrations/gmail/callback",
            state=state,
            offline=True,
        )
        assert "accounts.google.com" in popup_url
        assert "gmail.send" in popup_url
        assert "access_type=offline" in popup_url
        assert "prompt=consent" in popup_url

    # Test Gmail REST API OAuth2 sending path
    ws_id = PydanticObjectId()
    future_exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    mock_oauth_gmail = MagicMock()
    mock_oauth_gmail.account_name = "founder@company.com"
    mock_oauth_gmail.access_token = "ya29.fake_access_token"
    mock_oauth_gmail.refresh_token = "1//fake_refresh_token"
    mock_oauth_gmail.config = {"auth_type": "oauth2", "token_expires_at": future_exp}

    mock_http_resp = MagicMock()
    mock_http_resp.status_code = 200
    mock_http_resp.json.return_value = {"id": "msg_google_9988"}

    mock_client_instance = MagicMock()
    mock_client_instance.__aenter__ = AsyncMock(return_value=mock_client_instance)
    mock_client_instance.__aexit__ = AsyncMock(return_value=None)
    mock_client_instance.post = AsyncMock(return_value=mock_http_resp)

    async def _run_oauth_send():
        with patch("app.services.external_execution.UserIntegration") as MockUI:
            MockUI.workspace_id = "workspace_id"
            MockUI.provider = "provider"
            MockUI.status = "status"
            MockUI.is_deleted = "is_deleted"
            MockUI.find_one = AsyncMock(return_value=mock_oauth_gmail)
            with patch("app.services.external_execution.httpx.AsyncClient", return_value=mock_client_instance):
                return await ExternalExecutionService.dispatch_email(
                    ws_id,
                    {
                        "recipient_email": "buyer@enterprise.com",
                        "subject": "Quick Intro",
                        "body": "Hello from Karim & Mowuzzuf.ai!",
                    },
                )

    res = asyncio.run(_run_oauth_send())
    assert res["dispatched"] is True
    assert res["mode"] == "live_gmail_oauth2"
    assert res["gmail_message_id"] == "msg_google_9988"
    assert res["sender_email"] == "founder@company.com"


def test_notion_oauth_url_and_token_url_building():
    from app.services.notion_oauth import NotionOAuthService

    with patch("app.services.notion_oauth.settings.NOTION_CLIENT_ID", "notion_oauth_client_123"):
        state = NotionOAuthService.create_state("ws_notion_1", "user_1")
        verified = NotionOAuthService.verify_state(state)
        assert verified["workspace_id"] == "ws_notion_1"

        url = NotionOAuthService.build_authorization_url(
            redirect_uri="http://localhost:8001/api/v1/ops/integrations/notion/oauth-callback",
            state=state,
        )
        assert "api.notion.com/v1/oauth/authorize" in url
        assert "owner=user" in url
        assert "notion_oauth_client_123" in url


