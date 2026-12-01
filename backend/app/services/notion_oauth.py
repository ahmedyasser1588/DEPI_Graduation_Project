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
from typing import Any, Dict, Optional, Tuple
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
    async def discover_default_target(access_token: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Searches pages/databases shared during the Notion OAuth prompt and returns
        (target_id, parent_type) where parent_type is 'database_id' or 'page_id'.
        """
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
                    json={"page_size": 10},
                )
            if resp.status_code >= 400:
                return None, None

            results = resp.json().get("results", [])
            # Prefer a shared database first, otherwise fallback to the first shared page
            for item in results:
                if item.get("object") == "database" and item.get("id"):
                    return item["id"], "database_id"
            for item in results:
                if item.get("object") == "page" and item.get("id"):
                    return item["id"], "page_id"
            return None, None
        except Exception:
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
