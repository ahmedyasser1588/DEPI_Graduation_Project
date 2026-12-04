from datetime import datetime
from typing import Literal, Optional
from beanie import PydanticObjectId
from pydantic import Field
from app.models.base import AppBaseDocument


class User(AppBaseDocument):
    """
    User / Founder / Platform Admin account.
    Supports standard email registration as well as dedicated root admin username ('admin').
    """
    email: str = Field(..., unique=True, description="Login email address or admin username")
    hashed_password: str = Field(..., description="Bcrypt-hashed password")
    full_name: str = Field(..., description="Full name of user")
    avatar_url: Optional[str] = Field(default=None, description="Profile picture URL")

    role: Literal["ADMIN", "USER"] = Field(default="USER", description="RBAC platform role")
    is_active: bool = Field(default=True, description="Account active status (false if suspended by Admin)")
    is_superuser: bool = Field(default=False, description="System administrator flag")

    sign_in_count: int = Field(default=0, description="Total successful logins")
    last_seen_at: Optional[datetime] = Field(default=None, description="Timestamp of last login")

    # Active workspace/brand pointer for UI convenience
    current_active_workspace_id: Optional[PydanticObjectId] = Field(
        default=None,
        description="Currently selected brand workspace"
    )

    class Settings:
        name = "users"
