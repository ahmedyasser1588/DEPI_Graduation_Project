from typing import Optional
from fastapi import APIRouter, Depends, Query, status

from app.controllers import AuthController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import (
    GoogleAuthRequest,
    GoogleAuthUrlResponse,
    PasswordChangeRequest,
    SwitchWorkspaceRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
    UserUpdateRequest,
)

auth_router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Authentication"],
)


@auth_router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(request: UserRegisterRequest):
    """Register a new founder account, provision default workspace + Alex, and issue JWT."""
    return await AuthController.register(request)


@auth_router.post("/login", response_model=TokenResponse)
async def login(request: UserLoginRequest):
    """Authenticate email or admin username & password and issue a Bearer JWT token."""
    return await AuthController.login(request)


@auth_router.post("/logout")
async def logout(current_user: User = Depends(get_current_user)):
    """Record explicit sign-out event for security audit telemetry."""
    return await AuthController.logout(current_user)


@auth_router.get("/google/url", response_model=GoogleAuthUrlResponse)
async def get_google_login_url(
    redirect_uri: Optional[str] = Query(default=None, description="Frontend or API callback URL"),
):
    """Generate Google OAuth 2.0 Sign-In authorization URL."""
    return AuthController.get_google_login_url(redirect_uri=redirect_uri)


@auth_router.post("/google", response_model=TokenResponse)
async def google_sign_in(request: GoogleAuthRequest):
    """Sign in or register using a Google OAuth authorization code or ID token."""
    return await AuthController.authenticate_with_google(request)


@auth_router.get("/google/callback", response_model=TokenResponse)
async def google_login_callback(
    code: str = Query(...),
    state: Optional[str] = Query(default=None),
):
    """Browser redirect callback for testing Google Sign-In directly via API."""
    return await AuthController.authenticate_with_google(
        GoogleAuthRequest(code=code, state=state)
    )


@auth_router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """Retrieve currently authenticated user profile."""
    return await AuthController.get_profile(current_user)


@auth_router.patch("/me", response_model=UserResponse)
async def update_me(
    request: UserUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Update authenticated user's profile fields."""
    return await AuthController.update_profile(current_user, request)


@auth_router.post("/change-password")
async def change_password(
    request: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
):
    """Change authenticated user's password after verifying current password."""
    return await AuthController.change_password(current_user, request)


@auth_router.post("/switch-workspace", response_model=UserResponse)
async def switch_workspace(
    request: SwitchWorkspaceRequest,
    current_user: User = Depends(get_current_user),
):
    """Switch user's active brand workspace."""
    return await AuthController.switch_workspace(current_user, request.workspace_id)
