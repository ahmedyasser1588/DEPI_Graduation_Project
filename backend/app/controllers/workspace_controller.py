"""
Workspace & Brand Memory Controller
-----------------------------------
Manages user-owned brand workspaces, onboarding profile fields, and durable BrandMemory entries.
"""

import re
import uuid
from typing import List
from fastapi import HTTPException, status

from app.core.security import parse_object_id, verify_workspace_access
from app.enums import PlanType
from app.models.memory import BrandMemory
from app.models.subscription import WorkspaceSubscription
from app.models.user import User
from app.models.workspace import Workspace
from app.routes.schemas import (
    WorkspaceCreateRequest,
    WorkspaceUpdateRequest,
    WorkspaceResponse,
    BrandMemoryCreateRequest,
    BrandMemoryResponse,
)


def _to_workspace_response(ws: Workspace) -> WorkspaceResponse:
    return WorkspaceResponse(
        id=str(ws.id),
        owner_id=str(ws.owner_id),
        name=ws.name,
        slug=ws.slug,
        brand_description=ws.brand_description,
        industry=ws.industry,
        target_audience=ws.target_audience,
        website_url=ws.website_url,
        brand_tone=ws.settings.brand_tone if ws.settings else None,
    )


def _to_memory_response(mem: BrandMemory) -> BrandMemoryResponse:
    return BrandMemoryResponse(
        id=str(mem.id),
        workspace_id=str(mem.workspace_id),
        title=mem.title,
        content=mem.content,
        category=mem.category,
        tags=mem.tags,
        created_at=mem.created_at,
    )


class WorkspaceController:
    """Encapsulates workspace CRUD, onboarding settings, and BrandMemory operations."""

    @staticmethod
    async def list_workspaces(current_user: User) -> List[WorkspaceResponse]:
        workspaces = await Workspace.find(
            Workspace.owner_id == current_user.id,
            Workspace.is_deleted == False,
        ).to_list()
        return [_to_workspace_response(w) for w in workspaces]

    @staticmethod
    async def create_workspace(
        current_user: User, request: WorkspaceCreateRequest
    ) -> WorkspaceResponse:
        base_slug = re.sub(r"[^a-z0-9]+", "-", request.name.lower()).strip("-") or "brand"
        workspace = Workspace(
            owner_id=current_user.id,
            name=request.name.strip(),
            slug=f"{base_slug}-{uuid.uuid4().hex[:6]}",
            brand_description=request.brand_description,
            industry=request.industry,
            target_audience=request.target_audience,
            website_url=request.website_url,
        )
        await workspace.insert()

        subscription = WorkspaceSubscription(
            workspace_id=workspace.id,
            plan=PlanType.FREE,
            hired_agents_count=0,
            monthly_amount=0.0,
        )
        await subscription.insert()

        current_user.current_active_workspace_id = workspace.id
        await current_user.save()

        return _to_workspace_response(workspace)

    @staticmethod
    async def get_workspace(workspace_id: str, current_user: User) -> WorkspaceResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        return _to_workspace_response(ws)

    @staticmethod
    async def update_workspace(
        workspace_id: str, current_user: User, request: WorkspaceUpdateRequest
    ) -> WorkspaceResponse:
        ws = await verify_workspace_access(workspace_id, current_user)

        if request.name is not None:
            ws.name = request.name.strip()
        if request.brand_description is not None:
            ws.brand_description = request.brand_description
        if request.industry is not None:
            ws.industry = request.industry
        if request.target_audience is not None:
            ws.target_audience = request.target_audience
        if request.website_url is not None:
            ws.website_url = request.website_url
        if request.brand_tone is not None:
            ws.settings.brand_tone = request.brand_tone

        await ws.save()
        return _to_workspace_response(ws)

    @staticmethod
    async def delete_workspace(workspace_id: str, current_user: User) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        ws.is_deleted = True
        await ws.save()
        return {"message": "Workspace deleted successfully."}

    @staticmethod
    async def list_memories(workspace_id: str, current_user: User) -> List[BrandMemoryResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        memories = await BrandMemory.find(
            BrandMemory.workspace_id == ws.id,
            BrandMemory.is_deleted == False,
        ).to_list()
        return [_to_memory_response(m) for m in memories]

    @staticmethod
    async def add_memory(
        workspace_id: str, current_user: User, request: BrandMemoryCreateRequest
    ) -> BrandMemoryResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        memory = BrandMemory(
            workspace_id=ws.id,
            title=request.title.strip(),
            content=request.content.strip(),
            category=request.category.strip(),
            tags=request.tags,
        )
        await memory.insert()
        return _to_memory_response(memory)

    @staticmethod
    async def delete_memory(workspace_id: str, memory_id: str, current_user: User) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        mem_obj_id = parse_object_id(memory_id, label="memory_id")
        memory = await BrandMemory.find_one(
            BrandMemory.id == mem_obj_id,
            BrandMemory.workspace_id == ws.id,
            BrandMemory.is_deleted == False,
        )
        if not memory:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand memory not found.")
        memory.is_deleted = True
        await memory.save()
        return {"message": "Brand memory deleted successfully."}
