from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from app.enums import IntegrationType, IntegrationStatus, PlanType


class IntegrationConnectRequest(BaseModel):
    provider: IntegrationType = Field(..., description="Platform provider e.g. notion, google_drive, slack")
    account_name: Optional[str] = Field(default=None, description="Connected account or workspace label")
    access_token: Optional[str] = Field(default=None, description="OAuth or API integration token")
    config: Dict[str, Any] = Field(default_factory=dict)


class IntegrationResponse(BaseModel):
    id: str
    workspace_id: str
    provider: IntegrationType
    status: IntegrationStatus
    account_name: Optional[str] = None
    config: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime


class PlanUpdateRequest(BaseModel):
    plan: PlanType = Field(..., description="Subscription tier: free, pay_as_you_hire, or scale")


class GmailOAuthCallbackRequest(BaseModel):
    code: str = Field(..., description="Authorization code returned by Google OAuth")
    redirect_uri: Optional[str] = Field(default=None, description="Redirect URI used in auth dialog")
    state: Optional[str] = Field(default=None, description="Optional signed OAuth state token")


class GmailOAuthUrlResponse(BaseModel):
    authorization_url: str
    state: str
    redirect_uri: str


class BillingSummaryResponse(BaseModel):
    workspace_id: str
    plan: PlanType
    hired_agents_count: int
    monthly_amount: float
    is_active: bool
    next_billing_date: Optional[datetime] = None
    line_items: List[Dict[str, Any]] = Field(default_factory=list)
