"""
Admin Control Plane Controller
------------------------------
Encapsulates Platform Admin operations:
- Public site policy snapshot & route-level traffic telemetry.
- Overview KPIs across users, workspaces, agents, documents, and security logs.
- Global AI agent enable/disable toggles and Admin per-agent Global RAG Vault management.
- User & Workspace administration (RBAC role/status toggling, user provisioning, deletion).
- Auth/Audit/Traffic logs, Site Controls, AI Runtime & Security Settings, and Master API Key rotation.
"""

import logging
import re
import secrets
from pathlib import Path
from typing import Dict, List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings
from app.core.security import hash_password, parse_object_id
from app.enums import AgentStatus
from app.models.admin import (
    AdminAuditEntry,
    AgentGlobalDocument,
    AuthActivityLog,
    PageTrafficStat,
    PlatformConfig,
)
from app.models.agent import AgentCatalog, HiredAgent
from app.models.base import utc_now
from app.models.subscription import WorkspaceSubscription
from app.models.chat import Conversation
from app.models.deliverable import Deliverable
from app.models.memory import DocumentMetadata
from app.models.user import User
from app.models.workspace import Workspace
from app.rag.configuration.settings import settings as rag_settings
from app.rag.ingestion.chunker import chunk_documents
from app.rag.ingestion.loader import load_workspace_file
from app.routes.schemas.admin_schema import (
    AdminAgentCrawlRequest,
    AdminAgentCrawlResponse,
    AdminAgentItemResponse,
    AdminAuditEntryResponse,
    AdminCreateUserRequest,
    AdminLogsResponse,
    AdminOverviewResponse,
    AdminUserItemResponse,
    AdminWorkspaceItemResponse,
    AgentGlobalRagFileResponse,
    AuthLogItemResponse,
    PageTrafficItemResponse,
    PublicSiteControlsResponse,
    RotateMasterKeyResponse,
    SiteControlsPayload,
    SystemSettingsResponse,
    SystemSettingsUpdateRequest,
    TrackPageVisitRequest,
    TrackPageVisitResponse,
)

logger = logging.getLogger(__name__)

_ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx", ".csv"}
_MAX_FILE_BYTES = 25 * 1024 * 1024
_MAX_STORED_VISITOR_KEYS = 5000


def _safe_filename(filename: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", Path(filename).name)


def _global_agent_upload_dir(catalog_id: str) -> Path:
    target = rag_settings.data_dir / "global_agent_rag" / str(catalog_id)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _mask_master_key(raw_key: str) -> str:
    if len(raw_key) <= 18:
        return "mwz_***"
    return f"{raw_key[:14]}...{raw_key[-4:]}"


def _to_public_controls(cfg: PlatformConfig) -> PublicSiteControlsResponse:
    return PublicSiteControlsResponse(
        maintenance_mode=cfg.maintenance_mode,
        allow_public_signup=cfg.allow_public_signup,
        allow_agent_hiring=cfg.allow_agent_hiring,
        strict_hitl_enforcement=cfg.strict_hitl_enforcement,
        default_seat_price_usd=cfg.default_seat_price_usd,
        max_vault_storage_mb=cfg.max_vault_storage_mb,
        announcement_enabled=cfg.announcement_enabled,
        announcement_message=cfg.announcement_message,
    )


def _to_auth_log_item(log: AuthActivityLog) -> AuthLogItemResponse:
    return AuthLogItemResponse(
        id=str(log.id),
        email=log.email,
        full_name=log.full_name,
        event_type=log.event_type,
        status=log.status,
        ip_address=log.ip_address,
        device=log.device,
        detail=log.detail,
        created_at=log.created_at,
    )


def _to_page_traffic_item(stat: PageTrafficStat) -> PageTrafficItemResponse:
    return PageTrafficItemResponse(
        id=str(stat.id),
        route=stat.route,
        label=stat.label,
        views=stat.views,
        unique_visitors=stat.unique_visitors,
        updated_at=stat.updated_at,
    )


def _to_audit_entry_item(entry: AdminAuditEntry) -> AdminAuditEntryResponse:
    return AdminAuditEntryResponse(
        id=str(entry.id),
        actor=entry.actor,
        action=entry.action,
        target=entry.target,
        created_at=entry.created_at,
    )


def _to_global_rag_item(doc: AgentGlobalDocument) -> AgentGlobalRagFileResponse:
    return AgentGlobalRagFileResponse(
        id=str(doc.id),
        catalog_id=str(doc.catalog_id),
        agent_name=doc.agent_name,
        filename=doc.filename,
        mime_type=doc.mime_type,
        size_bytes=doc.size_bytes,
        file_size_bytes=doc.size_bytes,
        chunks_count=doc.chunks_count,
        uploaded_by=doc.uploaded_by,
        created_at=doc.created_at,
    )


def _to_system_settings_response(cfg: PlatformConfig) -> SystemSettingsResponse:
    langfuse_ok = bool(settings.LANGFUSE_PUBLIC_KEY and settings.LANGFUSE_SECRET_KEY)
    return SystemSettingsResponse(
        default_llm_model=cfg.default_llm_model,
        embedding_model=cfg.embedding_model,
        rag_top_k=cfg.rag_top_k,
        cosine_threshold=cfg.cosine_threshold,
        log_retention_days=cfg.log_retention_days,
        enforce_strong_passwords=cfg.enforce_strong_passwords,
        auto_block_repeated_failures=cfg.auto_block_repeated_failures,
        max_failed_login_attempts=cfg.max_failed_login_attempts,
        master_api_key_masked=_mask_master_key(cfg.master_api_key),
        langfuse_enabled=langfuse_ok,
        updated_at=cfg.updated_at,
    )


async def get_or_create_platform_config() -> PlatformConfig:
    """Returns singleton PlatformConfig, creating defaults cleanly if absent or uninitialized."""
    cfg = await PlatformConfig.find_one(PlatformConfig.config_key == "global")
    if cfg is None:
        cfg = PlatformConfig(config_key="global")
        await cfg.insert()
    from app.rag.configuration.runtime_policy import update_runtime_rag_policy

    update_runtime_rag_policy(
        rag_top_k=cfg.rag_top_k,
        max_vault_storage_mb=cfg.max_vault_storage_mb,
    )
    return cfg


async def get_policy_config_safe() -> Optional[PlatformConfig]:
    """Reads PlatformConfig without raising if DB is uninitialized in unit tests."""
    try:
        return await get_or_create_platform_config()
    except Exception as exc:
        logger.debug("Skipping PlatformConfig lookup: %s", exc)
        return None


async def record_audit(actor: str, action: str, target: str) -> None:
    """Writes an immutable administrative audit entry without blocking caller on non-critical DB failure."""
    try:
        entry = AdminAuditEntry(actor=actor, action=action, target=target)
        await entry.insert()
    except Exception as exc:
        logger.warning("Failed to record admin audit entry (%s): %s", action, exc)


async def record_auth_activity(
    email: str,
    event_type: str,
    auth_status: str,
    full_name: str = "User",
    detail: str = "",
    ip_address: str = "API Client",
    device: str = "Web Client",
) -> None:
    """Records a security/auth event cleanly, safe against unit-test mock environments."""
    try:
        log = AuthActivityLog(
            email=email,
            full_name=full_name,
            event_type=event_type,
            status=auth_status,
            ip_address=ip_address,
            device=device,
            detail=detail,
        )
        await log.insert()
    except Exception as exc:
        logger.debug("Skipping auth activity persistence (%s): %s", event_type, exc)


class AdminController:
    """Control-plane business logic for Platform Administrators and public telemetry."""

    @staticmethod
    async def get_public_site_controls() -> PublicSiteControlsResponse:
        cfg = await get_or_create_platform_config()
        return _to_public_controls(cfg)

    @staticmethod
    async def track_page_visit(
        request: TrackPageVisitRequest,
        fallback_visitor_key: str = "anonymous",
    ) -> TrackPageVisitResponse:
        route = request.route.strip() or "/"
        label = (request.label or "").strip() or route.strip("/").replace("-", " ").title() or "Landing Page"
        visitor_key = (request.visitor_key or fallback_visitor_key).strip()[:120]

        stat = await PageTrafficStat.find_one(PageTrafficStat.route == route)
        if not stat:
            stat = PageTrafficStat(
                route=route,
                label=label,
                views=1,
                unique_visitors=1 if visitor_key else 0,
                visitor_keys=[visitor_key] if visitor_key else [],
            )
            await stat.insert()
        else:
            stat.views += 1
            stat.label = label or stat.label
            if visitor_key and visitor_key not in stat.visitor_keys:
                if len(stat.visitor_keys) < _MAX_STORED_VISITOR_KEYS:
                    stat.visitor_keys.append(visitor_key)
                stat.unique_visitors += 1
            stat.updated_at = utc_now()
            await stat.save()

        return TrackPageVisitResponse(
            route=stat.route,
            label=stat.label,
            views=stat.views,
            unique_visitors=stat.unique_visitors,
        )

    @staticmethod
    async def get_overview() -> AdminOverviewResponse:
        cfg = await get_or_create_platform_config()
        users = await User.find_all().to_list()
        agents = await AgentCatalog.find_all().to_list()
        hires = await HiredAgent.find_all().to_list()
        workspaces = await Workspace.find_all().to_list()
        docs = await DocumentMetadata.find(DocumentMetadata.is_deleted == False).to_list()
        global_docs = await AgentGlobalDocument.find_all().to_list()
        conversations_count = await Conversation.find_all().count()
        deliverables_count = await Deliverable.find_all().count()

        auth_logs = await AuthActivityLog.find_all().sort("-created_at").limit(100).to_list()
        traffic_stats = await PageTrafficStat.find_all().sort("-views").to_list()
        audit_logs = await AdminAuditEntry.find_all().sort("-created_at").limit(15).to_list()

        active_users = sum(1 for u in users if u.is_active)
        suspended_users = len(users) - active_users
        total_sign_ins = sum(u.sign_in_count for u in users)
        blocked_logins = sum(1 for log in auth_logs if log.status == "BLOCKED")
        total_page_views = sum(stat.views for stat in traffic_stats)
        total_unique_visitors = sum(stat.unique_visitors for stat in traffic_stats)
        enabled_agents = sum(1 for a in agents if a.is_enabled)

        return AdminOverviewResponse(
            total_users=len(users),
            active_users=active_users,
            suspended_users=suspended_users,
            total_sign_ins=total_sign_ins,
            blocked_logins=blocked_logins,
            total_page_views=total_page_views,
            total_unique_visitors=total_unique_visitors,
            total_agents=len(agents),
            enabled_agents=enabled_agents,
            paused_agents=len(agents) - enabled_agents,
            total_hires=len(hires),
            total_conversations=conversations_count,
            total_deliverables=deliverables_count,
            total_workspaces=len(workspaces),
            total_documents=len(docs),
            total_global_rag_docs=len(global_docs),
            top_visited_pages=[_to_page_traffic_item(s) for s in traffic_stats[:8]],
            site_controls=_to_public_controls(cfg),
            recent_auth_logs=[_to_auth_log_item(l) for l in auth_logs[:15]],
            recent_audit_logs=[_to_audit_entry_item(e) for e in audit_logs],
        )

    @staticmethod
    async def get_agents_admin() -> List[AdminAgentItemResponse]:
        agents = await AgentCatalog.find_all().to_list()
        hires = await HiredAgent.find_all().to_list()
        conversations = await Conversation.find_all().to_list()
        deliverables = await Deliverable.find_all().to_list()
        global_docs = await AgentGlobalDocument.find_all().sort("-created_at").to_list()

        hires_by_catalog: Dict[str, List[HiredAgent]] = {}
        hire_to_catalog: Dict[str, str] = {}
        for h in hires:
            cid = str(h.catalog_id)
            hires_by_catalog.setdefault(cid, []).append(h)
            hire_to_catalog[str(h.id)] = cid

        conv_counts: Dict[str, int] = {}
        for c in conversations:
            cid = hire_to_catalog.get(str(c.hired_agent_id))
            if cid:
                conv_counts[cid] = conv_counts.get(cid, 0) + 1

        deliv_counts: Dict[str, int] = {}
        for d in deliverables:
            cid = hire_to_catalog.get(str(d.hired_agent_id))
            if cid:
                deliv_counts[cid] = deliv_counts.get(cid, 0) + 1

        docs_by_catalog: Dict[str, List[AgentGlobalDocument]] = {}
        for gd in global_docs:
            docs_by_catalog.setdefault(str(gd.catalog_id), []).append(gd)

        items: List[AdminAgentItemResponse] = []
        for agent in agents:
            cid = str(agent.id)
            agent_hires = hires_by_catalog.get(cid, [])
            agent_docs = docs_by_catalog.get(cid, [])
            active_hires = sum(1 for h in agent_hires if h.status == AgentStatus.ACTIVE)

            items.append(
                AdminAgentItemResponse(
                    id=cid,
                    name=agent.name,
                    title=agent.title,
                    category=agent.category,
                    source=agent.source,
                    avatar_url=agent.avatar_url,
                    short_bio=agent.short_bio,
                    monthly_price=agent.monthly_price,
                    is_official=agent.is_official,
                    is_star_agent=agent.is_star_agent,
                    is_enabled=agent.is_enabled,
                    hired_count=len(agent_hires),
                    active_hires=active_hires,
                    conversations_count=conv_counts.get(cid, 0),
                    deliverables_count=deliv_counts.get(cid, 0),
                    global_rag_count=len(agent_docs),
                    rag_docs_count=len(agent_docs),
                    global_rag_files=[_to_global_rag_item(gd) for gd in agent_docs],
                )
            )
        return items

    @staticmethod
    async def toggle_agent(
        catalog_id: str,
        is_enabled: bool,
        admin_user: User,
    ) -> AdminAgentItemResponse:
        obj_id = parse_object_id(catalog_id, label="catalog_id")
        agent = await AgentCatalog.get(obj_id)
        if not agent:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent catalog template not found.",
            )

        agent.is_enabled = is_enabled
        agent.updated_at = utc_now()
        await agent.save()

        state_label = "ENABLED" if is_enabled else "PAUSED"
        await record_audit(
            actor=admin_user.email,
            action=f"AGENT_{state_label}",
            target=f"{agent.name} ({agent.id})",
        )

        all_items = await AdminController.get_agents_admin()
        for item in all_items:
            if item.id == str(agent.id):
                return item
        raise HTTPException(status_code=500, detail="Failed to reload agent state.")

    @staticmethod
    async def list_agent_rag_files(catalog_id: str) -> List[AgentGlobalRagFileResponse]:
        obj_id = parse_object_id(catalog_id, label="catalog_id")
        agent = await AgentCatalog.get(obj_id)
        if not agent:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent catalog template not found.",
            )
        docs = (
            await AgentGlobalDocument.find(AgentGlobalDocument.catalog_id == obj_id)
            .sort("-created_at")
            .to_list()
        )
        return [_to_global_rag_item(d) for d in docs]

    @staticmethod
    async def upload_agent_rag_file(
        catalog_id: str,
        file: UploadFile,
        admin_user: User,
    ) -> AgentGlobalRagFileResponse:
        obj_id = parse_object_id(catalog_id, label="catalog_id")
        agent = await AgentCatalog.get(obj_id)
        if not agent:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent catalog template not found.",
            )

        original_name = file.filename or "knowledge.txt"
        if Path(original_name).suffix.lower() not in _ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file type. Allowed extensions: .pdf, .docx, .txt, .md, .csv",
            )

        contents = await file.read()
        file_size = len(contents)
        if file_size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        if file_size > _MAX_FILE_BYTES:
            raise HTTPException(status_code=400, detail="File exceeds 25 MB limit.")

        doc_id = PydanticObjectId()
        scope_id = f"global_agent_{agent.id}"
        target_path = _global_agent_upload_dir(str(agent.id)) / f"{doc_id}_{_safe_filename(original_name)}"
        target_path.write_bytes(contents)

        chunks_count = 0
        try:
            loaded_docs = load_workspace_file(
                file_path=target_path,
                workspace_id=scope_id,
                document_id=str(doc_id),
                original_filename=original_name,
            )
            chunks = chunk_documents(loaded_docs, inject_context=True)
            if chunks:
                from app.rag.retrivar.retriver import invalidate_bm25_cache
                from app.rag.retrivar.vector_store import create_vector_store

                create_vector_store(chunks)
                invalidate_bm25_cache()
                chunks_count = len(chunks)
        except Exception as exc:
            target_path.unlink(missing_ok=True)
            logger.error("Global Agent RAG ingestion failed: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Global RAG ingestion failed: {exc}",
            )

        global_doc = AgentGlobalDocument(
            id=doc_id,
            catalog_id=agent.id,
            agent_name=agent.name,
            filename=original_name,
            mime_type=file.content_type or "application/octet-stream",
            size_bytes=file_size,
            chunks_count=chunks_count,
            uploaded_by=admin_user.email,
        )
        await global_doc.insert()

        await record_audit(
            actor=admin_user.email,
            action="UPLOAD_GLOBAL_AGENT_RAG",
            target=f"{agent.name} :: {original_name} ({chunks_count} chunks)",
        )
        return _to_global_rag_item(global_doc)

    @staticmethod
    async def crawl_agent_rag_url(
        catalog_id: str,
        body: AdminAgentCrawlRequest,
        admin_user: User,
        http_client=None,
    ) -> AdminAgentCrawlResponse:
        from urllib.parse import urlparse
        import httpx
        from langchain_core.documents import Document
        from app.services.web_crawler import (
            discover_priority_links,
            html_to_clean_markdown,
            is_safe_public_url,
        )

        obj_id = parse_object_id(catalog_id, label="catalog_id")
        agent = await AgentCatalog.get(obj_id)
        if not agent:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent catalog template not found.",
            )

        normalized_url = (body.url or "").strip()
        if normalized_url and not normalized_url.startswith(("http://", "https://")):
            normalized_url = "https://" + normalized_url

        if not normalized_url or not is_safe_public_url(normalized_url):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or unsafe public URL for crawling: {body.url}",
            )

        scope_id = f"global_agent_{agent.id}"
        max_pages = max(1, min(int(body.max_pages or 3), 10))
        headers = {"User-Agent": "MowuzzufBot/1.0 (+https://mowuzzuf.ai)"}

        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=18.0, follow_redirects=True, headers=headers)

        crawled_pages: List[tuple[str, str, str]] = []
        errors: List[str] = []

        try:
            async def _fetch(target: str) -> Optional[str]:
                try:
                    resp = await client.get(target)
                    if resp.status_code >= 400:
                        errors.append(f"{target}: HTTP {resp.status_code}")
                        return None
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if ctype and not any(t in ctype for t in ("text/html", "text/plain", "text/markdown", "application/xhtml")):
                        errors.append(f"{target}: unsupported content-type ({ctype})")
                        return None
                    return resp.text
                except Exception as exc:
                    errors.append(f"{target}: {exc}")
                    return None

            seed_html = await _fetch(normalized_url)
            discovered: List[str] = []
            if seed_html:
                title, md_body, links = html_to_clean_markdown(seed_html, normalized_url)
                if md_body.strip():
                    crawled_pages.append((normalized_url, title, md_body))
                if max_pages > 1:
                    discovered = discover_priority_links(links, normalized_url, max_links=max_pages)

            for sub_url in discovered:
                if len(crawled_pages) >= max_pages:
                    break
                sub_html = await _fetch(sub_url)
                if not sub_html:
                    continue
                sub_title, sub_md, _ = html_to_clean_markdown(sub_html, sub_url)
                if sub_md.strip():
                    crawled_pages.append((sub_url, sub_title, sub_md))
        finally:
            if owns_client:
                await client.aclose()

        if not crawled_pages:
            detail_msg = "; ".join(errors[:2]) if errors else "No readable text content found at that URL."
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not extract RAG content from URL: {detail_msg}",
            )

        from app.rag.retrivar.retriver import invalidate_bm25_cache
        from app.rag.retrivar.vector_store import create_vector_store

        created_docs: List[AgentGlobalRagFileResponse] = []
        total_chunks = 0
        upload_dir = _global_agent_upload_dir(str(agent.id))

        for page_url, page_title, md_text in crawled_pages:
            doc_id = PydanticObjectId()
            parsed = urlparse(page_url)
            slug_part = re.sub(r"[^a-zA-Z0-9_-]+", "_", (parsed.path or "").strip("/"))[:40].strip("_")
            host_part = _safe_filename(parsed.netloc or "web")
            filename = f"{host_part}_{slug_part}.md" if slug_part else f"{host_part}.md"

            full_md = f"# {page_title}\nSource: {page_url}\n\n{md_text}".strip()
            raw_bytes = full_md.encode("utf-8")
            (upload_dir / f"{doc_id}_{filename}").write_bytes(raw_bytes)

            lc_doc = Document(
                page_content=full_md,
                metadata={
                    "workspace_id": scope_id,
                    "document_id": str(doc_id),
                    "source": page_url,
                    "title": page_title,
                    "type": "global_web_rag",
                    "section": f"Web Playbook ({agent.name})",
                    "source_format": "md",
                },
            )
            chunks = chunk_documents([lc_doc], inject_context=True)
            chunks_count = len(chunks)
            if chunks:
                create_vector_store(chunks)
                total_chunks += chunks_count

            global_doc = AgentGlobalDocument(
                id=doc_id,
                catalog_id=agent.id,
                agent_name=agent.name,
                filename=filename,
                mime_type="text/markdown",
                size_bytes=len(raw_bytes),
                chunks_count=chunks_count,
                uploaded_by=admin_user.email,
            )
            await global_doc.insert()
            created_docs.append(_to_global_rag_item(global_doc))

        if total_chunks > 0:
            invalidate_bm25_cache()

        await record_audit(
            actor=admin_user.email,
            action="CRAWL_GLOBAL_AGENT_RAG",
            target=f"{agent.name} :: {normalized_url} ({len(crawled_pages)} pages, {total_chunks} chunks)",
        )
        return AdminAgentCrawlResponse(
            status="success",
            catalog_id=str(agent.id),
            agent_name=agent.name,
            url=normalized_url,
            pages_crawled=len(crawled_pages),
            total_chunks=total_chunks,
            created_docs=created_docs,
            errors=errors,
        )

    @staticmethod
    async def delete_agent_rag_file(
        catalog_id: str,
        doc_id: str,
        admin_user: User,
    ) -> dict:
        cat_obj_id = parse_object_id(catalog_id, label="catalog_id")
        doc_obj_id = parse_object_id(doc_id, label="doc_id")

        doc = await AgentGlobalDocument.find_one(
            AgentGlobalDocument.id == doc_obj_id,
            AgentGlobalDocument.catalog_id == cat_obj_id,
        )
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Global RAG document not found for this agent.",
            )

        scope_id = f"global_agent_{cat_obj_id}"
        deleted_chunks = 0
        try:
            from app.rag.retrivar.retriver import invalidate_bm25_cache
            from app.rag.retrivar.vector_store import delete_document_chunks

            deleted_chunks = delete_document_chunks(document_id=str(doc.id), workspace_id=scope_id)
            invalidate_bm25_cache()
        except Exception as exc:
            logger.warning("Failed deleting global vector chunks cleanly: %s", exc)

        upload_dir = _global_agent_upload_dir(str(cat_obj_id))
        for stored_file in upload_dir.glob(f"{doc.id}_*"):
            stored_file.unlink(missing_ok=True)

        await doc.delete()
        await record_audit(
            actor=admin_user.email,
            action="DELETE_GLOBAL_AGENT_RAG",
            target=f"{doc.agent_name} :: {doc.filename}",
        )
        return {
            "message": "Global agent RAG document removed.",
            "deleted_chunks": deleted_chunks,
        }

    @staticmethod
    async def list_users() -> List[AdminUserItemResponse]:
        users = await User.find_all().sort("-created_at").to_list()
        workspaces = await Workspace.find_all().to_list()
        ws_counts: Dict[str, int] = {}
        for ws in workspaces:
            oid = str(ws.owner_id)
            ws_counts[oid] = ws_counts.get(oid, 0) + 1

        return [
            AdminUserItemResponse(
                id=str(u.id),
                email=u.email,
                full_name=u.full_name,
                role=u.role,
                is_active=u.is_active,
                is_superuser=u.is_superuser,
                sign_in_count=u.sign_in_count,
                last_seen_at=u.last_seen_at,
                created_at=u.created_at,
                workspaces_count=ws_counts.get(str(u.id), 0),
                current_active_workspace_id=(
                    str(u.current_active_workspace_id)
                    if u.current_active_workspace_id
                    else None
                ),
            )
            for u in users
        ]

    @staticmethod
    async def create_user(
        request: AdminCreateUserRequest,
        admin_user: User,
    ) -> AdminUserItemResponse:
        normalized_email = request.email.strip().lower()
        existing = await User.find_one(User.email == normalized_email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Account with this email/username already exists.",
            )

        new_user = User(
            email=normalized_email,
            hashed_password=hash_password(request.password),
            full_name=request.full_name.strip(),
            role=request.role,
            is_active=True,
            is_superuser=(request.role == "ADMIN"),
        )
        await new_user.insert()

        ws_count = 0
        if request.role == "USER":
            default_ws = Workspace(
                owner_id=new_user.id,
                name=f"{new_user.full_name.split()[0]}'s Workspace",
                brand_description=f"Workspace provisioned by Admin for {new_user.full_name}.",
            )
            await default_ws.insert()
            await WorkspaceSubscription(workspace_id=default_ws.id).insert()
            new_user.current_active_workspace_id = default_ws.id
            await new_user.save()
            ws_count = 1

        await record_audit(
            actor=admin_user.email,
            action="CREATE_USER",
            target=f"{new_user.email} (role={new_user.role})",
        )

        return AdminUserItemResponse(
            id=str(new_user.id),
            email=new_user.email,
            full_name=new_user.full_name,
            role=new_user.role,
            is_active=new_user.is_active,
            is_superuser=new_user.is_superuser,
            sign_in_count=new_user.sign_in_count,
            last_seen_at=new_user.last_seen_at,
            created_at=new_user.created_at,
            workspaces_count=ws_count,
            current_active_workspace_id=(
                str(new_user.current_active_workspace_id)
                if new_user.current_active_workspace_id
                else None
            ),
        )

    @staticmethod
    async def toggle_user_status(
        user_id: str,
        is_active: bool,
        admin_user: User,
    ) -> AdminUserItemResponse:
        obj_id = parse_object_id(user_id, label="user_id")
        target = await User.get(obj_id)
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if target.email == "admin" or str(target.id) == str(admin_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot suspend your own account or the root admin account.",
            )

        target.is_active = is_active
        target.updated_at = utc_now()
        await target.save()

        await record_audit(
            actor=admin_user.email,
            action="USER_STATUS_ACTIVATED" if is_active else "USER_STATUS_SUSPENDED",
            target=target.email,
        )

        ws_count = await Workspace.find(Workspace.owner_id == target.id).count()
        return AdminUserItemResponse(
            id=str(target.id),
            email=target.email,
            full_name=target.full_name,
            role=target.role,
            is_active=target.is_active,
            is_superuser=target.is_superuser,
            sign_in_count=target.sign_in_count,
            last_seen_at=target.last_seen_at,
            created_at=target.created_at,
            workspaces_count=ws_count,
            current_active_workspace_id=(
                str(target.current_active_workspace_id)
                if target.current_active_workspace_id
                else None
            ),
        )

    @staticmethod
    async def toggle_user_role(
        user_id: str,
        role: str,
        admin_user: User,
    ) -> AdminUserItemResponse:
        obj_id = parse_object_id(user_id, label="user_id")
        target = await User.get(obj_id)
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if target.email == "admin" or str(target.id) == str(admin_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change the role of your own account or the root admin account.",
            )

        target.role = role
        target.is_superuser = role == "ADMIN"
        target.updated_at = utc_now()
        await target.save()

        await record_audit(
            actor=admin_user.email,
            action=f"USER_ROLE_{role}",
            target=target.email,
        )

        ws_count = await Workspace.find(Workspace.owner_id == target.id).count()
        return AdminUserItemResponse(
            id=str(target.id),
            email=target.email,
            full_name=target.full_name,
            role=target.role,
            is_active=target.is_active,
            is_superuser=target.is_superuser,
            sign_in_count=target.sign_in_count,
            last_seen_at=target.last_seen_at,
            created_at=target.created_at,
            workspaces_count=ws_count,
            current_active_workspace_id=(
                str(target.current_active_workspace_id)
                if target.current_active_workspace_id
                else None
            ),
        )

    @staticmethod
    async def delete_user(user_id: str, admin_user: User) -> dict:
        obj_id = parse_object_id(user_id, label="user_id")
        target = await User.get(obj_id)
        if not target:
            raise HTTPException(status_code=404, detail="User not found.")
        if target.email == "admin" or str(target.id) == str(admin_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete your own account or the root admin account.",
            )

        deleted_email = target.email
        await target.delete()
        await record_audit(
            actor=admin_user.email,
            action="DELETE_USER",
            target=deleted_email,
        )
        return {"message": f"User {deleted_email} deleted cleanly."}

    @staticmethod
    async def list_all_workspaces() -> List[AdminWorkspaceItemResponse]:
        workspaces = await Workspace.find_all().sort("-created_at").to_list()
        users = await User.find_all().to_list()
        hires = await HiredAgent.find_all().to_list()
        docs = await DocumentMetadata.find(DocumentMetadata.is_deleted == False).to_list()

        email_by_id = {str(u.id): u.email for u in users}
        hire_counts: Dict[str, int] = {}
        for h in hires:
            wid = str(h.workspace_id)
            hire_counts[wid] = hire_counts.get(wid, 0) + 1

        doc_counts: Dict[str, int] = {}
        for d in docs:
            wid = str(d.workspace_id)
            doc_counts[wid] = doc_counts.get(wid, 0) + 1

        return [
            AdminWorkspaceItemResponse(
                id=str(ws.id),
                name=ws.name,
                industry=ws.industry,
                owner_id=str(ws.owner_id),
                owner_email=email_by_id.get(str(ws.owner_id)),
                hired_agents_count=hire_counts.get(str(ws.id), 0),
                documents_count=doc_counts.get(str(ws.id), 0),
                created_at=ws.created_at,
            )
            for ws in workspaces
        ]

    @staticmethod
    async def get_logs() -> AdminLogsResponse:
        auth_logs = await AuthActivityLog.find_all().sort("-created_at").limit(100).to_list()
        traffic_stats = await PageTrafficStat.find_all().sort("-views").to_list()
        audit_logs = await AdminAuditEntry.find_all().sort("-created_at").limit(100).to_list()

        return AdminLogsResponse(
            auth_logs=[_to_auth_log_item(l) for l in auth_logs],
            page_traffic=[_to_page_traffic_item(s) for s in traffic_stats],
            audit_logs=[_to_audit_entry_item(e) for e in audit_logs],
        )

    @staticmethod
    async def clear_auth_logs(admin_user: User) -> dict:
        deleted = await AuthActivityLog.find_all().delete()
        await record_audit(
            actor=admin_user.email,
            action="CLEAR_AUTH_LOGS",
            target="auth_activity_logs",
        )
        deleted_count = getattr(deleted, "deleted_count", 0)
        return {"message": "Authentication logs cleared.", "deleted_count": deleted_count}

    @staticmethod
    async def get_site_controls() -> PublicSiteControlsResponse:
        cfg = await get_or_create_platform_config()
        return _to_public_controls(cfg)

    @staticmethod
    async def update_site_controls(
        payload: SiteControlsPayload,
        admin_user: User,
    ) -> PublicSiteControlsResponse:
        cfg = await get_or_create_platform_config()
        cfg.maintenance_mode = payload.maintenance_mode
        cfg.allow_public_signup = payload.allow_public_signup
        cfg.allow_agent_hiring = payload.allow_agent_hiring
        cfg.strict_hitl_enforcement = payload.strict_hitl_enforcement
        cfg.default_seat_price_usd = payload.default_seat_price_usd
        cfg.max_vault_storage_mb = payload.max_vault_storage_mb
        cfg.announcement_enabled = payload.announcement_enabled
        cfg.announcement_message = payload.announcement_message
        cfg.updated_at = utc_now()
        await cfg.save()
        from app.rag.configuration.runtime_policy import update_runtime_rag_policy

        update_runtime_rag_policy(max_vault_storage_mb=cfg.max_vault_storage_mb)

        await record_audit(
            actor=admin_user.email,
            action="UPDATE_SITE_CONTROLS",
            target=(
                f"maintenance={cfg.maintenance_mode}, "
                f"signup={cfg.allow_public_signup}, "
                f"hiring={cfg.allow_agent_hiring}"
            ),
        )
        return _to_public_controls(cfg)

    @staticmethod
    async def get_system_settings() -> SystemSettingsResponse:
        cfg = await get_or_create_platform_config()
        return _to_system_settings_response(cfg)

    @staticmethod
    async def update_system_settings(
        payload: SystemSettingsUpdateRequest,
        admin_user: User,
    ) -> SystemSettingsResponse:
        cfg = await get_or_create_platform_config()
        updates = payload.model_dump(exclude_unset=True)
        for field_name, value in updates.items():
            setattr(cfg, field_name, value)
        cfg.updated_at = utc_now()
        await cfg.save()
        from app.rag.configuration.runtime_policy import update_runtime_rag_policy

        update_runtime_rag_policy(
            rag_top_k=cfg.rag_top_k,
            max_vault_storage_mb=cfg.max_vault_storage_mb,
        )

        await record_audit(
            actor=admin_user.email,
            action="UPDATE_SYSTEM_SETTINGS",
            target=", ".join(sorted(updates.keys())) or "no-op",
        )
        return _to_system_settings_response(cfg)

    @staticmethod
    async def rotate_master_key(admin_user: User) -> RotateMasterKeyResponse:
        cfg = await get_or_create_platform_config()
        new_key = f"mwz_admin_sys_{secrets.token_hex(16)}"
        cfg.master_api_key = new_key
        cfg.updated_at = utc_now()
        await cfg.save()

        await record_audit(
            actor=admin_user.email,
            action="ROTATE_MASTER_API_KEY",
            target=_mask_master_key(new_key),
        )
        return RotateMasterKeyResponse(
            master_api_key=new_key,
            master_api_key_masked=_mask_master_key(new_key),
            rotated_at=cfg.updated_at,
        )
