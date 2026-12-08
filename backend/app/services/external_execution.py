"""
External Execution Service (Multi-Tenant Third-Party Dispatchers)
-----------------------------------------------------------------
Executes approved external actions (Gmail SMTP emails, Notion page exports)
using the *customer workspace's own* connected credentials stored in MongoDB
`user_integrations`. Falls back to `.env` development keys only if the workspace
has not connected its own integration and system fallback keys are configured.
"""

import asyncio
import base64
import logging
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Tuple

import httpx
from beanie import PydanticObjectId

from app.core.config import settings
from app.enums import IntegrationStatus, IntegrationType
from app.models.deliverable import Deliverable
from app.models.integration import UserIntegration
from app.services.google_oauth import GoogleOAuthService
from app.services.notion_oauth import NotionOAuthService

logger = logging.getLogger(__name__)


def _build_email_message(
    sender_email: str,
    recipient_email: str,
    subject: str,
    body: str,
    recipient_name: str = "",
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = f"{recipient_name} <{recipient_email}>" if recipient_name else recipient_email
    msg.set_content(body)
    return msg


def _send_smtp_ssl_blocking(
    sender_email: str,
    app_password: str,
    recipient_email: str,
    subject: str,
    body: str,
    recipient_name: str = "",
) -> None:
    """Sends a UTF-8 email through Gmail SMTP over SSL (port 465)."""
    msg = _build_email_message(sender_email, recipient_email, subject, body, recipient_name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as server:
        server.login(sender_email, app_password)
        server.send_message(msg)


async def _send_via_gmail_oauth_api(
    integration: UserIntegration,
    recipient_email: str,
    subject: str,
    body: str,
    recipient_name: str = "",
) -> Dict[str, Any]:
    """
    Sends email using Gmail REST API (`users/me/messages/send`) with the workspace's
    Google OAuth 2.0 access_token, refreshing it automatically if expired.
    """
    access_token = integration.access_token
    expires_raw = (integration.config or {}).get("token_expires_at")
    needs_refresh = False

    if expires_raw:
        try:
            exp_dt = datetime.fromisoformat(str(expires_raw))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= (exp_dt - timedelta(minutes=2)):
                needs_refresh = True
        except ValueError:
            pass

    if (not access_token or needs_refresh) and integration.refresh_token:
        refreshed = await GoogleOAuthService.refresh_access_token(integration.refresh_token)
        access_token = refreshed["access_token"]
        expires_in = int(refreshed.get("expires_in", 3600))
        integration.access_token = access_token
        integration.config = {
            **(integration.config or {}),
            "token_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat(),
        }
        await integration.save()

    msg = _build_email_message(
        integration.account_name or "me", recipient_email, subject, body, recipient_name
    )
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"raw": raw_b64},
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"Gmail API error {resp.status_code}: {resp.text}")

    data = resp.json()
    return {
        "dispatched": True,
        "mode": "live_gmail_oauth2",
        "platform": "Gmail",
        "credential_source": "workspace_integration",
        "sender_email": integration.account_name,
        "recipient_email": recipient_email,
        "subject": subject,
        "gmail_message_id": data.get("id"),
        "note": f"Real email sent via Google OAuth from {integration.account_name} to {recipient_email}.",
    }


# Inline Markdown -> Notion rich text: **bold**, *italic*, `code`, [text](https://link)
_INLINE_MD = re.compile(r"\*\*(.+?)\*\*|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|`([^`]+)`|\[([^\]]+)\]\((https?://[^)\s]+)\)")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
_NUMBERED_ITEM = re.compile(r"^\d+[.)]\s+")
_DIVIDER_LINE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")


def _rich_text(text: str, chunk_limit: int = 1800) -> List[Dict[str, Any]]:
    """Notion rich text for one line, keeping bold/italic/code/links instead of showing the Markdown symbols."""
    pieces: List[Tuple[str, Dict[str, bool], Optional[str]]] = []
    pos = 0
    for match in _INLINE_MD.finditer(text):
        if match.start() > pos:
            pieces.append((text[pos:match.start()], {}, None))
        bold, italic, code, link_text, url = match.groups()
        if bold is not None:
            pieces.append((bold, {"bold": True}, None))
        elif italic is not None:
            pieces.append((italic, {"italic": True}, None))
        elif code is not None:
            pieces.append((code, {"code": True}, None))
        else:
            pieces.append((link_text, {}, url))
        pos = match.end()
    if pos < len(text):
        pieces.append((text[pos:], {}, None))

    rich: List[Dict[str, Any]] = []
    for content, annotations, url in pieces:
        # Notion rejects rich text elements over 2000 characters, so long runs are split.
        for start in range(0, len(content), chunk_limit):
            element: Dict[str, Any] = {"type": "text", "text": {"content": content[start:start + chunk_limit]}}
            if url:
                element["text"]["link"] = {"url": url}
            if annotations:
                element["annotations"] = annotations
            rich.append(element)
    return rich or [{"type": "text", "text": {"content": ""}}]


def _table_block(lines: List[str], chunk_limit: int) -> Dict[str, Any]:
    """Markdown table (| a | b |) -> Notion table block with a header row."""
    rows: List[List[str]] = []
    for line in lines:
        if _TABLE_SEPARATOR.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    width = max(len(r) for r in rows)
    return {
        "object": "block",
        "type": "table",
        "table": {
            "table_width": width,
            "has_column_header": True,
            "has_row_header": False,
            # Every row needs exactly table_width cells; Notion caps children per request at 100.
            "children": [
                {
                    "object": "block",
                    "type": "table_row",
                    "table_row": {"cells": [_rich_text(c, chunk_limit) for c in row + [""] * (width - len(row))]},
                }
                for row in rows[:100]
            ],
        },
    }


def _markdown_to_notion_blocks(markdown_text: str, chunk_limit: int = 1800) -> List[Dict[str, Any]]:
    """Converts Markdown into Notion blocks: headings, dividers, quotes, code, bullets, numbered items, tables, and formatted paragraphs."""
    blocks: List[Dict[str, Any]] = []
    lines = markdown_text.splitlines()
    i = 0
    while i < len(lines):  # Pagination >100 blocks handled via PATCH /blocks/{page_id}/children
        line = lines[i].strip()
        i += 1
        if not line:
            continue
        if _DIVIDER_LINE.match(line):
            blocks.append({"object": "block", "type": "divider", "divider": {}})
            continue
        if line.startswith("```"):
            code_lines: List[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines) and lines[i].strip().startswith("```"):
                i += 1
            code_body = "\n".join(code_lines)[:chunk_limit]
            blocks.append(
                {
                    "object": "block",
                    "type": "code",
                    "code": {
                        "rich_text": [{"type": "text", "text": {"content": code_body}}],
                        "language": "plain text",
                    },
                }
            )
            continue
        if line == ">" or line.startswith(">"):
            quote_lines = [line[1:].lstrip()]
            while i < len(lines) and (lines[i].strip() == ">" or lines[i].strip().startswith(">")):
                quote_lines.append(lines[i].strip()[1:].lstrip())
                i += 1
            quote_text = "\n".join(quote_lines).strip()
            if quote_text:
                blocks.append(
                    {
                        "object": "block",
                        "type": "quote",
                        "quote": {"rich_text": _rich_text(quote_text, chunk_limit)},
                    }
                )
            continue
        if line.startswith("|"):
            table_lines = [line]
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            if len(table_lines) >= 2 and any(_TABLE_SEPARATOR.match(t) for t in table_lines):
                blocks.append(_table_block(table_lines, chunk_limit))
            else:
                for t in table_lines:
                    blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rich_text(t, chunk_limit)}})
            continue
        for prefix, block_type in (
            ("###### ", "heading_3"),
            ("##### ", "heading_3"),
            ("#### ", "heading_3"),
            ("### ", "heading_3"),
            ("## ", "heading_2"),
            ("# ", "heading_1"),
        ):
            if line.startswith(prefix):
                blocks.append({"object": "block", "type": block_type, block_type: {"rich_text": _rich_text(line[len(prefix):], chunk_limit)}})
                break
        else:
            if line.startswith("- ") or line.startswith("* "):
                blocks.append({"object": "block", "type": "bulleted_list_item",
                               "bulleted_list_item": {"rich_text": _rich_text(line[2:], chunk_limit)}})
            elif _NUMBERED_ITEM.match(line):
                blocks.append({"object": "block", "type": "numbered_list_item",
                               "numbered_list_item": {"rich_text": _rich_text(_NUMBERED_ITEM.sub("", line, count=1), chunk_limit)}})
            else:
                blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rich_text(line, chunk_limit)}})
    return blocks


class ExternalExecutionService:
    """Multi-tenant external integration executor prioritizing workspace credentials."""

    @staticmethod
    async def _resolve_gmail_credentials(
        workspace_id: PydanticObjectId,
    ) -> Tuple[Optional[str], Optional[str], str]:
        """
        Resolves (sender_email, app_password, source) for a specific workspace.
        Customer's own UserIntegration always takes top precedence.
        """
        integration = await UserIntegration.find_one(
            UserIntegration.workspace_id == workspace_id,
            UserIntegration.provider == IntegrationType.GMAIL,
            UserIntegration.status == IntegrationStatus.CONNECTED,
            UserIntegration.is_deleted == False,
        )
        if integration and integration.account_name and (
            integration.access_token or integration.config.get("app_password")
        ):
            secret = integration.access_token or integration.config.get("app_password")
            return integration.account_name.strip(), str(secret).strip(), "workspace_integration"

        if settings.GMAIL_SENDER_EMAIL and settings.GMAIL_APP_PASSWORD:
            return (
                settings.GMAIL_SENDER_EMAIL.strip(),
                settings.GMAIL_APP_PASSWORD.strip(),
                "env_fallback",
            )

        return None, None, "none"

    @staticmethod
    async def _resolve_notion_credentials(
        workspace_id: PydanticObjectId,
    ) -> Tuple[Optional[str], Optional[str], str, str]:
        """
        Resolves (api_token, target_id, parent_type, source) for a workspace.
        `parent_type` is 'database_id' or 'page_id'.
        """
        integration = await UserIntegration.find_one(
            UserIntegration.workspace_id == workspace_id,
            UserIntegration.provider == IntegrationType.NOTION,
            UserIntegration.status == IntegrationStatus.CONNECTED,
            UserIntegration.is_deleted == False,
        )
        if integration and integration.access_token:
            cfg = integration.config or {}
            if cfg.get("database_id"):
                return (
                    integration.access_token.strip(),
                    str(cfg["database_id"]).strip(),
                    "database_id",
                    "workspace_integration",
                )
            if cfg.get("parent_page_id"):
                return (
                    integration.access_token.strip(),
                    str(cfg["parent_page_id"]).strip(),
                    "page_id",
                    "workspace_integration",
                )

            # Auto-discover shared database or page granted during Notion OAuth popup
            target_id, ptype = await NotionOAuthService.discover_default_target(
                integration.access_token.strip()
            )
            if target_id and ptype:
                cfg_key = "database_id" if ptype == "database_id" else "parent_page_id"
                integration.config = {**cfg, cfg_key: target_id}
                await integration.save()
                return (
                    integration.access_token.strip(),
                    target_id,
                    ptype,
                    "workspace_integration",
                )

        if settings.NOTION_API_KEY and settings.NOTION_DATABASE_ID:
            return (
                settings.NOTION_API_KEY.strip(),
                settings.NOTION_DATABASE_ID.strip(),
                "database_id",
                "env_fallback",
            )

        return None, None, "database_id", "none"

    @staticmethod
    async def dispatch_email(
        workspace_id: PydanticObjectId,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Dispatches an approved email via:
        1. Customer workspace's Google OAuth 2.0 Gmail REST API (if connected via popup),
        2. Or workspace's Gmail SMTP App Password / `.env` fallback.
        """
        recipient_email = (
            payload.get("recipient_email")
            or payload.get("to")
            or payload.get("email")
            or ""
        ).strip()
        recipient_name = (payload.get("recipient_name") or payload.get("name") or "").strip()
        subject = (payload.get("subject") or "Follow-up from our team").strip()
        body = (payload.get("body") or payload.get("preview") or "").strip()

        if not recipient_email:
            return {
                "dispatched": False,
                "mode": "simulated",
                "platform": "Gmail",
                "credential_source": "none",
                "requires_integration_setup": False,
                "recipient_email": "",
                "note": "Approved and logged in database. Skipped send: no recipient_email in payload.",
            }

        # Check for Workspace OAuth2 Gmail connection first
        integration = await UserIntegration.find_one(
            UserIntegration.workspace_id == workspace_id,
            UserIntegration.provider == IntegrationType.GMAIL,
            UserIntegration.status == IntegrationStatus.CONNECTED,
            UserIntegration.is_deleted == False,
        )
        if integration and (integration.config or {}).get("auth_type") == "oauth2":
            try:
                return await _send_via_gmail_oauth_api(
                    integration=integration,
                    recipient_email=recipient_email,
                    subject=subject,
                    body=body,
                    recipient_name=recipient_name,
                )
            except Exception as exc:
                logger.error("Gmail OAuth REST API send failed: %s", exc, exc_info=True)
                return {
                    "dispatched": False,
                    "mode": "failed",
                    "platform": "Gmail",
                    "credential_source": "workspace_integration",
                    "sender_email": integration.account_name,
                    "recipient_email": recipient_email,
                    "error": str(exc),
                    "note": f"Gmail OAuth delivery error: {str(exc)}",
                }

        sender_email, app_password, cred_source = await ExternalExecutionService._resolve_gmail_credentials(
            workspace_id
        )

        if not sender_email or not app_password:
            return {
                "dispatched": False,
                "mode": "simulated",
                "platform": "Gmail",
                "credential_source": cred_source,
                "requires_integration_setup": True,
                "recipient_email": recipient_email,
                "note": "Approved and logged in database. Connect Gmail via Google OAuth in Integrations to send live emails.",
            }

        try:
            await asyncio.to_thread(
                _send_smtp_ssl_blocking,
                sender_email,
                app_password,
                recipient_email,
                subject,
                body,
                recipient_name,
            )
            return {
                "dispatched": True,
                "mode": "live_smtp",
                "platform": "Gmail",
                "credential_source": cred_source,
                "sender_email": sender_email,
                "recipient_email": recipient_email,
                "subject": subject,
                "note": f"Real email sent from {sender_email} to {recipient_email}.",
            }
        except Exception as exc:
            logger.error("Gmail SMTP dispatch failed: %s", exc, exc_info=True)
            return {
                "dispatched": False,
                "mode": "failed",
                "platform": "Gmail",
                "credential_source": cred_source,
                "sender_email": sender_email,
                "recipient_email": recipient_email,
                "error": str(exc),
                "note": f"SMTP delivery error: {str(exc)}",
            }

    @staticmethod
    async def _post_notion_page(
        client: httpx.AsyncClient,
        token: str,
        target_id: str,
        parent_type: str,
        safe_title: str,
        blocks: List[Dict[str, Any]],
    ) -> httpx.Response:
        parent_obj = {parent_type: target_id}
        title_key = "Name" if parent_type == "database_id" else "title"
        request_body = {
            "parent": parent_obj,
            "properties": {title_key: {"title": [{"type": "text", "text": {"content": safe_title}}]}},
            "children": blocks[:100],
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        }
        resp = await client.post("https://api.notion.com/v1/pages", json=request_body, headers=headers)
        if resp.status_code == 400 and parent_type == "database_id" and "property" in resp.text.lower():
            db_resp = await client.get(f"https://api.notion.com/v1/databases/{target_id}", headers=headers)
            if db_resp.status_code == 200:
                db_props = db_resp.json().get("properties", {})
                actual_title_prop = next(
                    (k for k, v in db_props.items() if isinstance(v, dict) and v.get("type") == "title"),
                    None,
                )
                if actual_title_prop and actual_title_prop != title_key:
                    request_body["properties"] = {
                        actual_title_prop: {"title": [{"type": "text", "text": {"content": safe_title}}]}
                    }
                    resp = await client.post("https://api.notion.com/v1/pages", json=request_body, headers=headers)
        return resp

    @staticmethod
    async def write_markdown_page_to_notion(
        workspace_id: PydanticObjectId,
        title: str,
        content_markdown: str,
    ) -> Dict[str, Any]:
        """Creates a formatted Notion page inside the workspace's connected Notion account."""
        token, target_id, parent_type, cred_source = await ExternalExecutionService._resolve_notion_credentials(
            workspace_id
        )

        if not token or not target_id:
            return {
                "synced": False,
                "mode": "not_configured",
                "credential_source": cred_source,
                "requires_integration_setup": True,
                "note": "Connect Notion (API integration token + database_id or parent_page_id) in Integrations to export.",
            }

        blocks = _markdown_to_notion_blocks(content_markdown or "")
        safe_title = (title or "Mowuzzuf AI Export")[:180]

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await ExternalExecutionService._post_notion_page(
                    client, token, target_id, parent_type, safe_title, blocks
                )

                # Self-heal if cached target_id is a non-writable People/system collection or missing parent
                if (
                    resp.status_code in {400, 404}
                    and cred_source == "workspace_integration"
                    and (
                        "cannot be parented" in resp.text.lower()
                        or "validation_error" in resp.text.lower()
                        or "object_not_found" in resp.text.lower()
                    )
                ):
                    candidates = await NotionOAuthService.discover_candidate_targets(
                        token, exclude_ids={target_id}
                    )
                    for cand_id, cand_type in candidates[:5]:
                        alt_resp = await ExternalExecutionService._post_notion_page(
                            client, token, cand_id, cand_type, safe_title, blocks
                        )
                        if alt_resp.status_code < 400:
                            resp = alt_resp
                            try:
                                integ = await UserIntegration.find_one(
                                    UserIntegration.workspace_id == workspace_id,
                                    UserIntegration.provider == IntegrationType.NOTION,
                                    UserIntegration.status == IntegrationStatus.CONNECTED,
                                    UserIntegration.is_deleted == False,
                                )
                                if integ:
                                    new_cfg = dict(integ.config or {})
                                    new_cfg.pop("database_id", None)
                                    new_cfg.pop("parent_page_id", None)
                                    cfg_key = "database_id" if cand_type == "database_id" else "parent_page_id"
                                    new_cfg[cfg_key] = cand_id
                                    integ.config = new_cfg
                                    await integ.save()
                            except Exception:
                                pass
                            break

            if resp.status_code >= 400:
                return {
                    "synced": False,
                    "mode": "failed",
                    "credential_source": cred_source,
                    "error": resp.text,
                    "note": (
                        f"Notion API returned {resp.status_code}. "
                        "Make sure you selected a regular Notion Page or Database (not the People directory) when connecting Notion."
                    ),
                }
            data = resp.json()
            page_id = data.get("id")
            if page_id and len(blocks) > 100:
                patch_headers = {
                    "Authorization": f"Bearer {token}",
                    "Notion-Version": "2022-06-28",
                    "Content-Type": "application/json",
                }
                async with httpx.AsyncClient(timeout=20.0) as patch_client:
                    for offset in range(100, len(blocks), 100):
                        await patch_client.patch(
                            f"https://api.notion.com/v1/blocks/{page_id}/children",
                            json={"children": blocks[offset : offset + 100]},
                            headers=patch_headers,
                        )
            return {
                "synced": True,
                "mode": "live_notion",
                "credential_source": cred_source,
                "page_id": page_id,
                "url": data.get("url"),
                "note": "Page created in connected Notion workspace.",
            }
        except Exception as exc:
            logger.error("Notion export failed: %s", exc, exc_info=True)
            return {
                "synced": False,
                "mode": "failed",
                "credential_source": cred_source,
                "error": str(exc),
                "note": f"Notion sync error: {str(exc)}",
            }

    @staticmethod
    async def sync_deliverable_to_notion(
        workspace_id: PydanticObjectId,
        deliverable: Deliverable,
    ) -> Dict[str, Any]:
        """Exports a Deliverable as a formatted page in the customer's Notion workspace."""
        return await ExternalExecutionService.write_markdown_page_to_notion(
            workspace_id=workspace_id,
            title=f"[{deliverable.tracking_code}] {deliverable.title}",
            content_markdown=deliverable.content_markdown,
        )
