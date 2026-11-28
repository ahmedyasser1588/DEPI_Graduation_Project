"""
Tests for AI Shared Tools
--------------------------
Tests calculator, database, rag_tool, and web_search tools.
"""

import sys
from unittest.mock import MagicMock, patch
from langchain_core.documents import Document

from app.ai.tools.calculator import (
    safe_calculate,
    calculate_cac,
    calculate_ltv,
    calculate_runway,
    calculate_startup_metrics,
    calculator_tool,
    startup_financial_tool,
)
from app.ai.tools.rag_tool import (
    query_workspace_knowledge,
    rag_tool,
)
from app.ai.tools.web_search import (
    search_web,
    web_search_tool,
)
from app.ai.tools.database import (
    database_tool,
)
from app.ai.tools import ALL_SHARED_TOOLS


# ---------------------------------------------------------------------------
# Calculator Tests
# ---------------------------------------------------------------------------
def test_calculator_arithmetic():
    assert "6,875" in safe_calculate("(100000 - 45000) / 8")
    assert "100" in safe_calculate("10 ** 2")
    assert "4" in safe_calculate("sqrt(16)")
    assert "15" in safe_calculate("round(14.8)")


def test_calculator_zero_division():
    res = safe_calculate("100 / 0")
    assert "Division by zero" in res


def test_calculator_disallows_unsafe_syntax():
    res = safe_calculate("__import__('os').system('dir')")
    assert "Error" in res


def test_unit_economics_cac_and_ltv():
    cac_res = calculate_cac(marketing_sales_costs=10000, new_customers=50)
    assert cac_res["cac"] == 200.0

    ltv_res = calculate_ltv(arpu=100, gross_margin_pct=80, churn_rate_pct=5)
    assert ltv_res["ltv"] == 1600.0
    assert ltv_res["avg_customer_lifespan_months"] == 20.0


def test_calculate_runway():
    runway = calculate_runway(cash_balance=100000, monthly_gross_burn=25000, monthly_revenue=5000)
    assert runway["net_burn_monthly"] == 20000.0
    assert runway["runway_months"] == 5.0
    assert "Warning" in runway["status"]


def test_startup_metrics_report():
    report = calculate_startup_metrics(
        cac=200,
        ltv=800,
        cash_balance=120000,
        monthly_burn=20000,
        monthly_revenue=5000,
        arpu=50,
    )
    assert "4.00:1" in report
    assert "Healthy & Optimal" in report
    assert "Runway Remaining" in report


# ---------------------------------------------------------------------------
# RAG Tool Tests
# ---------------------------------------------------------------------------
def test_rag_tool_returns_formatted_citations():
    mock_service = MagicMock()
    mock_service.retrieve.return_value = [
        Document(
            page_content="Brand color is #FF5722.",
            metadata={"title": "Brand Guidelines", "section": "Visuals"},
        ),
        Document(
            page_content="Target persona is tech founders.",
            metadata={"title": "ICP Deck", "section": "Audience"},
        ),
    ]

    mock_rag_module = MagicMock()
    mock_rag_module.RAGService.return_value = mock_service

    with patch.dict(sys.modules, {"app.rag": mock_rag_module}):
        result = query_workspace_knowledge("What is our brand color?", workspace_id="ws_123")
        assert "[Source 1: Brand Guidelines | Section: Visuals]" in result
        assert "Brand color is #FF5722." in result
        assert "[Source 2: ICP Deck | Section: Audience]" in result


def test_rag_tool_empty_fallback():
    mock_service = MagicMock()
    mock_service.retrieve.return_value = []

    mock_rag_module = MagicMock()
    mock_rag_module.RAGService.return_value = mock_service

    with patch.dict(sys.modules, {"app.rag": mock_rag_module}):
        result = query_workspace_knowledge("Unknown topic", workspace_id="ws_123")
        assert "No documents have been uploaded" in result


# ---------------------------------------------------------------------------
# Web Search Tool Tests
# ---------------------------------------------------------------------------
def test_web_search_empty_query():
    assert "Please provide a valid" in search_web("")
    assert "Please provide a valid" in search_web("   ")


@patch("app.ai.tools.web_search._search_tavily")
def test_web_search_formatted_output(mock_tavily):
    mock_tavily.return_value = [
        {
            "title": "Shopify Competitor Analysis",
            "url": "https://example.com/shopify",
            "snippet": "Analysis of top competitors in e-commerce.",
        }
    ]
    result = search_web("Shopify competitors")
    assert "Shopify Competitor Analysis" in result
    assert "https://example.com/shopify" in result


# ---------------------------------------------------------------------------
# Database Tool Tests
# ---------------------------------------------------------------------------
def test_database_tool_invalid_type():
    result = database_tool.invoke({
        "workspace_id": "507f1f77bcf86cd799439011",
        "query_type": "unknown_type",
    })
    assert "Unknown query_type" in result


# ---------------------------------------------------------------------------
# Shared Tool Registry Tests
# ---------------------------------------------------------------------------
def test_all_tools_exported():
    assert len(ALL_SHARED_TOOLS) >= 5
    tool_names = [t.name for t in ALL_SHARED_TOOLS]
    assert "query_workspace_knowledge" in tool_names
    assert "web_search" in tool_names
    assert "query_workspace_database" in tool_names
    assert "calculator" in tool_names
    assert "startup_financial_calculator" in tool_names
