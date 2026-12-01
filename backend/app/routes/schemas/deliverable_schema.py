from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from app.enums import DeliverableStatus, DeliverableType


class DeliverableUpdateRequest(BaseModel):
    status: Optional[DeliverableStatus] = None
    user_feedback: Optional[str] = None
    title: Optional[str] = Field(default=None, min_length=2)
    content_markdown: Optional[str] = None


class DeliverableResponse(BaseModel):
    id: str
    workspace_id: str
    hired_agent_id: str
    conversation_id: str
    tracking_code: str
    title: str
    deliverable_type: DeliverableType
    summary: str
    content_markdown: str
    structured_data: Dict[str, Any] = Field(default_factory=dict)
    status: DeliverableStatus
    user_feedback: Optional[str] = None
    synced_integration: Optional[str] = None
    synced_external_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
