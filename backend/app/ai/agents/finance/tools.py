"""
Finance Tools
-------------
LangChain tools that expose Salma's deterministic engine to other agents and
to the orchestrator (e.g. Youssef can ask for runway instead of guessing it),
plus a lightweight search over Salma's finance knowledge base (kb/*.md).

Tools never call an LLM. They return plain dicts so callers can store or
cross-check the numbers.
"""

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.ai.agents.finance.config import finance_config
from app.ai.agents.finance.engine import (
    EngineError,
    calc_break_even,
    calc_runway,
    calc_unit_economics,
    compute_analysis,
)
from app.ai.agents.finance.schemas import FinancialInputs


KB_DIR = Path(__file__).parent / "kb"


# ==============================================================================
# 1. Calculator tools
# ==============================================================================

class RunwayInput(BaseModel):
    cash_balance: float = Field(..., description="Cash currently in the bank")
    monthly_expenses: float = Field(..., ge=0, description="Total monthly spend")
    monthly_revenue: float = Field(default=0.0, ge=0, description="Current monthly revenue")


@tool("finance_runway_calculator", args_schema=RunwayInput)
def finance_runway_tool(cash_balance: float, monthly_expenses: float, monthly_revenue: float = 0.0) -> Dict[str, Any]:
    """Compute monthly net burn and runway (months of cash left). Runway is null when the company is cash-flow positive."""
    try:
        return calc_runway(
            cash_balance,
            monthly_expenses,
            monthly_revenue,
            critical_months=finance_config.runway_critical_months,
            warning_months=finance_config.runway_warning_months,
        ).model_dump()
    except EngineError as exc:
        return {"error": str(exc)}


class UnitEconomicsInput(BaseModel):
    arpu: float = Field(..., ge=0, description="Average monthly revenue per customer")
    gross_margin_pct: float = Field(..., ge=-100, le=100, description="Gross margin in percent, e.g. 75")
    churn_rate_pct_monthly: float = Field(..., gt=0, le=100, description="Monthly churn in percent, e.g. 4")
    cac: Optional[float] = Field(default=None, ge=0, description="Known customer acquisition cost")
    sales_marketing_spend: Optional[float] = Field(default=None, ge=0, description="Sales + marketing spend for the period")
    new_customers: Optional[int] = Field(default=None, ge=0, description="New customers won in the same period")


@tool("finance_unit_economics_calculator", args_schema=UnitEconomicsInput)
def finance_unit_economics_tool(
    arpu: float,
    gross_margin_pct: float,
    churn_rate_pct_monthly: float,
    cac: Optional[float] = None,
    sales_marketing_spend: Optional[float] = None,
    new_customers: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute LTV, CAC, LTV:CAC ratio and CAC payback months. Percentages use a 0-100 scale."""
    try:
        return calc_unit_economics(
            arpu,
            gross_margin_pct,
            churn_rate_pct_monthly,
            cac=cac,
            sales_marketing_spend=sales_marketing_spend,
            new_customers=new_customers,
        ).model_dump()
    except EngineError as exc:
        return {"error": str(exc)}


class BreakEvenInput(BaseModel):
    fixed_costs_monthly: float = Field(..., ge=0, description="Fixed monthly costs")
    price_per_unit: float = Field(..., ge=0, description="Selling price per unit")
    variable_cost_per_unit: float = Field(..., ge=0, description="Variable cost per unit")


@tool("finance_break_even_calculator", args_schema=BreakEvenInput)
def finance_break_even_tool(fixed_costs_monthly: float, price_per_unit: float, variable_cost_per_unit: float) -> Dict[str, Any]:
    """Compute monthly break-even units and revenue. Fails if price does not exceed variable cost."""
    try:
        return calc_break_even(fixed_costs_monthly, price_per_unit, variable_cost_per_unit).model_dump()
    except EngineError as exc:
        return {"error": str(exc)}


class ForecastInput(BaseModel):
    inputs: Dict[str, Any] = Field(..., description="FinancialInputs fields, e.g. cash_balance, monthly_revenue, monthly_expenses, revenue_growth_pct_monthly, gross_margin_pct")


@tool("finance_forecast_calculator", args_schema=ForecastInput)
def finance_forecast_tool(inputs: Dict[str, Any]) -> Dict[str, Any]:
    """Run a monthly cash forecast with optimistic / expected / pessimistic scenarios and a funding need."""
    try:
        analysis = compute_analysis("forecast", FinancialInputs.model_validate(inputs))
    except (EngineError, ValueError) as exc:
        return {"error": str(exc)}
    summary = {
        "metrics": analysis.metrics,
        "scenarios": [
            {
                "name": s.name,
                "ending_cash": s.ending_cash,
                "min_cash": s.min_cash,
                "cash_out_month": s.cash_out_month,
                "break_even_month": s.break_even_month,
            }
            for s in analysis.scenarios
        ],
        "funding": analysis.funding.model_dump() if analysis.funding else None,
        "assumptions": analysis.assumptions,
        "warnings": analysis.warnings,
    }
    return summary


# ==============================================================================
# 2. Finance knowledge base search (local markdown, no vector DB needed)
# ==============================================================================

@lru_cache(maxsize=1)
def _load_kb_sections() -> List[Dict[str, str]]:
    """Splits every kb/*.md file into `## ` sections."""
    sections: List[Dict[str, str]] = []
    if not KB_DIR.exists():
        return sections
    for path in sorted(KB_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        parts = re.split(r"\n(?=## )", text)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            heading = part.splitlines()[0].lstrip("# ").strip()
            sections.append({"source": path.name, "heading": heading, "text": part})
    return sections


_WORD = re.compile(r"[a-z0-9؀-ۿ]+")


def search_finance_knowledge(query: str, limit: int = 3) -> List[Dict[str, str]]:
    """Keyword-overlap search over the finance KB. Returns the best matching sections."""
    query_terms = set(_WORD.findall(query.lower()))
    if not query_terms:
        return []
    scored = []
    for section in _load_kb_sections():
        terms = _WORD.findall(section["text"].lower())
        heading_terms = set(_WORD.findall(section["heading"].lower()))
        score = sum(1 for t in terms if t in query_terms) + 3 * len(query_terms & heading_terms)
        if score:
            scored.append((score, section))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [section for _, section in scored[:limit]]


class KnowledgeInput(BaseModel):
    query: str = Field(..., description="Finance concept question, e.g. 'difference between burn and runway'")


@tool("finance_knowledge_search", args_schema=KnowledgeInput)
def finance_knowledge_tool(query: str) -> str:
    """Look up Salma's finance knowledge base (definitions, formulas, data-quality and scope rules)."""
    hits = search_finance_knowledge(query)
    if not hits:
        return "No matching finance knowledge found."
    return "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)


FINANCE_TOOLS = [
    finance_runway_tool,
    finance_unit_economics_tool,
    finance_break_even_tool,
    finance_forecast_tool,
    finance_knowledge_tool,
]
