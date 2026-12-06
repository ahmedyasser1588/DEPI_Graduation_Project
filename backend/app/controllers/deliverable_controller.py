"""
Deliverables Hub Controller (Phase 4)
-------------------------------------
Manages AI-generated artifacts (Sales Playbooks, Pitch Decks, Plans),
status reviews, Markdown export, and Notion/Drive sync metadata.
"""

import logging
from typing import List, Optional
from fastapi import HTTPException, status

from app.core.security import parse_object_id, verify_workspace_access
from app.enums import DeliverableStatus, DeliverableType
from app.models.deliverable import Deliverable
from app.models.user import User
from app.routes.schemas import DeliverableResponse, DeliverableUpdateRequest
from app.services import ExternalExecutionService

logger = logging.getLogger(__name__)


def _to_deliverable_response(deliv: Deliverable) -> DeliverableResponse:
    return DeliverableResponse(
        id=str(deliv.id),
        workspace_id=str(deliv.workspace_id),
        hired_agent_id=str(deliv.hired_agent_id),
        conversation_id=str(deliv.conversation_id),
        tracking_code=deliv.tracking_code,
        title=deliv.title,
        deliverable_type=deliv.deliverable_type,
        summary=deliv.summary,
        content_markdown=deliv.content_markdown,
        structured_data=deliv.structured_data,
        status=deliv.status,
        user_feedback=deliv.user_feedback,
        synced_integration=deliv.synced_integration,
        synced_external_url=deliv.synced_external_url,
        created_at=deliv.created_at,
        updated_at=deliv.updated_at,
    )


class DeliverableController:
    """Encapsulates Deliverables Hub listing, review, and export endpoints."""

    @staticmethod
    async def list_deliverables(
        workspace_id: str,
        current_user: User,
        deliverable_type: Optional[DeliverableType] = None,
        status_filter: Optional[DeliverableStatus] = None,
    ) -> List[DeliverableResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        filters = [
            Deliverable.workspace_id == ws.id,
            Deliverable.is_deleted == False,
        ]
        if deliverable_type:
            filters.append(Deliverable.deliverable_type == deliverable_type)
        if status_filter:
            filters.append(Deliverable.status == status_filter)

        items = await Deliverable.find(*filters).sort("-created_at").to_list()
        return [_to_deliverable_response(item) for item in items]

    @staticmethod
    async def get_deliverable(
        workspace_id: str, deliverable_id: str, current_user: User
    ) -> DeliverableResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        deliv_obj_id = parse_object_id(deliverable_id, label="deliverable_id")

        deliv = await Deliverable.find_one(
            Deliverable.id == deliv_obj_id,
            Deliverable.workspace_id == ws.id,
            Deliverable.is_deleted == False,
        )
        if not deliv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")
        return _to_deliverable_response(deliv)

    @staticmethod
    async def update_deliverable(
        workspace_id: str,
        deliverable_id: str,
        current_user: User,
        request: DeliverableUpdateRequest,
    ) -> DeliverableResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        deliv_obj_id = parse_object_id(deliverable_id, label="deliverable_id")

        deliv = await Deliverable.find_one(
            Deliverable.id == deliv_obj_id,
            Deliverable.workspace_id == ws.id,
            Deliverable.is_deleted == False,
        )
        if not deliv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")

        previous_status = deliv.status
        if request.status is not None:
            deliv.status = request.status
        if request.user_feedback is not None:
            deliv.user_feedback = request.user_feedback
        if request.title is not None:
            deliv.title = request.title.strip()
        if request.content_markdown is not None:
            deliv.content_markdown = request.content_markdown

        await deliv.save()
        try:
            from app.services.auto_indexer import (
                index_approved_deliverable,
                remove_indexed_deliverable,
            )

            if deliv.status == DeliverableStatus.APPROVED:
                await index_approved_deliverable(deliv)
            elif previous_status == DeliverableStatus.APPROVED:
                await remove_indexed_deliverable(deliv)
        except Exception as exc:
            logger.warning("Deliverable RAG auto-indexing skipped for %s: %s", deliv.id, exc)
        return _to_deliverable_response(deliv)

    @staticmethod
    async def delete_deliverable(
        workspace_id: str, deliverable_id: str, current_user: User
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        deliv_obj_id = parse_object_id(deliverable_id, label="deliverable_id")
        deliv = await Deliverable.find_one(
            Deliverable.id == deliv_obj_id,
            Deliverable.workspace_id == ws.id,
            Deliverable.is_deleted == False,
        )
        if not deliv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")
        deliv.is_deleted = True
        await deliv.save()
        try:
            from app.services.auto_indexer import remove_indexed_deliverable

            await remove_indexed_deliverable(deliv)
        except Exception as exc:
            logger.warning("Deliverable RAG vector purge skipped for %s: %s", deliv.id, exc)
        return {"message": "Deliverable deleted successfully."}

    @staticmethod
    async def sync_to_notion(
        workspace_id: str, deliverable_id: str, current_user: User
    ) -> dict:
        """Exports a deliverable into the customer workspace's connected Notion account."""
        ws = await verify_workspace_access(workspace_id, current_user)
        deliv_obj_id = parse_object_id(deliverable_id, label="deliverable_id")

        deliv = await Deliverable.find_one(
            Deliverable.id == deliv_obj_id,
            Deliverable.workspace_id == ws.id,
            Deliverable.is_deleted == False,
        )
        if not deliv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")

        sync_result = await ExternalExecutionService.sync_deliverable_to_notion(ws.id, deliv)
        if sync_result.get("synced"):
            deliv.synced_integration = "Notion"
            deliv.synced_external_url = sync_result.get("url")
            await deliv.save()

        return sync_result
