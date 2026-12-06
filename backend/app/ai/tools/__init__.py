"""
AI Shared Tools Package
-----------------------
Central repository of shared LangChain tools and direct helper functions
available to all AI co-founders and specialized agents:

- rag_tool:
    Queries brand guidelines, customer personas, and indexed workspace documents in ChromaDB.
- web_search:
    External market intelligence, competitor research, and web verification.
- database:
    Direct MongoDB access to workspace settings, brand memory, and past deliverables.
- calculator:
    Deterministic mathematics, unit economics (CAC, LTV, Payback), and runway projections.
"""

# RAG Tools
from app.ai.tools.rag_tool import (
    rag_tool,
    query_workspace_knowledge,
    query_workspace_knowledge_tool,
)

# Web Search Tools
from app.ai.tools.web_search import (
    web_search_tool,
    web_search,
    search_web,
)

# Database & Brand Memory Tools
from app.ai.tools.database import (
    database_tool,
    query_workspace_database_tool,
    get_workspace_profile,
    query_brand_memories,
    query_past_deliverables,
)

# Calculator & Financial Modeling Tools
from app.ai.tools.calculator import (
    calculator_tool,
    calculator,
    safe_calculate,
    startup_financial_tool,
    calculate_startup_metrics,
)

# Structured Tabular Data Tool
from app.ai.tools.structured_data_tool import query_structured_workspace_data
# Notion Write Tool
from app.ai.tools.notion_tool import write_to_notion_tool

# Combined registry of all shared agent tools
ALL_SHARED_TOOLS = [
    rag_tool,
    query_structured_workspace_data,
    web_search_tool,
    database_tool,
    calculator_tool,
    startup_financial_tool,
    write_to_notion_tool,
]

__all__ = [
    # RAG
    "rag_tool",
    "query_workspace_knowledge",
    "query_workspace_knowledge_tool",
    # Web Search
    "web_search_tool",
    "web_search",
    "search_web",
    # Database
    "database_tool",
    "query_workspace_database_tool",
    "get_workspace_profile",
    "query_brand_memories",
    "query_past_deliverables",
    # Calculator
    "calculator_tool",
    "calculator",
    "safe_calculate",
    "startup_financial_tool",
    "calculate_startup_metrics",
    # Structured Tabular Data
    "query_structured_workspace_data",
    # Notion Export
    "write_to_notion_tool",
    # All
    "ALL_SHARED_TOOLS",
]
