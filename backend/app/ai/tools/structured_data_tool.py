"""
Structured Data Query Tool
--------------------------
Exposes deterministic Pandas/Python queries over uploaded CSV, Excel (.xlsx/.xls),
and synced Google Sheets tables so agents NEVER guess or approximate table numbers
from fragmented RAG text chunks.
"""

from typing import Any, Dict, Optional
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.ai.tools.rag_tool import active_workspace_id_ctx
from app.services.structured_data import run_structured_query


class StructuredQueryInput(BaseModel):
    operation: str = Field(
        default="summary",
        description=(
            "Deterministic operation: 'list', 'summary', 'filter', 'count', "
            "'sum', 'avg', 'min', 'max', 'group_sum', or 'group_count'."
        ),
    )
    dataset_name: Optional[str] = Field(
        default=None,
        description="Partial filename/name of the CSV/Excel/Sheets dataset (defaults to latest dataset if omitted).",
    )
    dataset_id: Optional[str] = Field(
        default=None,
        description="Exact dataset ID if known.",
    )
    column: Optional[str] = Field(
        default=None,
        description="Target numeric column name for sum/avg/min/max/group_sum.",
    )
    filter_column: Optional[str] = Field(
        default=None,
        description="Optional column name to filter rows by.",
    )
    filter_value: Optional[str] = Field(
        default=None,
        description="Case-insensitive substring value to match in filter_column.",
    )
    group_by: Optional[str] = Field(
        default=None,
        description="Column name to group by when using 'group_sum' or 'group_count'.",
    )
    limit: int = Field(default=20, ge=1, le=100)


@tool("query_structured_workspace_data", args_schema=StructuredQueryInput)
def query_structured_workspace_data(
    operation: str = "summary",
    dataset_name: Optional[str] = None,
    dataset_id: Optional[str] = None,
    column: Optional[str] = None,
    filter_column: Optional[str] = None,
    filter_value: Optional[str] = None,
    group_by: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """
    Query exact pricing tables, sales sheets, KPI spreadsheets, and CSV/Excel datasets
    uploaded or synced to the workspace. Always prefer this over vector search when
    answering calculations, totals, minimums, maximums, or filtered table lookups.
    """
    workspace_id = active_workspace_id_ctx.get()
    if not workspace_id:
        return {
            "status": "error",
            "message": "No active workspace scope is available for structured table queries.",
        }
    return run_structured_query(
        workspace_id=workspace_id,
        dataset_name=dataset_name,
        dataset_id=dataset_id,
        operation=operation,
        column=column,
        filter_column=filter_column,
        filter_value=filter_value,
        group_by=group_by,
        limit=limit,
    )
