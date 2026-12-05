"""
Finance Agent (Salma) - Financial Analyst
-----------------------------------------
Runway and burn, unit economics (CAC, LTV, payback), break-even, monthly
cash-flow forecasts with optimistic / expected / pessimistic scenarios, and a
funding requirement. All numbers come from the deterministic engine; the LLM
only classifies, extracts stated inputs and explains results.
"""

from app.ai.agents.finance.agent import finance_node, run_finance_agent
from app.ai.agents.finance.config import FinanceAgentConfig, finance_config
from app.ai.agents.finance.engine import (
    EngineError,
    calc_break_even,
    calc_runway,
    calc_unit_economics,
    compute_analysis,
    missing_inputs,
    project_cash_flow,
)
from app.ai.agents.finance.prompts import SALMA_SYSTEM_PROMPT
from app.ai.agents.finance.schemas import (
    FinanceAgentResponse,
    FinancialAnalysis,
    FinancialInputs,
    FundingEvent,
    HireEvent,
)
from app.ai.agents.finance.tools import FINANCE_TOOLS

__all__ = [
    "run_finance_agent",
    "finance_node",
    "finance_config",
    "FinanceAgentConfig",
    "SALMA_SYSTEM_PROMPT",
    "FINANCE_TOOLS",
    "FinanceAgentResponse",
    "FinancialAnalysis",
    "FinancialInputs",
    "HireEvent",
    "FundingEvent",
    "EngineError",
    "calc_runway",
    "calc_unit_economics",
    "calc_break_even",
    "project_cash_flow",
    "compute_analysis",
    "missing_inputs",
]
