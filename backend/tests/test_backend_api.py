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
        "/api/v1/auth/logout",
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
        "/api/v1/nlp/evaluate/{workspace_id}",
        "/api/v1/nlp/evaluate/agents/benchmark",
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
        "/api/v1/admin/controls/public",
        "/api/v1/admin/telemetry/visit",
        "/api/v1/admin/overview",
        "/api/v1/admin/agents",
        "/api/v1/admin/agents/{catalog_id}/toggle",
        "/api/v1/admin/agents/{catalog_id}/rag",
        "/api/v1/admin/agents/{catalog_id}/rag/upload",
        "/api/v1/admin/agents/{catalog_id}/rag/{doc_id}",
        "/api/v1/admin/users",
        "/api/v1/admin/users/{user_id}/status",
        "/api/v1/admin/users/{user_id}/role",
        "/api/v1/admin/users/{user_id}",
        "/api/v1/admin/workspaces",
        "/api/v1/admin/logs",
        "/api/v1/admin/logs/auth",
        "/api/v1/admin/controls",
        "/api/v1/admin/settings",
        "/api/v1/admin/settings/rotate-key",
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
    assert _asgi_request("GET", "/api/v1/admin/overview").status_code == 401
    assert _asgi_request("GET", "/api/v1/admin/users").status_code == 401
    assert _asgi_request("PUT", "/api/v1/admin/controls", json={}).status_code == 401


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


def test_vercel_cors_langfuse_and_evaluation_pipeline():
    from app.core.config import settings
    from app.services.evaluation import EvaluationService
    from app.services.observability import ObservabilityService

    assert "https://mowuzzufai-8dhn.vercel.app" in settings.CORS_ORIGINS

    # Observability safely degrades when unconfigured
    with patch("app.services.observability.settings.LANGFUSE_PUBLIC_KEY", ""):
        assert ObservabilityService.is_enabled() is False
        assert ObservabilityService.get_langfuse_callbacks() == []

    # Run Sales Agent Benchmark (Karim)
    bench = EvaluationService.evaluate_sales_agent()
    assert bench["total_cases"] == 6
    assert bench["passed_cases"] == 6
    assert bench["pass_rate"] == 1.0

    # Verify RAG Evaluation Metrics Calculation (Hit Rate + MRR)
    from langchain_core.documents import Document

    mock_rag = MagicMock()
    mock_rag.retrieve.return_value = [
        Document(page_content="Unrelated filler text", metadata={}),
        Document(page_content="Each AI employee seat costs $5 per month.", metadata={}),
    ]
    with patch("app.rag.RAGService", return_value=mock_rag):
        rag_eval = EvaluationService.evaluate_workspace_rag(
            workspace_id="ws_eval_1",
            cases=[{"question": "Seat pricing?", "expected_keywords": ["$5", "month"]}],
        )
    assert rag_eval["hit_rate"] == 1.0
    assert rag_eval["mrr"] == 0.5  # First hit appeared at rank #2 -> 1/2 = 0.5
    assert rag_eval["avg_keyword_coverage"] == 1.0


# ==============================================================================
# 6. Admin Control Plane, RBAC & Policy Enforcement Tests
# ==============================================================================

def test_admin_rbac_and_username_login():
    from app.controllers.auth_controller import AuthController
    from app.core.security import get_current_admin, get_current_user
    from app.routes.schemas import UserLoginRequest

    admin_user = MagicMock()
    admin_user.id = PydanticObjectId()
    admin_user.email = "admin"
    admin_user.full_name = "Mowuzzuf Root Admin"
    admin_user.role = "ADMIN"
    admin_user.is_superuser = True
    admin_user.is_active = True
    admin_user.is_deleted = False
    admin_user.avatar_url = None
    admin_user.sign_in_count = 0
    admin_user.hashed_password = hash_password("Admin@123")
    admin_user.current_active_workspace_id = None
    admin_user.save = AsyncMock()

    async def _login_admin():
        with patch("app.controllers.auth_controller.User") as MockUserCls:
            MockUserCls.email = "email"
            MockUserCls.find_one = AsyncMock(return_value=admin_user)
            return await AuthController.login(
                UserLoginRequest(email="admin", password="Admin@123")
            )

    res = asyncio.run(_login_admin())
    assert res.user.email == "admin"
    assert res.user.role == "ADMIN"
    assert res.user.is_superuser is True

    # Normal user is denied 403 on admin dependency & HTTP endpoint
    regular_user = MagicMock()
    regular_user.id = PydanticObjectId()
    regular_user.email = "founder@daz.com"
    regular_user.role = "USER"
    regular_user.is_superuser = False

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(get_current_admin(regular_user))
    assert exc_info.value.status_code == 403

    try:
        app.dependency_overrides[get_current_user] = lambda: regular_user
        denied = _asgi_request("GET", "/api/v1/admin/overview")
        assert denied.status_code == 403
    finally:
        app.dependency_overrides.clear()

    allowed = asyncio.run(get_current_admin(admin_user))
    assert allowed.email == "admin"


def test_admin_controller_site_controls_and_key_rotation():
    from app.controllers.admin_controller import AdminController
    from app.routes.schemas import SiteControlsPayload

    fake_cfg = MagicMock()
    fake_cfg.maintenance_mode = False
    fake_cfg.allow_public_signup = True
    fake_cfg.allow_agent_hiring = True
    fake_cfg.strict_hitl_enforcement = True
    fake_cfg.default_seat_price_usd = 5.0
    fake_cfg.max_vault_storage_mb = 500
    fake_cfg.announcement_enabled = False
    fake_cfg.announcement_message = "Nominal"
    fake_cfg.master_api_key = "mwz_admin_sys_oldkey123456"
    fake_cfg.updated_at = datetime.now(timezone.utc)
    fake_cfg.save = AsyncMock()

    admin_actor = MagicMock()
    admin_actor.email = "admin"

    async def _run():
        with patch(
            "app.controllers.admin_controller.get_or_create_platform_config",
            AsyncMock(return_value=fake_cfg),
        ), patch("app.controllers.admin_controller.record_audit", AsyncMock()):
            updated = await AdminController.update_site_controls(
                SiteControlsPayload(
                    maintenance_mode=True,
                    allow_public_signup=False,
                    allow_agent_hiring=False,
                    strict_hitl_enforcement=True,
                    default_seat_price_usd=9.0,
                    max_vault_storage_mb=1024,
                    announcement_enabled=True,
                    announcement_message="Scheduled upgrade",
                ),
                admin_actor,
            )
            rotated = await AdminController.rotate_master_key(admin_actor)
            return updated, rotated

    controls_res, key_res = asyncio.run(_run())
    assert controls_res.maintenance_mode is True
    assert controls_res.allow_public_signup is False
    assert controls_res.default_seat_price_usd == 9.0
    assert key_res.master_api_key.startswith("mwz_admin_sys_")
    assert key_res.master_api_key != "mwz_admin_sys_oldkey123456"


def test_policy_enforcement_blocks_disabled_signup_and_paused_agent():
    from app.controllers.agent_controller import AgentController
    from app.controllers.auth_controller import AuthController
    from app.routes.schemas import AgentHireRequest, UserRegisterRequest

    disabled_signup_cfg = MagicMock()
    disabled_signup_cfg.allow_public_signup = False

    async def _try_signup():
        with patch(
            "app.controllers.auth_controller.get_policy_config_safe",
            AsyncMock(return_value=disabled_signup_cfg),
        ), patch("app.controllers.auth_controller.record_auth_activity", AsyncMock()):
            await AuthController.register(
                UserRegisterRequest(
                    email="blocked@daz.com",
                    password="StrongPass!2026",
                    full_name="Blocked User",
                )
            )

    with pytest.raises(HTTPException) as signup_exc:
        asyncio.run(_try_signup())
    assert signup_exc.value.status_code == 403

    # Test hiring disabled globally
    ws_id = PydanticObjectId()
    cat_id = PydanticObjectId()
    mock_ws = MagicMock()
    mock_ws.id = ws_id
    mock_user = MagicMock()
    mock_user.id = PydanticObjectId()

    hiring_off_cfg = MagicMock()
    hiring_off_cfg.allow_agent_hiring = False

    async def _try_hire_global_off():
        with patch(
            "app.controllers.agent_controller.verify_workspace_access",
            AsyncMock(return_value=mock_ws),
        ), patch(
            "app.controllers.agent_controller.get_policy_config_safe",
            AsyncMock(return_value=hiring_off_cfg),
        ):
            await AgentController.hire_agent(
                str(ws_id), mock_user, AgentHireRequest(catalog_id=str(cat_id))
            )

    with pytest.raises(HTTPException) as hire_exc_1:
        asyncio.run(_try_hire_global_off())
    assert hire_exc_1.value.status_code == 403

    # Test hiring a specific paused agent template
    hiring_on_cfg = MagicMock()
    hiring_on_cfg.allow_agent_hiring = True
    paused_agent = MagicMock()
    paused_agent.id = cat_id
    paused_agent.name = "Karim"
    paused_agent.is_deleted = False
    paused_agent.is_enabled = False

    async def _try_hire_paused_agent():
        with patch(
            "app.controllers.agent_controller.verify_workspace_access",
            AsyncMock(return_value=mock_ws),
        ), patch(
            "app.controllers.agent_controller.get_policy_config_safe",
            AsyncMock(return_value=hiring_on_cfg),
        ), patch(
            "app.controllers.agent_controller.AgentCatalog.get",
            AsyncMock(return_value=paused_agent),
        ):
            await AgentController.hire_agent(
                str(ws_id), mock_user, AgentHireRequest(catalog_id=str(cat_id))
            )

    with pytest.raises(HTTPException) as hire_exc_2:
        asyncio.run(_try_hire_paused_agent())
    assert hire_exc_2.value.status_code == 403


# ==============================================================================
# 7. Joint Workspace + Global Agent RAG & Real-Time SSE Streaming Tests
# ==============================================================================

def test_joint_workspace_and_global_agent_rag_filter():
    from langchain_core.documents import Document
    from app.ai.tools.rag_tool import (
        active_agent_catalog_id_ctx,
        build_rag_scope_filter,
        query_workspace_knowledge,
    )
    from app.rag.retrivar.retriver import _matches_metadata_filter

    cat_id = str(PydanticObjectId())
    ws_id = str(PydanticObjectId())

    token = active_agent_catalog_id_ctx.set(cat_id)
    try:
        flt = build_rag_scope_filter(workspace_id=ws_id)
        assert flt == {"workspace_id": {"$in": [ws_id, f"global_agent_{cat_id}"]}}
        assert _matches_metadata_filter({"workspace_id": ws_id}, flt) is True
        assert _matches_metadata_filter({"workspace_id": f"global_agent_{cat_id}"}, flt) is True
        assert _matches_metadata_filter({"workspace_id": "other_ws"}, flt) is False

        mock_rag = MagicMock()
        mock_rag.retrieve.return_value = [
            Document(
                page_content="Brand pricing is $5/seat.",
                metadata={"workspace_id": ws_id, "title": "Pricing.md", "section": "Plans"},
            ),
            Document(
                page_content="Always handle price objections via ROI framing.",
                metadata={
                    "workspace_id": f"global_agent_{cat_id}",
                    "title": "Sales_Bible.pdf",
                    "section": "Objections",
                },
            ),
        ]
        with patch("app.rag.RAGService", return_value=mock_rag):
            ctx = query_workspace_knowledge("pricing objections", workspace_id=ws_id, limit=4)

        assert "(Brand Workspace): Pricing.md" in ctx
        assert "(Global Agent Playbook): Sales_Bible.pdf" in ctx
    finally:
        active_agent_catalog_id_ctx.reset(token)


def test_real_time_sse_token_streaming():
    from app.controllers.chat_controller import ChatController
    from app.enums import AgentCategory, AgentStatus
    from app.routes.schemas import ChatTurnResponse

    ws_id = PydanticObjectId()
    conv_id = PydanticObjectId()
    hired_id = PydanticObjectId()
    cat_id = PydanticObjectId()

    mock_user = MagicMock()
    mock_user.id = PydanticObjectId()
    mock_user.full_name = "Ziad"

    mock_ws = MagicMock()
    mock_ws.id = ws_id
    mock_ws.name = "DAZ"
    mock_ws.industry = "AI"
    mock_ws.brand_description = "Autonomous AI workforce"
    mock_ws.target_audience = "Founders"
    mock_ws.website_url = None
    mock_ws.settings = None

    mock_conv = MagicMock()
    mock_conv.id = conv_id

    mock_hired = MagicMock()
    mock_hired.id = hired_id
    mock_hired.catalog_id = cat_id
    mock_hired.name = "Nora"
    mock_hired.title = "Marketing Specialist"
    mock_hired.category = AgentCategory.MARKETING_SPECIALIST
    mock_hired.status = AgentStatus.ACTIVE
    mock_hired.custom_instructions = None

    mock_user_msg = MagicMock()
    mock_user_msg.id = PydanticObjectId()
    mock_user_msg.conversation_id = conv_id
    mock_user_msg.workspace_id = ws_id

    class _MockLLM:
        async def astream(self, messages, config=None):
            for word in ["Hello ", "Founder", "!"]:
                chunk = MagicMock()
                chunk.content = word
                yield chunk

    captured_turns = []

    async def _fake_persist(ws, conv, hired, user_prompt, user_msg, agent_result):
        captured_turns.append(agent_result["reply"])
        msg_dto = {
            "id": str(PydanticObjectId()),
            "conversation_id": str(conv_id),
            "workspace_id": str(ws_id),
            "sender": "agent",
            "sender_name": "Alex",
            "content": agent_result["reply"],
            "thought_process": None,
            "deliverable_ids": [],
            "metadata": {},
            "created_at": datetime.now(timezone.utc),
        }
        user_dto = dict(msg_dto, sender="user", sender_name="Ziad", content=user_prompt)
        return ChatTurnResponse(user_message=user_dto, assistant_message=msg_dto)

    async def _run_stream():
        events = []
        with patch.object(
            ChatController,
            "_prepare_turn_context",
            AsyncMock(return_value=(mock_ws, mock_conv, mock_hired, [], mock_user_msg)),
        ), patch.object(
            ChatController,
            "_persist_assistant_turn",
            side_effect=_fake_persist,
        ), patch(
            "app.controllers.chat_controller._load_brand_summary",
            AsyncMock(return_value=("Brand: DAZ", "")),
        ), patch(
            "app.controllers.chat_controller.AgentCatalog.get",
            AsyncMock(return_value=None),
        ), patch(
            "app.controllers.chat_controller.query_workspace_knowledge",
            return_value="[Source 1 (Global Agent Playbook): CoFounder.md]\nThink ROI.",
        ), patch(
            "app.ai.agents.marketing.agent.query_workspace_knowledge",
            return_value="[Source 1 (Global Agent Playbook): CoFounder.md]\nThink ROI.",
        ), patch(
            "app.ai.orchestration.graph.get_llm",
            return_value=_MockLLM(),
        ), patch(
            "app.ai.agents.marketing.agent.get_marketing_llm",
            return_value=_MockLLM(),
        ):
            async for raw in ChatController.stream_message(
                str(ws_id), str(conv_id), mock_user, "Give me growth advice"
            ):
                events.append(raw)
        return events

    stream_output = asyncio.run(_run_stream())
    joined = "".join(stream_output)
    assert "event: status" in joined
    assert 'event: token\ndata: {"text": "Hello "}' in joined
    assert 'event: token\ndata: {"text": "Founder"}' in joined
    assert 'event: token\ndata: {"text": "!"}' in joined
    assert "event: done" in joined
    assert captured_turns == ["Hello Founder!"]


def test_alex_supervisor_orchestrator_delegation_and_upsell():
    import json
    from langchain_core.messages import ToolMessage
    from app.ai.orchestration.routing import active_hired_roles_ctx, evaluate_specialist_availability
    from app.ai.orchestration.supervisor import (
        active_orchestrator_ctx,
        delegate_to_specialist,
        extract_tool_artifacts,
    )

    # 1. Shared specialist guard works uniformly across Arabic/English aliases & all 6 agents
    t_roles = active_hired_roles_ctx.set({"cofounder_orchestrator", "sales_specialist"})
    try:
        upsell_res = evaluate_specialist_availability("تسويق")
        assert upsell_res["is_hired"] is False
        assert upsell_res["action"] == "marketplace_upsell"
        assert upsell_res["marketplace_card"]["agent_name"] == "Nora"

        hired_res = evaluate_specialist_availability("كريم")
        assert hired_res["is_hired"] is True
        assert hired_res["can_delegate"] is True
        assert hired_res["specialist"]["name"] == "Karim"

        # 2. Delegating to unhired Nora returns Upsell card without executing specialist
        async def _try_unhired():
            return await delegate_to_specialist.ainvoke(
                {"specialist_role": "marketing", "task_description": "Write launch ads"}
            )

        unhired_out = asyncio.run(_try_unhired())
        assert unhired_out["action"] == "marketplace_upsell"
        assert unhired_out["marketplace_card"]["agent_name"] == "Nora"

        # 3. Delegating to hired Karim propagates deliverables & pending approvals cleanly
        fake_sales = MagicMock()
        fake_sales.reply = "Prepared outreach plan and draft email."
        fake_sales.deliverable = MagicMock()
        fake_sales.deliverable.model_dump.return_value = {
            "title": "B2B Sales Playbook",
            "deliverable_type": "sales_playbook",
            "content": "# Playbook",
        }
        fake_sales.pending_approval = MagicMock()
        fake_sales.pending_approval.model_dump.return_value = {
            "action_type": "email_outreach",
            "destination_platform": "Gmail",
            "payload": {"recipient_email": "lead@daz.com"},
        }
        fake_sales.sentiment_analysis = None

        ctx_token = active_orchestrator_ctx.set(
            {"workspace_id": "ws_123", "brand_summary": "Brand: DAZ", "memories_summary": ""}
        )
        try:
            async def _try_hired_sales():
                with patch(
                    "app.ai.agents.sales.agent.run_sales_agent",
                    AsyncMock(return_value=fake_sales),
                ):
                    return await delegate_to_specialist.ainvoke(
                        {"specialist_role": "sales", "task_description": "Draft outreach to lead@daz.com"}
                    )

            delegated = asyncio.run(_try_hired_sales())
        finally:
            active_orchestrator_ctx.reset(ctx_token)

        assert delegated["status"] == "delegated_success"
        assert delegated["specialist_name"] == "Karim"
        assert delegated["deliverable"]["title"] == "B2B Sales Playbook"
        assert delegated["pending_approval"]["destination_platform"] == "Gmail"

        # 4. ToolMessage artifact extractor pulls deliverable, approval, and upsell cleanly
        artifacts = extract_tool_artifacts(
            [
                ToolMessage(content=json.dumps(delegated), tool_call_id="tc_1"),
                ToolMessage(content=json.dumps(unhired_out), tool_call_id="tc_2"),
            ]
        )
        assert artifacts["delegated_agents"] == ["Karim"]
        assert artifacts["deliverable"]["title"] == "B2B Sales Playbook"
        assert artifacts["pending_approval"]["destination_platform"] == "Gmail"
        assert artifacts["marketplace_upsell"]["agent_name"] == "Nora"
    finally:
        active_hired_roles_ctx.reset(t_roles)


def test_beanie2_uses_pymongo_async_mongo_client():
    from pymongo import AsyncMongoClient
    from app.core.database import _create_async_mongo_client

    client = _create_async_mongo_client("mongodb://localhost:27017")
    assert isinstance(client, AsyncMongoClient)
    assert hasattr(client, "append_metadata")
    asyncio.run(client.close())


def test_salma_finance_wired_into_chat_and_supervisor():
    from app.ai.orchestration.routing import active_hired_roles_ctx
    from app.ai.orchestration.supervisor import active_orchestrator_ctx, delegate_to_specialist
    from app.controllers.chat_controller import _run_specialist_agent
    from app.enums import AgentCategory

    fake_deliv = MagicMock()
    fake_deliv.model_dump.return_value = {
        "title": "Runway Analysis",
        "deliverable_type": "financial_model",
        "content": "# Runway\n\n12 months",
    }
    fake_fin = MagicMock()
    fake_fin.reply = "Your runway is 12.0 months."
    fake_fin.deliverable = fake_deliv
    fake_fin.follow_up_suggestions = ["Simulate 20% burn cut?"]

    ws = MagicMock()
    ws.id = PydanticObjectId()
    hired = MagicMock()
    hired.catalog_id = PydanticObjectId()
    hired.name = "Salma"
    hired.title = "Financial Analyst"
    hired.category = AgentCategory.FINANCIAL_ANALYST
    hired.custom_instructions = None

    runtime_stub = {
        "callbacks": [],
        "brand_summary": "Brand: DAZ",
        "memories_summary": "",
        "hired_role_values": {"financial_analyst"},
        "lc_history": [],
    }

    async def _run_direct():
        with patch(
            "app.controllers.chat_controller._build_specialist_runtime_inputs",
            AsyncMock(return_value=runtime_stub),
        ), patch(
            "app.ai.agents.finance.agent.run_finance_agent",
            AsyncMock(return_value=fake_fin),
        ):
            return await _run_specialist_agent(ws, hired, "Calculate my runway", [])

    res_direct = asyncio.run(_run_direct())
    assert res_direct["reply"] == "Your runway is 12.0 months."
    assert res_direct["deliverable"]["deliverable_type"] == "financial_model"
    assert res_direct["follow_up_suggestions"] == ["Simulate 20% burn cut?"]

    t_roles = active_hired_roles_ctx.set({"cofounder_orchestrator", "financial_analyst"})
    t_ctx = active_orchestrator_ctx.set({"workspace_id": str(ws.id), "brand_summary": "DAZ", "memories_summary": ""})
    try:
        async def _run_delegated():
            with patch(
                "app.ai.agents.finance.agent.run_finance_agent",
                AsyncMock(return_value=fake_fin),
            ):
                return await delegate_to_specialist.ainvoke(
                    {"specialist_role": "finance", "task_description": "Compute runway"}
                )

        res_del = asyncio.run(_run_delegated())
        assert res_del["status"] == "delegated_success"
        assert res_del["specialist_name"] == "Salma"
        assert res_del["deliverable"]["title"] == "Runway Analysis"
    finally:
        active_orchestrator_ctx.reset(t_ctx)
        active_hired_roles_ctx.reset(t_roles)


def test_sales_numeric_guardrail_and_gated_salma_break_even():
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from app.ai.agents.sales.agent import audit_sales_commercial_numbers
    from app.ai.agents.sales.tools import (
        active_hired_roles_ctx,
        check_deal_break_even_with_salma,
    )

    msgs = [
        SystemMessage(content="Verified pricing tier: $500/month with max 15% annual discount."),
        HumanMessage(content="Send follow-up email and plan a Day 14 cadence."),
        AIMessage(content="Draft ready."),
    ]

    # Grounded prices & harmless cadence numbers pass cleanly
    clean_bad = audit_sales_commercial_numbers(
        "Day 14 follow-up: our plan is $500/mo with 15% discount.", msgs
    )
    assert clean_bad == []

    # Invented discount or price is flagged
    invented_bad = audit_sales_commercial_numbers(
        "Special offer: only $999/mo with 40% discount!", msgs
    )
    assert 999.0 in invented_bad
    assert 40.0 in invented_bad

    # Break-even tool gates on Salma subscription
    t1 = active_hired_roles_ctx.set({"sales_specialist"})
    try:
        gated = check_deal_break_even_with_salma.invoke(
            {
                "fixed_costs_monthly": 10000,
                "price_per_unit_after_discount": 80,
                "variable_cost_per_unit": 30,
            }
        )
        assert gated["is_hired"] is False
        assert gated["action"] == "marketplace_upsell"
        assert gated["marketplace_card"]["agent_name"] == "Salma"
    finally:
        active_hired_roles_ctx.reset(t1)

    t2 = active_hired_roles_ctx.set({"sales_specialist", "financial_analyst"})
    try:
        computed = check_deal_break_even_with_salma.invoke(
            {
                "fixed_costs_monthly": 10000,
                "price_per_unit_after_discount": 80,
                "variable_cost_per_unit": 30,
            }
        )
        assert computed["status"] == "computed_via_salma"
        assert computed["break_even_units"] == 200
    finally:
        active_hired_roles_ctx.reset(t2)



