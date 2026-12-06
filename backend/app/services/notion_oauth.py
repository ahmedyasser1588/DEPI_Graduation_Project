"""
Notion OAuth 2.0 Service
------------------------
Handles multi-tenant Notion OAuth flows:
1. Building the Notion authorization popup URL (`api.notion.com/v1/oauth/authorize`).
2. Exchanging OAuth `code` for workspace `access_token` using HTTP Basic auth.
3. Automatically discovering the authorized target `database_id` or `parent_page_id`
   so users can sync Deliverables immediately after clicking "Allow access".
"""

import base64
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status

from app.core.config import settings
from app.services.google_oauth import GoogleOAuthService

_NOTION_AUTH_URL = "https://api.notion.com/v1/oauth/authorize"
_NOTION_TOKEN_URL = "https://api.notion.com/v1/oauth/token"
_NOTION_SEARCH_URL = "https://api.notion.com/v1/search"


def _ensure_notion_configured(require_secret: bool = True) -> None:
    if not settings.NOTION_CLIENT_ID or not settings.NOTION_CLIENT_ID.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion OAuth is not configured: missing NOTION_CLIENT_ID in environment.",
        )
    if require_secret and (
        not settings.NOTION_CLIENT_SECRET or not settings.NOTION_CLIENT_SECRET.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Notion OAuth is not configured: missing NOTION_CLIENT_SECRET in environment.",
        )


class NotionOAuthService:
    """Stateless Notion OAuth 2.0 client built on httpx."""

    @staticmethod
    def build_authorization_url(redirect_uri: str, state: str) -> str:
        """Builds Notion's public OAuth consent popup URL."""
        _ensure_notion_configured(require_secret=False)
        params = {
            "client_id": settings.NOTION_CLIENT_ID.strip(),
            "response_type": "code",
            "owner": "user",
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"{_NOTION_AUTH_URL}?{urlencode(params)}"

    @staticmethod
    async def exchange_code(code: str, redirect_uri: str) -> Dict[str, Any]:
        """Exchanges a Notion authorization `code` for workspace access token & metadata."""
        _ensure_notion_configured(require_secret=True)
        raw_pair = f"{settings.NOTION_CLIENT_ID.strip()}:{settings.NOTION_CLIENT_SECRET.strip()}"
        basic_token = base64.b64encode(raw_pair.encode("utf-8")).decode("ascii")

        headers = {
            "Authorization": f"Basic {basic_token}",
            "Content-Type": "application/json",
            "Notion-Version": "2022-06-28",
        }
        body = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_NOTION_TOKEN_URL, headers=headers, json=body)

        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Notion token exchange failed: {resp.text}",
            )
        return resp.json()

    @staticmethod
    def _extract_item_title(item: Dict[str, Any]) -> str:
        if item.get("object") == "database":
            parts = item.get("title") or []
            return "".join(t.get("plain_text", "") for t in parts if isinstance(t, dict)).strip()
        props = item.get("properties") or {}
        for prop in props.values():
            if isinstance(prop, dict) and prop.get("type") == "title":
                parts = prop.get("title") or []
                return "".join(t.get("plain_text", "") for t in parts if isinstance(t, dict)).strip()
        return ""

    @staticmethod
    async def discover_candidate_targets(
        access_token: str,
        exclude_ids: Optional[Set[str]] = None,
    ) -> List[Tuple[str, str]]:
        """
        Discovers writable shared Notion pages/databases ordered from safest
        (`page` under workspace/page_id) to general databases, skipping archived/People system records.
        """
        excluded = {str(x).strip() for x in (exclude_ids or set()) if x}
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    _NOTION_SEARCH_URL,
                    headers=headers,
                    json={"page_size": 25},
                )
            if resp.status_code >= 400:
                return []

            results = resp.json().get("results", [])
            top_pages: List[Tuple[str, str]] = []
            normal_dbs: List[Tuple[str, str]] = []
            other_pages: List[Tuple[str, str]] = []

            for item in results:
                item_id = item.get("id")
                if not item_id or str(item_id) in excluded:
                    continue
                if item.get("archived") or item.get("in_trash"):
                    continue

                title_lower = NotionOAuthService._extract_item_title(item).lower()
                if title_lower in {"people", "people directory"}:
                    continue

                obj_type = item.get("object")
                parent_type = (item.get("parent") or {}).get("type", "")
                if obj_type == "page":
                    if parent_type in {"workspace", "page_id"}:
                        top_pages.append((item_id, "page_id"))
                    else:
                        other_pages.append((item_id, "page_id"))
                elif obj_type == "database":
                    normal_dbs.append((item_id, "database_id"))

            return top_pages + normal_dbs + other_pages
        except Exception:
            return []

    @staticmethod
    async def discover_default_target(access_token: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Searches pages/databases shared during the Notion OAuth prompt and returns
        (target_id, parent_type) where parent_type is 'database_id' or 'page_id'.
        """
        candidates = await NotionOAuthService.discover_candidate_targets(access_token)
        if candidates:
            return candidates[0]
        return None, None

    @staticmethod
    def create_state(workspace_id: str, user_id: str) -> str:
        return GoogleOAuthService.create_state(
            purpose="notion_connect",
            extra={"workspace_id": workspace_id, "user_id": user_id},
        )

    @staticmethod
    def verify_state(state_token: str) -> Dict[str, Any]:
        return GoogleOAuthService.verify_state(state_token, expected_purpose="notion_connect")
