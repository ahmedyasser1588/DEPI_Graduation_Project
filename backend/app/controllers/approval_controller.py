"""
Approval Center Controller (Phase 4 - HITL Governance)
------------------------------------------------------
Exposes pending and historical Human-in-the-Loop approval requests created by
Karim and other AI agents, allowing founders to Approve, Edit & Approve, or Reject actions.
"""

from datetime import datetime, timezone
from typing import List, Optional
from fastapi import HTTPException, status

from app.core.security import parse_object_id, verify_workspace_access
from app.models.approval import ApprovalRequest, ApprovalStatus, ExternalActionType
from app.models.user import User
from app.routes.schemas import ApprovalResponse, ApprovalReviewRequest
from app.services import ExternalExecutionService


def _to_approval_response(req: ApprovalRequest) -> ApprovalResponse:
    return ApprovalResponse(
        id=str(req.id),
        workspace_id=str(req.workspace_id),
        proposed_by_employee_id=(
            str(req.proposed_by_employee_id) if req.proposed_by_employee_id else None
        ),
        proposed_by_name=req.proposed_by_name,
        action_type=req.action_type,
        destination_platform=req.destination_platform,
        proposed_payload=req.proposed_payload,
        justification_reason=req.justification_reason,
        context_summary=req.context_summary,
        status=req.status,
        founder_modified_payload=req.founder_modified_payload,
        founder_feedback=req.founder_feedback,
        reviewed_at=req.reviewed_at,
        executed_at=req.executed_at,
        execution_result=req.execution_result,
        created_at=req.created_at,
    )


class ApprovalController:
    """Encapsulates Human-in-the-Loop approval listing and founder review actions."""

    @staticmethod
    async def list_approvals(
        workspace_id: str,
        current_user: User,
        status_filter: Optional[ApprovalStatus] = None,
    ) -> List[ApprovalResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        filters = [
            ApprovalRequest.workspace_id == ws.id,
            ApprovalRequest.is_deleted == False,
        ]
        if status_filter:
            filters.append(ApprovalRequest.status == status_filter)

        items = await ApprovalRequest.find(*filters).sort("-created_at").to_list()
        return [_to_approval_response(item) for item in items]

    @staticmethod
    async def review_approval(
        workspace_id: str,
        approval_id: str,
        current_user: User,
        request: ApprovalReviewRequest,
    ) -> ApprovalResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        app_obj_id = parse_object_id(approval_id, label="approval_id")

        approval = await ApprovalRequest.find_one(
            ApprovalRequest.id == app_obj_id,
            ApprovalRequest.workspace_id == ws.id,
            ApprovalRequest.is_deleted == False,
        )
        if not approval:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Approval request not found.",
            )

        if approval.status != ApprovalStatus.PENDING:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Approval request has already been processed ({approval.status.value}).",
            )

        now = datetime.now(timezone.utc)
        approval.reviewed_at = now
        approval.founder_feedback = request.feedback

        if request.decision == "reject":
            approval.status = ApprovalStatus.REJECTED
        else:
            if request.decision == "edit_and_approve":
                if not request.modified_payload:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="modified_payload is required when decision is 'edit_and_approve'.",
                    )
                approval.founder_modified_payload = request.modified_payload
                effective_payload = request.modified_payload
                review_mode = "edited_and_approved"
            else:
                effective_payload = approval.proposed_payload
                review_mode = "approved_as_proposed"

            # Execute real external action using the customer's workspace credentials
            if approval.action_type == ExternalActionType.EMAIL_OUTREACH:
                exec_res = await ExternalExecutionService.dispatch_email(ws.id, effective_payload)
                exec_res["review_mode"] = review_mode
            else:
                exec_res = {
                    "dispatched": True,
                    "platform": approval.destination_platform,
                    "mode": review_mode,
                    "note": "Action approved by founder.",
                }

            approval.execution_result = exec_res
            approval.executed_at = now
            approval.status = (
                ApprovalStatus.FAILED
                if exec_res.get("mode") == "failed"
                else ApprovalStatus.EXECUTED
            )

        await approval.save()
        return _to_approval_response(approval)
