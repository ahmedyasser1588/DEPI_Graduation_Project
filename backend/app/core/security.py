"""
Core Security & Authentication Utilities
----------------------------------------
Provides:
- Password hashing and verification using bcrypt.
- RFC 7519 HS256 JWT token generation and validation.
- FastAPI dependencies (`get_current_user`, `verify_workspace_access`) for protected routes.
"""

import base64
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.models.user import User
from app.models.workspace import Workspace

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


# ==============================================================================
# 1. Password Hashing (bcrypt)
# ==============================================================================

def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a fresh salt."""
    password_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        password_bytes = plain_password.encode("utf-8")[:72]
        hashed_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(password_bytes, hashed_bytes)
    except (ValueError, TypeError):
        return False


# ==============================================================================
# 2. JWT Token Creation & Decoding (HS256)
# ==============================================================================

def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(
    subject: str,
    extra_claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed HS256 JWT token for an authenticated user ID."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))

    header = {"alg": "HS256", "typ": "JWT"}
    payload: Dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)

    encoded_header = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")

    signature = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    encoded_signature = _b64url_encode(signature)

    return f"{encoded_header}.{encoded_payload}.{encoded_signature}"


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify and decode an HS256 JWT token. Raises HTTP 401 on any failure."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise credentials_exception

        encoded_header, encoded_payload, encoded_signature = parts
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")

        expected_sig = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            signing_input,
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(encoded_signature)

        if not hmac.compare_digest(expected_sig, provided_sig):
            raise credentials_exception

        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
        exp = payload.get("exp")
        if exp is None or datetime.now(timezone.utc).timestamp() > float(exp):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication token has expired.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not payload.get("sub"):
            raise credentials_exception

        return payload
    except HTTPException:
        raise
    except Exception:
        raise credentials_exception


# ==============================================================================
# 3. FastAPI Dependencies (Current User & Tenant Isolation)
# ==============================================================================

async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> User:
    """FastAPI dependency returning the authenticated, active User document."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")

    try:
        obj_id = PydanticObjectId(user_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier in token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await User.get(obj_id)
    if not user or user.is_deleted or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


def parse_object_id(raw_id: str, label: str = "ID") -> PydanticObjectId:
    """Parse a string into a Beanie PydanticObjectId or raise HTTP 400."""
    try:
        return PydanticObjectId(raw_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label} format.",
        )


async def verify_workspace_access(workspace_id: str, current_user: User) -> Workspace:
    """
    Ensures the requested workspace exists, is not deleted, and belongs to `current_user`.
    Enforces strict multi-tenant authorization across all workspace endpoints.
    """
    ws_obj_id = parse_object_id(workspace_id, label="workspace_id")
    workspace = await Workspace.get(ws_obj_id)

    if not workspace or workspace.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        )

    if workspace.owner_id != current_user.id and not current_user.is_superuser and current_user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        )

    return workspace


async def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """FastAPI dependency enforcing strict Platform Administrator RBAC access."""
    if not current_user.is_superuser and current_user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges are required for this endpoint.",
        )
    return current_user
