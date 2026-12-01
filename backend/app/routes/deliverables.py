from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from app.controllers import DeliverableController
from app.core.security import get_current_user
from app.enums import DeliverableStatus, DeliverableType
from app.models.user import User
from app.routes.schemas import DeliverableResponse, DeliverableUpdateRequest

deliverables_router = APIRouter(
    prefix="/api/v1/deliverables",
    tags=["Deliverables Hub"],
)


@deliverables_router.get("/{workspace_id}", response_model=List[DeliverableResponse])
async def list_deliverables(
    workspace_id: str,
    deliverable_type: Optional[DeliverableType] = Query(default=None, alias="type"),
    status_filter: Optional[DeliverableStatus] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
):
    """List structured AI deliverables (Playbooks, Pitch Decks, Plans) for a workspace."""
    return await DeliverableController.list_deliverables(
        workspace_id,
        current_user,
        deliverable_type=deliverable_type,
        status_filter=status_filter,
    )


@deliverables_router.get("/{workspace_id}/{deliverable_id}", response_model=DeliverableResponse)
async def get_deliverable(
    workspace_id: str,
    deliverable_id: str,
    current_user: User = Depends(get_current_user),
):
    """Retrieve full content and metadata of a single deliverable."""
    return await DeliverableController.get_deliverable(workspace_id, deliverable_id, current_user)


@deliverables_router.patch("/{workspace_id}/{deliverable_id}", response_model=DeliverableResponse)
async def update_deliverable(
    workspace_id: str,
    deliverable_id: str,
    request: DeliverableUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Approve, request revisions, or edit deliverable content."""
    return await DeliverableController.update_deliverable(
        workspace_id, deliverable_id, current_user, request
    )


@deliverables_router.get(
    "/{workspace_id}/{deliverable_id}/export",
    response_class=PlainTextResponse,
)
async def export_deliverable_markdown(
    workspace_id: str,
    deliverable_id: str,
    current_user: User = Depends(get_current_user),
):
    """Export deliverable as downloadable Markdown text."""
    deliv = await DeliverableController.get_deliverable(workspace_id, deliverable_id, current_user)
    markdown_doc = f"# {deliv.title}\n\n> Code: {deliv.tracking_code} | Status: {deliv.status.value}\n\n{deliv.content_markdown}"
    return PlainTextResponse(
        content=markdown_doc,
        headers={
            "Content-Disposition": f'attachment; filename="{deliv.tracking_code}.md"'
        },
    )


@deliverables_router.post("/{workspace_id}/{deliverable_id}/sync-notion")
async def sync_deliverable_to_notion(
    workspace_id: str,
    deliverable_id: str,
    current_user: User = Depends(get_current_user),
):
    """Sync deliverable to the workspace's connected Notion account."""
    return await DeliverableController.sync_to_notion(workspace_id, deliverable_id, current_user)


@deliverables_router.delete("/{workspace_id}/{deliverable_id}")
async def delete_deliverable(
    workspace_id: str,
    deliverable_id: str,
    current_user: User = Depends(get_current_user),
):
    """Soft-delete a deliverable."""
    return await DeliverableController.delete_deliverable(workspace_id, deliverable_id, current_user)
