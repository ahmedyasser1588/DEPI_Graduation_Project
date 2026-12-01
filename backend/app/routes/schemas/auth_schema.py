from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class UserRegisterRequest(BaseModel):
    email: EmailStr = Field(..., description="User email address")
    password: str = Field(..., min_length=8, description="Account password (min 8 chars)")
    full_name: str = Field(..., min_length=2, description="Founder's full name")
    workspace_name: Optional[str] = Field(default=None, description="Initial brand / company workspace name")
    industry: Optional[str] = Field(default=None, description="Optional company industry sector")
    brand_description: Optional[str] = Field(default=None, description="Optional company overview")


class UserLoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Login email")
    password: str = Field(..., description="Account password")


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2)
    avatar_url: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)


class SwitchWorkspaceRequest(BaseModel):
    workspace_id: str = Field(..., description="Target workspace ID owned by user")


class GoogleAuthRequest(BaseModel):
    code: Optional[str] = Field(default=None, description="Google OAuth authorization code")
    id_token: Optional[str] = Field(default=None, description="Google One-Tap / GSI ID token")
    redirect_uri: Optional[str] = Field(default=None, description="Redirect URI used during OAuth consent")
    state: Optional[str] = Field(default=None, description="Signed OAuth state parameter")


class GoogleAuthUrlResponse(BaseModel):
    authorization_url: str
    state: str
    redirect_uri: str


class UserResponse(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    avatar_url: Optional[str] = None
    is_active: bool
    current_active_workspace_id: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
