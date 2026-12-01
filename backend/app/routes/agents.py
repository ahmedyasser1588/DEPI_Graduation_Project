from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status

from app.controllers import AgentController
from app.core.security import get_current_user
from app.enums import AgentCategory, AgentSource
from app.models.user import User
from app.routes.schemas import (
    AgentCatalogResponse,
    AgentHireRequest,
    HiredAgentResponse,
    HiredAgentUpdateRequest,
)

agents_router = APIRouter(
    prefix="/api/v1/agents",
    tags=["Agents & Marketplace"],
)


@agents_router.get("/catalog", response_model=List[AgentCatalogResponse])
async def get_agent_catalog(
    category: Optional[AgentCategory] = Query(default=None),
    source: Optional[AgentSource] = Query(default=None),
    search: Optional[str] = Query(default=None),
):
    """Retrieve the Marketplace catalog of available AI employees."""
    return await AgentController.get_catalog(category=category, source=source, search=search)


@agents_router.post("/hire", response_model=HiredAgentResponse, status_code=status.HTTP_201_CREATED)
async def hire_agent(
    request: AgentHireRequest,
    workspace_id: str = Query(..., description="Target workspace ID"),
    current_user: User = Depends(get_current_user),
):
    """Hire an AI specialist from the Marketplace into your workspace."""
    return await AgentController.hire_agent(workspace_id, current_user, request)


@agents_router.get("/my-workforce/{workspace_id}", response_model=List[HiredAgentResponse])
async def get_my_workforce(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List all hired AI specialists active or paused in the workspace."""
    return await AgentController.get_workforce(workspace_id, current_user)


@agents_router.patch(
    "/my-workforce/{workspace_id}/{hired_agent_id}",
    response_model=HiredAgentResponse,
)
async def update_hired_agent(
    workspace_id: str,
    hired_agent_id: str,
    request: HiredAgentUpdateRequest,
    current_user: User = Depends(get_current_user),
):
    """Pause, reactivate, or customize instructions for a hired AI employee."""
    return await AgentController.update_hired_agent(
        workspace_id, hired_agent_id, current_user, request
    )


@agents_router.delete("/my-workforce/{workspace_id}/{hired_agent_id}")
async def fire_hired_agent(
    workspace_id: str,
    hired_agent_id: str,
    current_user: User = Depends(get_current_user),
):
    """Terminate a hired AI specialist and recalculate monthly billing."""
    return await AgentController.fire_agent(workspace_id, hired_agent_id, current_user)
