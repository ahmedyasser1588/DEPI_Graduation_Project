"""
Finance Calculation Engine
--------------------------
Deterministic, unit-tested financial maths for Salma. No LLM calls here.

Rule: the LLM never produces a number shown to the founder. It extracts inputs
and explains results; every figure comes from a function in this module.

Formulas (from the DEPI Financial Advisor data-acquisition doc):
    gross profit       = revenue - cost of goods sold
    net burn           = monthly expenses - monthly revenue        (cash basis)
    runway (months)    = cash / net burn                           (only when burn > 0)
    break-even units   = fixed costs / (price - variable cost/unit) (only when contribution > 0)
    LTV                = ARPU x gross margin / monthly churn
    CAC                = sales & marketing spend / new customers
    payback (months)   = CAC / (ARPU x gross margin)

All ``*_pct`` arguments are percentages on a 0-100 scale.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from app.ai.agents.finance.config import FinanceAgentConfig, ScenarioDeltas, finance_config
from app.ai.agents.finance.schemas import (
    BreakEvenResult,
    FinanceTask,
    FinancialAnalysis,
    FinancialInputs,
    ForecastMonth,
    FundingRequirement,
    OrderEconomicsResult,
    RunwayResult,
    ScenarioResult,
    UnitEconomicsResult,
)


class EngineError(ValueError):
    """Raised when inputs make a calculation undefined (e.g. zero churn for LTV)."""


def _r(value: float, digits: int = 2) -> float:
    """Round for presentation while keeping engine precision internally."""
    return round(float(value), digits)


# ==============================================================================
# 1. Core calculators
# ==============================================================================

def calc_runway(
    cash_balance: float,
    monthly_expenses: float,
    monthly_revenue: float = 0.0,
    *,
    critical_months: float = 3.0,
    warning_months: float = 6.0,
) -> RunwayResult:
    """Net burn and runway. Runway is undefined (None) when the company is not burning cash."""
    if monthly_expenses < 0 or monthly_revenue < 0:
        raise EngineError("Revenue and expenses cannot be negative.")

    net_burn = monthly_expenses - monthly_revenue

    if cash_balance <= 0 and net_burn > 0:
        return RunwayResult(
            cash_balance=_r(cash_balance),
            monthly_revenue=_r(monthly_revenue),
            monthly_expenses=_r(monthly_expenses),
            net_burn_monthly=_r(net_burn),
            runway_months=0.0,
            status="out_of_cash",
        )

    if net_burn <= 0:
        return RunwayResult(
            cash_balance=_r(cash_balance),
            monthly_revenue=_r(monthly_revenue),
            monthly_expenses=_r(monthly_expenses),
            net_burn_monthly=_r(net_burn),
            runway_months=None,
            status="cash_flow_positive",
        )

    runway = cash_balance / net_burn
    if runway < critical_months:
        status = "critical"
    elif runway < warning_months:
        status = "warning"
    else:
        status = "healthy"

    return RunwayResult(
        cash_balance=_r(cash_balance),
        monthly_revenue=_r(monthly_revenue),
        monthly_expenses=_r(monthly_expenses),
        net_burn_monthly=_r(net_burn),
        runway_months=_r(runway, 1),
        status=status,
    )


def calc_cac(sales_marketing_spend: float, new_customers: int) -> float:
    """Customer acquisition cost for one period."""
    if new_customers is None or new_customers <= 0:
        raise EngineError("CAC needs at least one new customer in the period.")
    if sales_marketing_spend < 0:
        raise EngineError("Sales and marketing spend cannot be negative.")
    return sales_marketing_spend / new_customers


def calc_unit_economics(
    arpu: float,
    gross_margin_pct: float,
    churn_rate_pct_monthly: float,
    *,
    cac: Optional[float] = None,
    sales_marketing_spend: Optional[float] = None,
    new_customers: Optional[int] = None,
) -> UnitEconomicsResult:
    """LTV, CAC, LTV:CAC and payback from monthly figures."""
    if churn_rate_pct_monthly <= 0:
        raise EngineError("Monthly churn must be above 0% to compute LTV (0% implies infinite lifetime).")
    if arpu < 0:
        raise EngineError("ARPU cannot be negative.")

    margin = gross_margin_pct / 100.0
    churn = churn_rate_pct_monthly / 100.0
    contribution = arpu * margin
    lifetime = 1.0 / churn
    ltv = contribution / churn

    resolved_cac = cac
    if resolved_cac is None and sales_marketing_spend is not None and new_customers:
        resolved_cac = calc_cac(sales_marketing_spend, new_customers)

    ratio: Optional[float] = None
    payback: Optional[float] = None
    health = "unknown"
    if resolved_cac is not None and resolved_cac > 0:
        ratio = ltv / resolved_cac
        if contribution > 0:
            payback = resolved_cac / contribution
        if ratio < 1:
            health = "unsustainable"
        elif ratio < 3:
            health = "below_target"
        elif ratio <= 5:
            health = "healthy"
        else:
            health = "under_investing"

    return UnitEconomicsResult(
        arpu=_r(arpu),
        gross_margin_pct=_r(gross_margin_pct),
        churn_rate_pct_monthly=_r(churn_rate_pct_monthly),
        contribution_per_customer_monthly=_r(contribution),
        avg_customer_lifetime_months=_r(lifetime, 1),
        ltv=_r(ltv),
        cac=_r(resolved_cac) if resolved_cac is not None else None,
        ltv_to_cac=_r(ratio) if ratio is not None else None,
        payback_months=_r(payback, 1) if payback is not None else None,
        health=health,
    )


def _health(ratio: Optional[float]) -> str:
    if ratio is None:
        return "unknown"
    if ratio < 1:
        return "unsustainable"
    if ratio < 3:
        return "below_target"
    if ratio <= 5:
        return "healthy"
    return "under_investing"


def calc_order_economics(
    price_per_order: float,
    *,
    variable_cost_per_order: Optional[float] = None,
    gross_margin_pct: Optional[float] = None,
    orders_per_customer: Optional[float] = None,
    cac: Optional[float] = None,
    sales_marketing_spend: Optional[float] = None,
    new_customers: Optional[int] = None,
) -> OrderEconomicsResult:
    """Per-order unit economics for shops: margin, contribution, customer value and CAC recovery."""
    if price_per_order <= 0:
        raise EngineError("The selling price must be above 0.")
    if variable_cost_per_order is not None:
        cost = float(variable_cost_per_order)
    elif gross_margin_pct is not None:
        cost = price_per_order * (1 - gross_margin_pct / 100.0)
    else:
        raise EngineError("Need the cost per order or the gross margin to compute unit economics.")

    contribution = price_per_order - cost
    margin = contribution / price_per_order * 100.0
    orders = float(orders_per_customer) if orders_per_customer else 1.0
    ltv = contribution * orders

    resolved_cac = cac
    if resolved_cac is None and sales_marketing_spend is not None and new_customers:
        resolved_cac = calc_cac(sales_marketing_spend, new_customers)

    ratio: Optional[float] = None
    orders_to_recover: Optional[float] = None
    if resolved_cac is not None and resolved_cac > 0:
        ratio = ltv / resolved_cac
        if contribution > 0:
            orders_to_recover = resolved_cac / contribution

    return OrderEconomicsResult(
        price_per_order=_r(price_per_order),
        cost_per_order=_r(cost),
        gross_margin_pct=_r(margin, 1),
        contribution_per_order=_r(contribution),
        orders_per_customer=_r(orders, 1),
        ltv=_r(ltv),
        cac=_r(resolved_cac) if resolved_cac is not None else None,
        ltv_to_cac=_r(ratio) if ratio is not None else None,
        orders_to_recover_cac=_r(orders_to_recover, 1) if orders_to_recover is not None else None,
        health="unsustainable" if contribution <= 0 else _health(ratio),
    )


def unit_economics_mode(inputs: FinancialInputs, prefer: Optional[str] = None) -> str:
    """'subscription' (ARPU + churn) or 'per_order' (price + cost per order), decided by what was given."""
    if inputs.arpu is not None or inputs.churn_rate_pct_monthly is not None:
        return "subscription"
    if inputs.price_per_unit is not None:
        return "per_order"
    return "per_order" if prefer == "per_order" else "subscription"


def calc_break_even(
    fixed_costs_monthly: float,
    price_per_unit: float,
    variable_cost_per_unit: float,
) -> BreakEvenResult:
    """Monthly break-even volume and revenue."""
    if fixed_costs_monthly < 0:
        raise EngineError("Fixed costs cannot be negative.")
    contribution = price_per_unit - variable_cost_per_unit
    if contribution <= 0:
        raise EngineError(
            "Price must be higher than variable cost per unit; otherwise every sale loses money "
            "and there is no break-even point."
        )
    units = math.ceil(round(fixed_costs_monthly / contribution, 9))
    margin_ratio = contribution / price_per_unit
    return BreakEvenResult(
        fixed_costs_monthly=_r(fixed_costs_monthly),
        price_per_unit=_r(price_per_unit),
        variable_cost_per_unit=_r(variable_cost_per_unit),
        contribution_per_unit=_r(contribution),
        contribution_margin_pct=_r(margin_ratio * 100),
        break_even_units=units,
        # Revenue from selling that whole number of units, so "27 units" and its revenue always match.
        break_even_revenue=_r(units * price_per_unit),
    )


# ==============================================================================
# 2. Monthly cash-flow projection and scenarios
# ==============================================================================

def project_cash_flow(
    inputs: FinancialInputs,
    *,
    months: int,
    name: str = "expected",
    revenue_growth_multiplier: float = 1.0,
    expense_multiplier: float = 1.0,
) -> ScenarioResult:
    """
    Month-by-month cash projection.

    Month 1 uses the current run-rate; growth compounds from month 2.
      revenue_m  = revenue_0 x (1 + g)^(m-1)          (or launch revenue for pre-revenue startups)
      cogs_m     = revenue_m x (1 - gross margin)     (0 if no gross margin was given)
      opex_m     = expenses_0 x multiplier x (1 + eg)^(m-1) + planned hires active in month m
      closing_m  = closing_(m-1) + gross profit_m - opex_m + funding_m
    """
    if inputs.cash_balance is None or inputs.monthly_expenses is None:
        raise EngineError("A projection needs cash_balance and monthly_expenses.")

    base_revenue = inputs.monthly_revenue or 0.0
    growth = (inputs.revenue_growth_pct_monthly or 0.0) / 100.0 * revenue_growth_multiplier
    expense_growth = (inputs.expense_growth_pct_monthly or 0.0) / 100.0
    margin = (inputs.gross_margin_pct / 100.0) if inputs.gross_margin_pct is not None else 1.0
    base_opex = inputs.monthly_expenses * expense_multiplier

    funding_by_month: Dict[int, float] = {}
    for event in inputs.funding_events:
        funding_by_month[event.month] = funding_by_month.get(event.month, 0.0) + event.amount

    cash = float(inputs.cash_balance)
    rows: List[ForecastMonth] = []
    break_even_month: Optional[int] = None
    cash_out_month: Optional[int] = None
    min_cash, min_cash_month = math.inf, 1
    total_revenue = 0.0

    for m in range(1, months + 1):
        if base_revenue > 0:
            revenue = base_revenue * (1 + growth) ** (m - 1)
        elif inputs.launch_month and inputs.launch_revenue and m >= inputs.launch_month:
            revenue = inputs.launch_revenue * (1 + growth) ** (m - inputs.launch_month)
        else:
            revenue = 0.0

        cogs = revenue * (1 - margin)
        gross_profit = revenue - cogs
        hires_cost = sum(h.monthly_cost for h in inputs.planned_hires if m >= h.month)
        opex = base_opex * (1 + expense_growth) ** (m - 1) + hires_cost
        operating_cf = gross_profit - opex
        funding = funding_by_month.get(m, 0.0)
        cash = cash + operating_cf + funding
        total_revenue += revenue

        if break_even_month is None and operating_cf >= 0:
            break_even_month = m
        if cash_out_month is None and cash < 0:
            cash_out_month = m
        if cash < min_cash:
            min_cash, min_cash_month = cash, m

        rows.append(
            ForecastMonth(
                month=m,
                revenue=_r(revenue),
                cogs=_r(cogs),
                gross_profit=_r(gross_profit),
                operating_expenses=_r(opex),
                operating_cash_flow=_r(operating_cf),
                funding=_r(funding),
                closing_cash=_r(cash),
            )
        )

    return ScenarioResult(
        name=name,  # type: ignore[arg-type]
        revenue_growth_pct_monthly=_r(growth * 100),
        expense_growth_pct_monthly=_r(expense_growth * 100),
        expense_multiplier=expense_multiplier,
        months=rows,
        break_even_month=break_even_month,
        cash_out_month=cash_out_month,
        min_cash=_r(min_cash),
        min_cash_month=min_cash_month,
        ending_cash=_r(cash),
        total_revenue=_r(total_revenue),
    )


def build_scenarios(
    inputs: FinancialInputs,
    *,
    months: int,
    optimistic: ScenarioDeltas,
    pessimistic: ScenarioDeltas,
) -> List[ScenarioResult]:
    """Expected case from the founder's inputs plus explicit optimistic / pessimistic deltas."""
    return [
        project_cash_flow(
            inputs,
            months=months,
            name="optimistic",
            revenue_growth_multiplier=optimistic.revenue_growth_multiplier,
            expense_multiplier=optimistic.expense_multiplier,
        ),
        project_cash_flow(inputs, months=months, name="expected"),
        project_cash_flow(
            inputs,
            months=months,
            name="pessimistic",
            revenue_growth_multiplier=pessimistic.revenue_growth_multiplier,
            expense_multiplier=pessimistic.expense_multiplier,
        ),
    ]


def calc_funding_requirement(
    expected: ScenarioResult,
    *,
    current_cash: float,
    target_runway_months: float,
) -> FundingRequirement:
    """
    How much to raise so the expected case has `target_runway_months` of runway.

      avg burn          = average monthly operating cash burn over the horizon (months with positive cash flow count as 0)
      cash for target   = avg burn x target runway
      recommended raise = max(0, cash for target - current cash)
    """
    burns = [max(0.0, -row.operating_cash_flow) for row in expected.months]
    avg_burn = sum(burns) / len(burns) if burns else 0.0
    needed = avg_burn * target_runway_months
    target_raise = max(0.0, needed - current_cash)
    shortfall = max(0.0, -expected.min_cash)
    # Never recommend less than the cash gap the forecast itself shows.
    raise_amount = max(target_raise, shortfall)

    if avg_burn == 0:
        basis = "The expected case never burns cash over the forecast, so no raise is needed to fund operations."
    elif shortfall > target_raise:
        basis = (
            f"The expected case runs out of cash in month {expected.cash_out_month} and falls to its lowest point "
            f"in month {expected.min_cash_month}; the raise covers that gap. (Average burn x target runway alone "
            "would understate it, because later profitable months pull the average down.)"
        )
    else:
        basis = (
            "Average monthly burn in the expected case multiplied by the target runway, "
            "minus cash already in the bank."
        )

    return FundingRequirement(
        target_runway_months=target_runway_months,
        avg_monthly_burn=_r(avg_burn),
        cash_needed_for_target=_r(needed),
        current_cash=_r(current_cash),
        recommended_raise=_r(raise_amount),
        shortfall_within_horizon=_r(shortfall),
        basis=basis,
    )


# ==============================================================================
# 3. Required inputs per task
# ==============================================================================

_REQUIRED: Dict[FinanceTask, Tuple[str, ...]] = {
    "runway": ("cash_balance", "monthly_expenses"),
    "unit_economics": ("arpu", "gross_margin_pct", "churn_rate_pct_monthly"),
    "break_even": ("fixed_costs_monthly", "price_per_unit", "variable_cost_per_unit"),
    "forecast": ("cash_balance", "monthly_expenses", "monthly_revenue"),
    "concept": (),
}


def missing_inputs(task: FinanceTask, inputs: FinancialInputs, prefer: Optional[str] = None) -> List[str]:
    """
    Inputs the founder still has to provide before the engine can run.
    prefer: 'per_order' or 'subscription', a hint for unit economics when the inputs don't decide it.
    """
    if task == "unit_economics" and unit_economics_mode(inputs, prefer) == "per_order":
        missing = [] if inputs.price_per_unit is not None else ["price_per_unit"]
        if inputs.variable_cost_per_unit is None and inputs.gross_margin_pct is None:
            missing.append("variable_cost_per_unit")
        return missing
    missing = [f for f in _REQUIRED[task] if getattr(inputs, f) is None]

    if task == "forecast" and inputs.monthly_revenue:
        # Growing revenue needs a growth assumption and a margin to be meaningful.
        if inputs.revenue_growth_pct_monthly is None:
            missing.append("revenue_growth_pct_monthly")
        if inputs.gross_margin_pct is None:
            missing.append("gross_margin_pct")
    return missing


# ==============================================================================
# 4. Orchestrating function
# ==============================================================================

def compute_analysis(
    task: FinanceTask,
    inputs: FinancialInputs,
    config: Optional[FinanceAgentConfig] = None,
) -> FinancialAnalysis:
    """
    Runs every calculation the task needs and records each assumption the engine made.
    Raises EngineError if required inputs are missing or make the maths undefined.
    """
    cfg = config or finance_config
    missing = missing_inputs(task, inputs)
    if missing:
        raise EngineError(f"Missing inputs for {task}: {', '.join(missing)}")

    analysis = FinancialAnalysis(
        task=task,
        currency=inputs.currency,
        data_status=inputs.data_status,
        inputs=inputs,
    )
    assumptions = analysis.assumptions
    warnings = analysis.warnings
    metrics = analysis.metrics

    if inputs.currency is None:
        assumptions.append("No currency was stated, so amounts are shown without a currency. Please confirm it.")
    if inputs.data_status != "actual":
        assumptions.append(f"Input figures are treated as {inputs.data_status}s, not audited actuals.")

    # --- Runway (also part of a forecast) ---------------------------------
    if task in ("runway", "forecast"):
        revenue = inputs.monthly_revenue
        if revenue is None:
            revenue = 0.0
            assumptions.append("No monthly revenue was stated, so runway assumes the startup is pre-revenue.")
        cash_out = float(inputs.monthly_expenses)  # type: ignore[arg-type]
        if inputs.gross_margin_pct is not None and revenue > 0:
            # Same convention as the projection: expenses exclude COGS when a margin is given.
            cash_out += revenue * (1 - inputs.gross_margin_pct / 100.0)
            assumptions.append(
                "Because a gross margin was given, monthly expenses are treated as operating spend excluding "
                "cost of goods sold; COGS is added on top when computing burn."
            )
        runway = calc_runway(
            inputs.cash_balance,  # type: ignore[arg-type]
            cash_out,
            revenue,
            critical_months=cfg.runway_critical_months,
            warning_months=cfg.runway_warning_months,
        )
        analysis.runway = runway
        metrics["finance.cash_balance"] = runway.cash_balance
        metrics["finance.monthly_revenue"] = runway.monthly_revenue
        metrics["finance.monthly_net_burn"] = runway.net_burn_monthly
        metrics["finance.runway_months"] = runway.runway_months
        if runway.status in ("critical", "out_of_cash"):
            warnings.append("Runway is under the critical threshold. Cutting burn or raising should be the first priority.")

    # --- Unit economics, per order (shops) -----------------------------------
    if task == "unit_economics" and unit_economics_mode(inputs) == "per_order":
        oe = calc_order_economics(
            inputs.price_per_unit,  # type: ignore[arg-type]
            variable_cost_per_order=inputs.variable_cost_per_unit,
            gross_margin_pct=inputs.gross_margin_pct,
            orders_per_customer=inputs.orders_per_customer,
            cac=inputs.cac,
            sales_marketing_spend=inputs.sales_marketing_spend,
            new_customers=inputs.new_customers,
        )
        analysis.order_economics = oe
        metrics["finance.price_per_order"] = oe.price_per_order
        metrics["finance.contribution_per_order"] = oe.contribution_per_order
        metrics["finance.gross_margin_pct"] = oe.gross_margin_pct
        metrics["finance.ltv"] = oe.ltv
        metrics["finance.cac"] = oe.cac
        metrics["finance.ltv_to_cac"] = oe.ltv_to_cac
        metrics["finance.orders_to_recover_cac"] = oe.orders_to_recover_cac
        if inputs.variable_cost_per_unit is None:
            assumptions.append("Cost per order is derived from the stated gross margin.")
        if inputs.orders_per_customer is None:
            assumptions.append(
                "Each customer is assumed to buy once (no repeat orders). Tell me how many orders a typical "
                "customer places to include repeat purchases in customer value."
            )
        if oe.contribution_per_order <= 0:
            warnings.append("Each order loses money before marketing: the cost per order is at or above the selling price.")
        if oe.cac is None:
            warnings.append("CAC is unknown (no ad/marketing cost per customer was given), so LTV:CAC could not be computed.")
        elif oe.orders_to_recover_cac is not None and oe.orders_to_recover_cac > oe.orders_per_customer:
            warnings.append("A typical customer does not place enough orders to earn back what it cost to acquire them.")

    # --- Unit economics, subscription --------------------------------------
    if task == "unit_economics" and analysis.order_economics is None:
        ue = calc_unit_economics(
            inputs.arpu,  # type: ignore[arg-type]
            inputs.gross_margin_pct,  # type: ignore[arg-type]
            inputs.churn_rate_pct_monthly,  # type: ignore[arg-type]
            cac=inputs.cac,
            sales_marketing_spend=inputs.sales_marketing_spend,
            new_customers=inputs.new_customers,
        )
        analysis.unit_economics = ue
        metrics["finance.gross_margin_pct"] = ue.gross_margin_pct
        metrics["finance.ltv"] = ue.ltv
        metrics["finance.cac"] = ue.cac
        metrics["finance.ltv_to_cac"] = ue.ltv_to_cac
        metrics["finance.payback_months"] = ue.payback_months
        if ue.cac is None:
            warnings.append("CAC is unknown (no CAC, or spend and new customers, were given), so LTV:CAC and payback could not be computed.")
        if inputs.churn_rate_pct_monthly is not None and inputs.churn_rate_pct_monthly < 1:
            warnings.append("Monthly churn below 1% gives a very long customer lifetime. LTV is sensitive to this assumption.")

    # --- Break-even -------------------------------------------------------
    if task == "break_even":
        be = calc_break_even(
            inputs.fixed_costs_monthly,  # type: ignore[arg-type]
            inputs.price_per_unit,  # type: ignore[arg-type]
            inputs.variable_cost_per_unit,  # type: ignore[arg-type]
        )
        analysis.break_even = be
        metrics["finance.break_even_units"] = float(be.break_even_units)
        metrics["finance.break_even_revenue"] = be.break_even_revenue

    # --- Forecast + scenarios + funding ----------------------------------
    if task == "forecast":
        months = inputs.forecast_months or cfg.default_forecast_months
        if inputs.forecast_months is None:
            assumptions.append(f"Forecast horizon set to the default of {months} months.")
        if inputs.expense_growth_pct_monthly is None:
            assumptions.append("Operating spend is held flat (0% monthly growth) apart from planned hires.")
        if not inputs.monthly_revenue and not (inputs.launch_month and inputs.launch_revenue):
            warnings.append("The startup is pre-revenue and no launch month or revenue was given, so the forecast contains costs only.")
        assumptions.append(
            "Optimistic case: revenue growth x{o_g} and spend x{o_e}. Pessimistic case: revenue growth x{p_g} and spend x{p_e}.".format(
                o_g=cfg.optimistic.revenue_growth_multiplier,
                o_e=cfg.optimistic.expense_multiplier,
                p_g=cfg.pessimistic.revenue_growth_multiplier,
                p_e=cfg.pessimistic.expense_multiplier,
            )
        )

        analysis.scenarios = build_scenarios(
            inputs,
            months=months,
            optimistic=cfg.optimistic,
            pessimistic=cfg.pessimistic,
        )
        expected = analysis.scenario("expected")
        assert expected is not None

        target = inputs.target_runway_months or cfg.default_target_runway_months
        if inputs.target_runway_months is None:
            assumptions.append(f"Funding need assumes a target runway of {target:g} months after raising.")
        analysis.funding = calc_funding_requirement(
            expected, current_cash=float(inputs.cash_balance), target_runway_months=target  # type: ignore[arg-type]
        )

        metrics["finance.break_even_month"] = float(expected.break_even_month) if expected.break_even_month else None
        metrics["finance.cash_out_month"] = float(expected.cash_out_month) if expected.cash_out_month else None
        metrics["finance.ending_cash"] = expected.ending_cash
        metrics["finance.recommended_raise"] = analysis.funding.recommended_raise

        if expected.cash_out_month:
            warnings.append(f"In the expected case cash runs out in month {expected.cash_out_month}.")
        pessimistic_case = analysis.scenario("pessimistic")
        if pessimistic_case and pessimistic_case.cash_out_month and not expected.cash_out_month:
            warnings.append(f"In the pessimistic case cash runs out in month {pessimistic_case.cash_out_month}.")

    return analysis
