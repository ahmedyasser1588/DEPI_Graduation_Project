"""
Finance Schemas
---------------
Pydantic schemas for Salma (Financial Analyst):

- FinancialInputs:     what the founder told us (every field optional; never invented).
- *Result models:      deterministic outputs of the calculation engine.
- FinancialAnalysis:   everything the engine computed for one request.
- FinanceAgentResponse: what `run_finance_agent` returns to routes / the orchestrator.

Conventions
-----------
* Every ``*_pct`` field is a percentage on a 0-100 scale (75 means 75%), never a ratio.
* Money fields are in ``FinancialInputs.currency``; the engine never converts currencies.
* ``None`` means "not provided". It is never silently replaced with zero.
"""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.ai.schemas.common import DeliverableDraft


FinanceTask = Literal["runway", "unit_economics", "break_even", "forecast", "concept"]
DataStatus = Literal["actual", "estimate", "forecast"]
AgentStatus = Literal["done", "needs_input", "failed"]


# ==============================================================================
# 1. Founder-provided inputs
# ==============================================================================

class HireEvent(BaseModel):
    """A planned hire that adds a recurring monthly cost from `month` onward."""

    month: int = Field(..., ge=1, description="Forecast month (1 = first month) the cost starts")
    monthly_cost: float = Field(..., ge=0, description="Fully loaded monthly cost of the hire")
    role: Optional[str] = Field(default=None, description="Role name, e.g. 'Backend engineer'")


class FundingEvent(BaseModel):
    """Cash received in a given forecast month (equity, loan, grant)."""

    month: int = Field(..., ge=1, description="Forecast month the cash arrives")
    amount: float = Field(..., ge=0, description="Amount received")
    source: Optional[str] = Field(default=None, description="e.g. 'Seed round', 'Bank loan'")


class FinancialInputs(BaseModel):
    """
    Startup financial inputs. Only values the founder actually stated (or typed
    into a form) belong here. Unknown values stay ``None``.
    """

    currency: Optional[str] = Field(default=None, description="ISO currency code stated by the founder, e.g. 'EGP' or 'USD'")
    data_status: DataStatus = Field(default="estimate", description="Whether the figures are actuals, estimates or forecasts")

    # Cash position
    cash_balance: Optional[float] = Field(default=None, description="Cash currently in the bank")
    monthly_revenue: Optional[float] = Field(default=None, ge=0, description="Current monthly revenue (MRR for subscriptions)")
    monthly_expenses: Optional[float] = Field(
        default=None,
        ge=0,
        description="Total monthly operating spend (salaries, rent, tools, marketing). "
        "If gross_margin_pct is also given, this is treated as spend excluding cost of goods sold.",
    )

    # Growth assumptions (forecast)
    revenue_growth_pct_monthly: Optional[float] = Field(default=None, ge=-100, le=1000, description="Expected month-over-month revenue growth, %")
    expense_growth_pct_monthly: Optional[float] = Field(default=None, ge=-100, le=1000, description="Expected month-over-month growth of operating spend, %")
    gross_margin_pct: Optional[float] = Field(default=None, ge=-100, le=100, description="Gross margin, % of revenue")
    launch_month: Optional[int] = Field(default=None, ge=1, description="Pre-revenue only: forecast month revenue starts")
    launch_revenue: Optional[float] = Field(default=None, ge=0, description="Pre-revenue only: monthly revenue in the launch month")

    # Unit economics
    arpu: Optional[float] = Field(default=None, ge=0, description="Average monthly revenue per customer")
    churn_rate_pct_monthly: Optional[float] = Field(default=None, ge=0, le=100, description="Monthly customer churn, %")
    cac: Optional[float] = Field(default=None, ge=0, description="Customer acquisition cost, if already known")
    orders_per_customer: Optional[float] = Field(
        default=None, ge=1, le=1000,
        description="Shops: orders a typical customer places over their lifetime (repeat purchases)",
    )
    sales_marketing_spend: Optional[float] = Field(default=None, ge=0, description="Sales + marketing spend for the period used to compute CAC")
    new_customers: Optional[int] = Field(default=None, ge=0, description="New customers won in that same period")

    # Break-even
    price_per_unit: Optional[float] = Field(default=None, ge=0, description="Selling price per unit / subscription")
    variable_cost_per_unit: Optional[float] = Field(default=None, ge=0, description="Variable cost per unit sold")
    fixed_costs_monthly: Optional[float] = Field(default=None, ge=0, description="Fixed monthly costs (rent, salaries, tools)")

    # Plans
    # Optional in the JSON schema because LLM tool calls often send null for "none";
    # the validator below turns null into an empty list, so code can always iterate.
    planned_hires: Optional[List[HireEvent]] = Field(default_factory=list)
    funding_events: Optional[List[FundingEvent]] = Field(default_factory=list)
    forecast_months: Optional[int] = Field(default=None, ge=1, le=60, description="Forecast horizon in months")
    target_runway_months: Optional[float] = Field(default=None, gt=0, le=60, description="Runway the founder wants after raising")

    @field_validator("planned_hires", "funding_events", mode="before")
    @classmethod
    def _null_list_to_empty(cls, value: object) -> object:
        return [] if value is None else value

    @field_validator("currency")
    @classmethod
    def _normalize_currency(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    def provided_fields(self) -> Dict[str, object]:
        """Non-empty fields only (used for prompts, merging and reports)."""
        data = self.model_dump(exclude_none=True)
        return {k: v for k, v in data.items() if v not in ([], "")}


# ==============================================================================
# 2. Engine results
# ==============================================================================

class RunwayResult(BaseModel):
    cash_balance: float
    monthly_revenue: float
    monthly_expenses: float
    net_burn_monthly: float = Field(..., description="Expenses minus revenue; negative means cash-flow positive")
    runway_months: Optional[float] = Field(default=None, description="None when the company is not burning cash")
    status: Literal["cash_flow_positive", "critical", "warning", "healthy", "out_of_cash"]


class UnitEconomicsResult(BaseModel):
    arpu: float
    gross_margin_pct: float
    churn_rate_pct_monthly: float
    contribution_per_customer_monthly: float
    avg_customer_lifetime_months: float
    ltv: float
    cac: Optional[float] = None
    ltv_to_cac: Optional[float] = None
    payback_months: Optional[float] = None
    health: Literal["unsustainable", "below_target", "healthy", "under_investing", "unknown"] = "unknown"


class OrderEconomicsResult(BaseModel):
    """Unit economics for businesses that sell products / one-off orders (no subscription)."""

    price_per_order: float
    cost_per_order: float
    gross_margin_pct: float
    contribution_per_order: float
    orders_per_customer: float
    ltv: float
    cac: Optional[float] = None
    ltv_to_cac: Optional[float] = None
    orders_to_recover_cac: Optional[float] = None
    health: Literal["unsustainable", "below_target", "healthy", "under_investing", "unknown"] = "unknown"


class BreakEvenResult(BaseModel):
    fixed_costs_monthly: float
    price_per_unit: float
    variable_cost_per_unit: float
    contribution_per_unit: float
    contribution_margin_pct: float
    break_even_units: int = Field(..., description="Units per month, rounded up")
    break_even_revenue: float = Field(..., description="Monthly revenue from selling break_even_units (units x price)")


class ForecastMonth(BaseModel):
    month: int
    revenue: float
    cogs: float
    gross_profit: float
    operating_expenses: float
    operating_cash_flow: float = Field(..., description="Gross profit minus operating expenses (before funding)")
    funding: float
    closing_cash: float


class ScenarioResult(BaseModel):
    name: Literal["optimistic", "expected", "pessimistic"]
    revenue_growth_pct_monthly: float
    expense_growth_pct_monthly: float
    expense_multiplier: float
    months: List[ForecastMonth]
    break_even_month: Optional[int] = Field(default=None, description="First month operating cash flow >= 0")
    cash_out_month: Optional[int] = Field(default=None, description="First month closing cash < 0")
    min_cash: float
    min_cash_month: int
    ending_cash: float
    total_revenue: float


class FundingRequirement(BaseModel):
    target_runway_months: float
    avg_monthly_burn: float = Field(..., description="Average monthly operating cash burn in the expected scenario")
    cash_needed_for_target: float
    current_cash: float
    recommended_raise: float
    shortfall_within_horizon: float = Field(..., description="Lowest cash balance below zero in the expected scenario, as a positive number")
    basis: str


class FinancialAnalysis(BaseModel):
    """Everything the deterministic engine computed for one request."""

    task: FinanceTask
    currency: Optional[str] = None
    data_status: DataStatus = "estimate"
    inputs: FinancialInputs
    runway: Optional[RunwayResult] = None
    unit_economics: Optional[UnitEconomicsResult] = None
    order_economics: Optional[OrderEconomicsResult] = None
    break_even: Optional[BreakEvenResult] = None
    scenarios: List[ScenarioResult] = Field(default_factory=list)
    funding: Optional[FundingRequirement] = None
    metrics: Dict[str, Optional[float]] = Field(default_factory=dict, description="Shared metric-registry values, e.g. finance.runway_months")
    assumptions: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)

    def scenario(self, name: str) -> Optional[ScenarioResult]:
        return next((s for s in self.scenarios if s.name == name), None)


# ==============================================================================
# 3. Agent response
# ==============================================================================

class FinanceAgentResponse(BaseModel):
    """Standard reply returned by `run_finance_agent`."""

    reply: str = Field(..., description="Founder-facing Markdown answer")
    agent_name: str = "Salma"
    role: str = "Financial Analyst"
    status: AgentStatus = "done"
    task: Optional[FinanceTask] = None
    missing_inputs: List[str] = Field(default_factory=list)
    questions: List[str] = Field(default_factory=list, description="Questions to ask the founder when status is needs_input")
    metrics: Dict[str, Optional[float]] = Field(default_factory=dict)
    analysis: Optional[FinancialAnalysis] = None
    deliverable: Optional[DeliverableDraft] = None
    follow_up_suggestions: List[str] = Field(default_factory=list)
    marketplace_upsells: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Marketplace cards for unhired teammates who can act on this answer (same shape as other agents)",
    )
