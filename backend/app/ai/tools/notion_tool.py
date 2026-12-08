"""
Notion Export Tool
------------------
Allows AI agents (Alex, Karim, Nora, Tarek) to directly write formatted Markdown
pages/notes into the customer's connected Notion workspace when asked in chat.
"""

from typing import Any, Dict
from beanie import PydanticObjectId
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.ai.tools.rag_tool import active_workspace_id_ctx
from app.services.external_execution import ExternalExecutionService


class WriteToNotionInput(BaseModel):
    title: str = Field(..., description="Clear title for the Notion page to create.")
    content_markdown: str = Field(
        ...,
        description=(
            "Comprehensive, detailed Markdown body (headings, tables, bullets, blockquotes, KPIs, "
            "actionable steps, and full scripts/templates) to write inside Notion. "
            "Do NOT pass a short 1-paragraph summary when the user asks for a full plan or report."
        ),
    )


@tool("write_to_notion", args_schema=WriteToNotionInput)
async def write_to_notion_tool(title: str, content_markdown: str) -> Dict[str, Any]:
    """
    Create a new page directly inside the user's connected Notion workspace.
    Use this whenever the founder explicitly asks to write, save, or export
    plans, scripts, notes, or reports to Notion.
    Always write a thorough, well-structured, comprehensive document (full sections,
    frameworks, concrete examples, scripts, metrics, and next steps) rather than a brief stub.
    """
    workspace_id = active_workspace_id_ctx.get()
    if not workspace_id:
        return {
            "synced": False,
            "mode": "no_workspace_scope",
            "note": "No active workspace scope is available for Notion export.",
        }
    return await ExternalExecutionService.write_markdown_page_to_notion(
        workspace_id=PydanticObjectId(str(workspace_id)),
        title=title,
        content_markdown=content_markdown,
    )
