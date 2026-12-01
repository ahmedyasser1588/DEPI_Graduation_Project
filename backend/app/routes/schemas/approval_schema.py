from datetime import datetime
from typing import Optional, Dict, Any, Literal
from pydantic import BaseModel, Field
from app.models.approval import ApprovalStatus, ExternalActionType


class ApprovalReviewRequest(BaseModel):
    decision: Literal["approve", "edit_and_approve", "reject"] = Field(
        ...,
        description="Founder review decision"
    )
    modified_payload: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Updated payload when decision is 'edit_and_approve'"
    )
    feedback: Optional[str] = Field(
        default=None,
        description="Optional founder note or rejection reason"
    )


class ApprovalResponse(BaseModel):
    id: str
    workspace_id: str
    proposed_by_employee_id: Optional[str] = None
    proposed_by_name: str
    action_type: ExternalActionType
    destination_platform: str
    proposed_payload: Dict[str, Any]
    justification_reason: str
    context_summary: str
    status: ApprovalStatus
    founder_modified_payload: Optional[Dict[str, Any]] = None
    founder_feedback: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    execution_result: Optional[Dict[str, Any]] = None
    created_at: datetime
