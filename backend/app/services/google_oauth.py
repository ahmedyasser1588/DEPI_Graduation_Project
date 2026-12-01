"""
Google OAuth 2.0 Service
------------------------
Shared helper for:
1. Sign In with Google (OIDC: openid email profile)
2. Connect Workspace Gmail Account (https://www.googleapis.com/auth/gmail.send + offline refresh_token)
3. Automatic OAuth access_token refresh and HMAC-signed CSRF state validation.
"""

from datetime import timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token

_GOOGLE_AUTH_BASE = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
_GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"

LOGIN_SCOPES = ["openid", "email", "profile"]
GMAIL_CONNECT_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/gmail.send",
]


def _ensure_google_configured(require_secret: bool = True) -> None:
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_ID.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured: missing GOOGLE_CLIENT_ID in environment.",
        )
    if require_secret and (
        not settings.GOOGLE_CLIENT_SECRET or not settings.GOOGLE_CLIENT_SECRET.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured: missing GOOGLE_CLIENT_SECRET in environment.",
        )


class GoogleOAuthService:
    """Stateless Google OAuth 2.0 client built cleanly on httpx + signed JWT state."""

    @staticmethod
    def create_state(purpose: str, extra: Optional[Dict[str, Any]] = None) -> str:
        """Creates a short-lived (10 min) signed state token preventing OAuth CSRF."""
        claims: Dict[str, Any] = {"purpose": purpose}
        if extra:
            claims.update(extra)
        return create_access_token(
            subject=f"oauth:{purpose}",
            extra_claims=claims,
            expires_delta=timedelta(minutes=10),
        )

    @staticmethod
    def verify_state(state_token: str, expected_purpose: str) -> Dict[str, Any]:
        """Validates the signed OAuth state token and verifies its purpose."""
        payload = decode_access_token(state_token)
        if payload.get("purpose") != expected_purpose:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid OAuth state parameter.",
            )
        return payload

    @staticmethod
    def build_authorization_url(
        scopes: List[str],
        redirect_uri: str,
        state: str,
        offline: bool = False,
    ) -> str:
        """Constructs Google consent popup URL."""
        _ensure_google_configured(require_secret=False)
        params: Dict[str, str] = {
            "client_id": settings.GOOGLE_CLIENT_ID.strip(),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(scopes),
            "state": state,
            "include_granted_scopes": "true",
        }
        if offline:
            params["access_type"] = "offline"
            params["prompt"] = "consent"
        else:
            params["prompt"] = "select_account"

        return f"{_GOOGLE_AUTH_BASE}?{urlencode(params)}"

    @staticmethod
    async def exchange_code(code: str, redirect_uri: str) -> Dict[str, Any]:
        """Exchanges an authorization `code` for access/refresh tokens."""
        _ensure_google_configured(require_secret=True)
        payload = {
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID.strip(),
            "client_secret": settings.GOOGLE_CLIENT_SECRET.strip(),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_GOOGLE_TOKEN_URL, data=payload)

        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Google token exchange failed: {resp.text}",
            )
        return resp.json()

    @staticmethod
    async def refresh_access_token(refresh_token: str) -> Dict[str, Any]:
        """Refreshes an expired Gmail OAuth access token using the stored refresh_token."""
        _ensure_google_configured(require_secret=True)
        payload = {
            "client_id": settings.GOOGLE_CLIENT_ID.strip(),
            "client_secret": settings.GOOGLE_CLIENT_SECRET.strip(),
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_GOOGLE_TOKEN_URL, data=payload)

        if resp.status_code >= 400:
            raise RuntimeError(f"Failed to refresh Google OAuth token: {resp.text}")
        return resp.json()

    @staticmethod
    async def get_user_info(access_token: str) -> Dict[str, Any]:
        """Fetches verified profile details (email, name, picture) from Google UserInfo."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                _GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Failed to retrieve Google account profile.",
            )
        data = resp.json()
        if not data.get("email") or not data.get("email_verified", True):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Google account email is missing or unverified.",
            )
        return data

    @staticmethod
    async def verify_id_token(id_token: str) -> Dict[str, Any]:
        """Verifies a Google Sign-In ID token directly when frontend uses One-Tap / GSI."""
        _ensure_google_configured(require_secret=False)
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(_GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Google ID token.",
            )
        data = resp.json()
        if data.get("aud") != settings.GOOGLE_CLIENT_ID.strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google ID token audience mismatch.",
            )
        if str(data.get("email_verified", "")).lower() != "true":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Google email address is not verified.",
            )
        return data
