"""
Database / Brand Memory Tool
-----------------------------
Allows agents to look up previous deliverables, active brand memory,
and workspace settings directly from MongoDB using Beanie ODM.
"""

import asyncio
import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from beanie import PydanticObjectId
from langchain_core.tools import tool

from app.models.memory import BrandMemory
from app.models.deliverable import Deliverable
from app.models.workspace import Workspace

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Safely runs an async coroutine in both sync and async environments."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    if loop.is_running():
        try:
            import nest_asyncio
            nest_asyncio.apply()
            return loop.run_until_complete(coro)
        except Exception:
            # Fallback to worker thread if loop cannot be patched
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, coro).result()
    else:
        return loop.run_until_complete(coro)


async def get_workspace_profile_async(workspace_id: str) -> str:
    """Fetches high-level brand identity and configuration for a workspace."""
    try:
        oid = PydanticObjectId(workspace_id)
        ws = await Workspace.get(oid)
        if not ws:
            return f"No workspace found with ID: {workspace_id}"

        profile_lines = [
            f"### Brand Profile Overview: {ws.name}",
            f"- **Industry:** {ws.industry or 'Not specified'}",
            f"- **Target Audience:** {ws.target_audience or 'Not specified'}",
            f"- **Brand Tone:** {ws.settings.brand_tone}",
            f"- **Website URL:** {ws.website_url or 'None'}",
            f"- **Description:** {ws.brand_description or 'No registered description'}",
        ]
        return "\n".join(profile_lines)
    except Exception as e:
        logger.error(f"Error fetching workspace profile: {e}", exc_info=True)
        return f"Error fetching workspace profile: {str(e)}"


async def query_brand_memories_async(
    workspace_id: str,
    category: Optional[str] = None,
    limit: int = 5,
) -> str:
    """Retrieves durable brand guidelines, tone of voice, policies, and recorded facts."""
    try:
        oid = PydanticObjectId(workspace_id)
        query: Dict[str, Any] = {"workspace_id": oid}
        if category:
            query["category"] = category

        memories = await BrandMemory.find(query).limit(limit).to_list()
        if not memories:
            return f"No brand guidelines or memories found for this workspace (category: {category or 'all'})."

        output = ["### Brand Memories & Durable Context:\n"]
        for i, mem in enumerate(memories, start=1):
            tags_str = f" [Tags: {', '.join(mem.tags)}]" if mem.tags else ""
            output.append(
                f"{i}. **{mem.title}** ({mem.category}){tags_str}\n   {mem.content.strip()}"
            )
        return "\n\n".join(output)
    except Exception as e:
        logger.error(f"Error querying brand memory: {e}", exc_info=True)
        return f"Error querying brand memory: {str(e)}"


async def query_past_deliverables_async(
    workspace_id: str,
    deliverable_type: Optional[str] = None,
    limit: int = 5,
) -> str:
    """Queries previous plans, pitch decks, copy, and reports created by hired agents."""
    try:
        oid = PydanticObjectId(workspace_id)
        query: Dict[str, Any] = {"workspace_id": oid}
        if deliverable_type:
            query["deliverable_type"] = deliverable_type

        deliverables = await Deliverable.find(query).sort("-created_at").limit(limit).to_list()
        if not deliverables:
            return f"No previous deliverables found for this workspace (type: {deliverable_type or 'all'})."

        output = ["### Previous Deliverables & Plans:\n"]
        for i, deliv in enumerate(deliverables, start=1):
            code = deliv.tracking_code or f"DELIV-{i}"
            output.append(
                f"{i}. **[{code}] {deliv.title}** ({deliv.deliverable_type})\n"
                f"   - **Status:** {deliv.status}\n"
                f"   - **Summary:** {deliv.summary}\n"
                f"   - **Content Preview:** {deliv.content_markdown[:200]}..."
            )
        return "\n\n".join(output)
    except Exception as e:
        logger.error(f"Error querying past deliverables: {e}", exc_info=True)
        return f"Error querying past deliverables: {str(e)}"


# Sync wrappers for direct programmatic usage
def get_workspace_profile(workspace_id: str) -> str:
    return _run_async(get_workspace_profile_async(workspace_id))


def query_brand_memories(
    workspace_id: str, category: Optional[str] = None, limit: int = 5
) -> str:
    return _run_async(query_brand_memories_async(workspace_id, category, limit))


def query_past_deliverables(
    workspace_id: str, deliverable_type: Optional[str] = None, limit: int = 5
) -> str:
    return _run_async(query_past_deliverables_async(workspace_id, deliverable_type, limit))


# ---------------------------------------------------------------------------
# LangChain Tools
# ---------------------------------------------------------------------------
class DatabaseQueryInput(BaseModel):
    workspace_id: str = Field(
        ...,
        description="The ID of the brand/workspace to query from MongoDB.",
    )
    query_type: str = Field(
        default="profile",
        description="The type of information to retrieve: 'profile' (brand identity), 'memory' (guidelines & tone), or 'deliverables' (past plans and outputs).",
    )
    filter_value: Optional[str] = Field(
        default=None,
        description="Optional category or deliverable type filter (e.g. 'marketing_plan', 'guidelines').",
    )
    limit: int = Field(
        default=5,
        description="Maximum number of records to return.",
    )


@tool("query_workspace_database", args_schema=DatabaseQueryInput)
def database_tool(
    workspace_id: str,
    query_type: str = "profile",
    filter_value: Optional[str] = None,
    limit: int = 5,
) -> str:
    """
    Query the brand's database records in MongoDB:
    - 'profile': Fetch brand overview, industry, audience, and tone.
    - 'memory': Retrieve recorded brand rules, policies, and durable context.
    - 'deliverables': Check past strategy documents, pitch decks, and roadmaps already generated.
    """
    clean_type = query_type.strip().lower()
    if clean_type in ("profile", "workspace", "brand_profile"):
        return get_workspace_profile(workspace_id)
    elif clean_type in ("memory", "memories", "brand_memory", "guidelines"):
        return query_brand_memories(workspace_id, category=filter_value, limit=limit)
    elif clean_type in ("deliverables", "deliverable", "plans", "artifacts"):
        return query_past_deliverables(workspace_id, deliverable_type=filter_value, limit=limit)
    else:
        return (
            f"Unknown query_type '{query_type}'. "
            "Available types: 'profile' (brand details), 'memory' (rules & guidelines), 'deliverables' (previous plans)."
        )


# Aliases
database = database_tool
query_workspace_database_tool = database_tool
