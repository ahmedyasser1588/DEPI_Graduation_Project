from typing import List
from fastapi import APIRouter, Depends, status

from app.controllers import WorkspaceController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import (
    BrandMemoryCreateRequest,
    BrandMemoryResponse,
    WorkspaceCreateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)

workspaces_router = APIRouter(
    prefix="/api/v1/workspaces",
    tags=["Workspaces & Brand Memory"],
)


@workspaces_router.get("/", response_model=List[WorkspaceResponse])
async def list_workspaces(current_user: User = Depends(get_current_user)):
    """Retrieve all brand workspaces owned by the authenticated founder."""
    return await WorkspaceController.list_workspaces(current_user)


@workspaces_router.post("/", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    request: WorkspaceCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """Create a new brand workspace and initialize billing."""
    return await WorkspaceController.create_workspace(current_user, request)


@workspaces_router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """Fetch details for a single brand workspace."""
    return await WorkspaceController.get_workspace(workspace_id, current_user)


@workspaces_router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: str,
    request: WorkspaceUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Update workspace onboarding details (industry, ICP, website, brand tone)."""
    return await WorkspaceController.update_workspace(workspace_id, current_user, request)


@workspaces_router.delete("/{workspace_id}")
async def delete_workspace(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """Soft-delete a brand workspace."""
    return await WorkspaceController.delete_workspace(workspace_id, current_user)


@workspaces_router.get("/{workspace_id}/memories", response_model=List[BrandMemoryResponse])
async def list_brand_memories(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List durable brand facts and guidelines stored for this workspace."""
    return await WorkspaceController.list_memories(workspace_id, current_user)


@workspaces_router.post(
    "/{workspace_id}/memories",
    response_model=BrandMemoryResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_brand_memory(
    workspace_id: str,
    request: BrandMemoryCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """Store a new durable brand fact or guideline for all AI employees."""
    return await WorkspaceController.add_memory(workspace_id, current_user, request)


@workspaces_router.delete("/{workspace_id}/memories/{memory_id}")
async def delete_brand_memory(
    workspace_id: str,
    memory_id: str,
    current_user: User = Depends(get_current_user),
):
    """Soft-delete a brand memory item."""
    return await WorkspaceController.delete_memory(workspace_id, memory_id, current_user)
