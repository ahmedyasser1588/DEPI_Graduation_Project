"""
Authentication & User Account Controller
----------------------------------------
Handles registration (with default workspace, subscription, and core Alex onboarding),
bcrypt credential verification, JWT token issuance, profile updates, and workspace switching.
"""

import re
import secrets
import uuid
import logging
from typing import Optional
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    verify_workspace_access,
)
from app.enums import AgentCategory, PlanType
from app.models.agent import AgentCatalog, HiredAgent
from app.models.subscription import WorkspaceSubscription
from app.models.user import User
from app.models.workspace import Workspace
from app.routes.schemas import (
    GoogleAuthRequest,
    GoogleAuthUrlResponse,
    UserRegisterRequest,
    UserLoginRequest,
    UserUpdateRequest,
    PasswordChangeRequest,
    UserResponse,
    TokenResponse,
)
from app.services.google_oauth import GoogleOAuthService, LOGIN_SCOPES

logger = logging.getLogger(__name__)


def _to_user_response(user: User) -> UserResponse:
    """Maps a User Beanie document to a safe public UserResponse DTO."""
    return UserResponse(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        is_active=user.is_active,
        current_active_workspace_id=(
            str(user.current_active_workspace_id)
            if user.current_active_workspace_id
            else None
        ),
    )


def _slugify(name: str) -> str:
    """Generates a URL-safe slug with a short random suffix to avoid collisions."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _issue_token_response(user: User) -> TokenResponse:
    access_token = create_access_token(
        subject=str(user.id),
        extra_claims={"email": user.email},
    )
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        user=_to_user_response(user),
    )


async def _provision_initial_workspace(
    user: User,
    workspace_name: Optional[str] = None,
    industry: Optional[str] = None,
    brand_description: Optional[str] = None,
) -> Workspace:
    """Creates a user's initial brand workspace, free plan, and core Alex orchestrator."""
    resolved_name = (
        workspace_name.strip()
        if workspace_name and workspace_name.strip()
        else f"{user.full_name}'s Workspace"
    )
    workspace = Workspace(
        owner_id=user.id,
        name=resolved_name,
        slug=_slugify(resolved_name),
        industry=industry,
        brand_description=brand_description,
    )
    await workspace.insert()

    subscription = WorkspaceSubscription(
        workspace_id=workspace.id,
        plan=PlanType.FREE,
        hired_agents_count=0,
        monthly_amount=0.0,
    )
    await subscription.insert()

    alex_template = await AgentCatalog.find_one(
        AgentCatalog.category == AgentCategory.COFOUNDER_ORCHESTRATOR
    )
    if alex_template:
        alex_hired = HiredAgent(
            workspace_id=workspace.id,
            catalog_id=alex_template.id,
            name=alex_template.name,
            title=alex_template.title,
            category=alex_template.category,
            avatar_url=alex_template.avatar_url,
            monthly_price=0.0,
        )
        await alex_hired.insert()
        subscription.calculate_bill(1)
        await subscription.save()

    user.current_active_workspace_id = workspace.id
    await user.save()
    return workspace


class AuthController:
    """Encapsulates user authentication, registration, Google OAuth, and account management."""

    @staticmethod
    async def register(request: UserRegisterRequest) -> TokenResponse:
        """
        Registers a new founder account, hashes password with bcrypt, creates an
        initial brand workspace + free subscription, provisions Alex (if seeded),
        and issues an active JWT access token.
        """
        normalized_email = request.email.strip().lower()
        existing_user = await User.find_one(User.email == normalized_email)
        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A user with this email address already exists.",
            )

        user = User(
            email=normalized_email,
            hashed_password=hash_password(request.password),
            full_name=request.full_name.strip(),
        )
        await user.insert()

        await _provision_initial_workspace(
            user=user,
            workspace_name=request.workspace_name,
            industry=request.industry,
            brand_description=request.brand_description,
        )
        return _issue_token_response(user)

    @staticmethod
    def get_google_login_url(redirect_uri: Optional[str] = None) -> GoogleAuthUrlResponse:
        target_redirect = (redirect_uri or settings.GOOGLE_AUTH_REDIRECT_URI).strip()
        state = GoogleOAuthService.create_state(purpose="google_login")
        auth_url = GoogleOAuthService.build_authorization_url(
            scopes=LOGIN_SCOPES,
            redirect_uri=target_redirect,
            state=state,
            offline=False,
        )
        return GoogleAuthUrlResponse(
            authorization_url=auth_url,
            state=state,
            redirect_uri=target_redirect,
        )

    @staticmethod
    async def authenticate_with_google(request: GoogleAuthRequest) -> TokenResponse:
        """
        Signs in or auto-registers a founder via Google OAuth (`code` or `id_token`),
        returning a standard Mowuzzuf.ai JWT TokenResponse.
        """
        if not request.code and not request.id_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either 'code' or 'id_token' must be provided.",
            )

        if request.state:
            GoogleOAuthService.verify_state(request.state, expected_purpose="google_login")

        if request.id_token:
            profile = await GoogleOAuthService.verify_id_token(request.id_token)
        else:
            redirect_uri = (request.redirect_uri or settings.GOOGLE_AUTH_REDIRECT_URI).strip()
            token_data = await GoogleOAuthService.exchange_code(
                code=request.code or "",
                redirect_uri=redirect_uri,
            )
            profile = await GoogleOAuthService.get_user_info(token_data["access_token"])

        normalized_email = str(profile["email"]).strip().lower()
        full_name = str(profile.get("name") or normalized_email.split("@")[0]).strip()
        avatar_url = profile.get("picture")

        user = await User.find_one(User.email == normalized_email)
        if user:
            if user.is_deleted or not user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This account is inactive or deleted.",
                )
            if avatar_url and not user.avatar_url:
                user.avatar_url = avatar_url
                await user.save()
            return _issue_token_response(user)

        # First-time Google user: auto-register & provision default workspace
        user = User(
            email=normalized_email,
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            full_name=full_name,
            avatar_url=avatar_url,
        )
        await user.insert()
        await _provision_initial_workspace(user=user)
        return _issue_token_response(user)

    @staticmethod
    async def login(request: UserLoginRequest) -> TokenResponse:
        """Authenticates email + bcrypt password and issues a signed JWT."""
        normalized_email = request.email.strip().lower()
        user = await User.find_one(User.email == normalized_email)

        if not user or user.is_deleted or not verify_password(request.password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account has been deactivated.",
            )

        access_token = create_access_token(
            subject=str(user.id),
            extra_claims={"email": user.email},
        )
        return TokenResponse(
            access_token=access_token,
            token_type="bearer",
            user=_to_user_response(user),
        )

    @staticmethod
    async def get_profile(current_user: User) -> UserResponse:
        return _to_user_response(current_user)

    @staticmethod
    async def update_profile(current_user: User, request: UserUpdateRequest) -> UserResponse:
        if request.full_name is not None:
            current_user.full_name = request.full_name.strip()
        if request.avatar_url is not None:
            current_user.avatar_url = request.avatar_url
        await current_user.save()
        return _to_user_response(current_user)

    @staticmethod
    async def change_password(current_user: User, request: PasswordChangeRequest) -> dict:
        if not verify_password(request.current_password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect.",
            )
        current_user.hashed_password = hash_password(request.new_password)
        await current_user.save()
        return {"message": "Password updated successfully."}

    @staticmethod
    async def switch_workspace(current_user: User, workspace_id: str) -> UserResponse:
        workspace = await verify_workspace_access(workspace_id, current_user)
        current_user.current_active_workspace_id = workspace.id
        await current_user.save()
        return _to_user_response(current_user)
