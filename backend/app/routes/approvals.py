from typing import List, Optional
from fastapi import APIRouter, Depends, Query

from app.controllers import ApprovalController
from app.core.security import get_current_user
from app.models.approval import ApprovalStatus
from app.models.user import User
from app.routes.schemas import ApprovalResponse, ApprovalReviewRequest

approvals_router = APIRouter(
    prefix="/api/v1/approvals",
    tags=["Approval Center (HITL)"],
)


@approvals_router.get("/{workspace_id}", response_model=List[ApprovalResponse])
async def list_approvals(
    workspace_id: str,
    status_filter: Optional[ApprovalStatus] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
):
    """List pending and reviewed Human-in-the-Loop approval requests for a workspace."""
    return await ApprovalController.list_approvals(
        workspace_id, current_user, status_filter=status_filter
    )


@approvals_router.post("/{workspace_id}/{approval_id}/review", response_model=ApprovalResponse)
async def review_approval(
    workspace_id: str,
    approval_id: str,
    request: ApprovalReviewRequest,
    current_user: User = Depends(get_current_user),
):
    """Approve, edit & approve, or reject a staged agent action."""
    return await ApprovalController.review_approval(
        workspace_id, approval_id, current_user, request
    )
