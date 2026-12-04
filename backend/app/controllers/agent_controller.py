"""
Agent Marketplace & Workforce Controller
----------------------------------------
Handles catalog browsing (auto-seeding the 6 official Mowuzzuf.ai agents if empty),
hiring agents into workspaces, pausing/updating instructions, terminating agents,
and keeping WorkspaceSubscription billing synchronized.
"""

from typing import List, Optional
from fastapi import HTTPException, status

from app.controllers.admin_controller import get_policy_config_safe
from app.core.security import parse_object_id, verify_workspace_access
from app.db.seed_catalog import seed_agent_catalog
from app.enums import AgentCategory, AgentSource, AgentStatus, PlanType
from app.models.agent import AgentCatalog, HiredAgent
from app.models.subscription import WorkspaceSubscription
from app.models.user import User
from app.routes.schemas import (
    AgentCatalogResponse,
    AgentHireRequest,
    HiredAgentResponse,
    HiredAgentUpdateRequest,
)


def _to_catalog_response(agent: AgentCatalog) -> AgentCatalogResponse:
    return AgentCatalogResponse(
        id=str(agent.id),
        name=agent.name,
        title=agent.title,
        category=agent.category,
        source=agent.source,
        avatar_url=agent.avatar_url,
        short_bio=agent.short_bio,
        rating=agent.rating,
        reviews_count=agent.reviews_count,
        is_star_agent=agent.is_star_agent,
        is_official=agent.is_official,
        built_by=agent.built_by,
        tags=agent.tags,
        monthly_price=agent.monthly_price,
        capabilities=agent.capabilities,
        is_enabled=getattr(agent, "is_enabled", True),
    )


def _to_hired_response(hired: HiredAgent) -> HiredAgentResponse:
    return HiredAgentResponse(
        id=str(hired.id),
        workspace_id=str(hired.workspace_id),
        catalog_id=str(hired.catalog_id),
        name=hired.name,
        title=hired.title,
        category=hired.category,
        avatar_url=hired.avatar_url,
        status=hired.status,
        monthly_price=hired.monthly_price,
        custom_instructions=hired.custom_instructions,
    )


async def _sync_workspace_subscription(workspace_id) -> None:
    """Recalculates hired agent count and monthly bill after hiring/termination."""
    active_count = await HiredAgent.find(
        HiredAgent.workspace_id == workspace_id,
        HiredAgent.status == AgentStatus.ACTIVE,
        HiredAgent.is_deleted == False,
    ).count()

    sub = await WorkspaceSubscription.find_one(
        WorkspaceSubscription.workspace_id == workspace_id,
        WorkspaceSubscription.is_deleted == False,
    )
    if not sub:
        sub = WorkspaceSubscription(
            workspace_id=workspace_id,
            plan=PlanType.FREE,
            hired_agents_count=active_count,
        )
        sub.calculate_bill(active_count)
        await sub.insert()
        return

    # Auto-upgrade from FREE to PAY_AS_YOU_HIRE if hiring beyond 2 free seats
    if sub.plan == PlanType.FREE and active_count > 2:
        sub.plan = PlanType.PAY_AS_YOU_HIRE

    sub.calculate_bill(active_count)
    await sub.save()


class AgentController:
    """Encapsulates Marketplace Catalog & Workspace Workforce operations."""

    @staticmethod
    async def get_catalog(
        category: Optional[AgentCategory] = None,
        source: Optional[AgentSource] = None,
        search: Optional[str] = None,
    ) -> List[AgentCatalogResponse]:
        total = await AgentCatalog.find_all().count()
        if total == 0:
            await seed_agent_catalog()

        agents = await AgentCatalog.find(AgentCatalog.is_deleted == False).to_list()
        if category:
            agents = [a for a in agents if a.category == category]
        if source:
            agents = [a for a in agents if a.source == source]
        if search and search.strip():
            term = search.strip().lower()
            agents = [
                a
                for a in agents
                if term in a.name.lower()
                or term in a.title.lower()
                or term in a.short_bio.lower()
                or any(term in tag.lower() for tag in a.tags)
            ]

        return [_to_catalog_response(a) for a in agents]

    @staticmethod
    async def hire_agent(
        workspace_id: str, current_user: User, request: AgentHireRequest
    ) -> HiredAgentResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        cfg = await get_policy_config_safe()
        if cfg and not cfg.allow_agent_hiring:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agent hiring is currently disabled by administrator.",
            )

        catalog_obj_id = parse_object_id(request.catalog_id, label="catalog_id")

        agent_template = await AgentCatalog.get(catalog_obj_id)
        if not agent_template or agent_template.is_deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent not found in catalog.",
            )
        if getattr(agent_template, "is_enabled", True) is False:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"{agent_template.name} is currently paused by platform administrator.",
            )

        # Prevent duplicate active hiring of the same specialist
        existing = await HiredAgent.find_one(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.catalog_id == agent_template.id,
            HiredAgent.status != AgentStatus.TERMINATED,
            HiredAgent.is_deleted == False,
        )
        if existing:
            if existing.status == AgentStatus.PAUSED:
                existing.status = AgentStatus.ACTIVE
                if request.custom_instructions is not None:
                    existing.custom_instructions = request.custom_instructions
                await existing.save()
                await _sync_workspace_subscription(ws.id)
                return _to_hired_response(existing)

            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{agent_template.name} is already active in your workspace.",
            )

        hired = HiredAgent(
            workspace_id=ws.id,
            catalog_id=agent_template.id,
            name=agent_template.name,
            title=agent_template.title,
            category=agent_template.category,
            avatar_url=agent_template.avatar_url,
            monthly_price=agent_template.monthly_price,
            custom_instructions=request.custom_instructions,
        )
        await hired.insert()
        await _sync_workspace_subscription(ws.id)

        return _to_hired_response(hired)

    @staticmethod
    async def get_workforce(
        workspace_id: str, current_user: User
    ) -> List[HiredAgentResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        hired_agents = await HiredAgent.find(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.status != AgentStatus.TERMINATED,
            HiredAgent.is_deleted == False,
        ).to_list()
        return [_to_hired_response(h) for h in hired_agents]

    @staticmethod
    async def update_hired_agent(
        workspace_id: str,
        hired_agent_id: str,
        current_user: User,
        request: HiredAgentUpdateRequest,
    ) -> HiredAgentResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        agent_obj_id = parse_object_id(hired_agent_id, label="hired_agent_id")

        hired = await HiredAgent.find_one(
            HiredAgent.id == agent_obj_id,
            HiredAgent.workspace_id == ws.id,
            HiredAgent.is_deleted == False,
        )
        if not hired:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Hired agent not found in this workspace.",
            )

        if request.status is not None:
            hired.status = request.status
        if request.custom_instructions is not None:
            hired.custom_instructions = request.custom_instructions
        await hired.save()
        await _sync_workspace_subscription(ws.id)

        return _to_hired_response(hired)

    @staticmethod
    async def fire_agent(
        workspace_id: str, hired_agent_id: str, current_user: User
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        agent_obj_id = parse_object_id(hired_agent_id, label="hired_agent_id")

        hired = await HiredAgent.find_one(
            HiredAgent.id == agent_obj_id,
            HiredAgent.workspace_id == ws.id,
            HiredAgent.is_deleted == False,
        )
        if not hired:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Hired agent not found in this workspace.",
            )

        if hired.category == AgentCategory.COFOUNDER_ORCHESTRATOR:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Alex (AI Cofounder) is a core platform agent and cannot be terminated.",
            )

        hired.status = AgentStatus.TERMINATED
        hired.is_deleted = True
        await hired.save()
        await _sync_workspace_subscription(ws.id)

        return {"message": f"{hired.name} has been removed from the workspace workforce."}
