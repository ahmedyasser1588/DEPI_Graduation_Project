"""
Finance Report Rendering
------------------------
Turns a FinancialAnalysis into Markdown with no LLM involved. Used for:
* the deliverable body (tables the founder can trust), and
* the fallback summary when the LLM explanation fails the number check.
"""

from typing import List, Optional

from app.ai.agents.finance.schemas import FinancialAnalysis, ScenarioResult


_FIELD_LABELS = {
    "currency": "Currency",
    "data_status": "Figures are",
    "cash_balance": "Cash in bank",
    "monthly_revenue": "Monthly revenue",
    "monthly_expenses": "Monthly expenses",
    "revenue_growth_pct_monthly": "Revenue growth (monthly %)",
    "expense_growth_pct_monthly": "Spend growth (monthly %)",
    "gross_margin_pct": "Gross margin (%)",
    "launch_month": "Launch month",
    "launch_revenue": "Revenue at launch",
    "arpu": "ARPU (monthly)",
    "churn_rate_pct_monthly": "Churn (monthly %)",
    "cac": "CAC",
    "orders_per_customer": "Orders per customer (lifetime)",
    "sales_marketing_spend": "Sales & marketing spend",
    "new_customers": "New customers",
    "price_per_unit": "Price per unit",
    "variable_cost_per_unit": "Variable cost per unit",
    "fixed_costs_monthly": "Fixed costs (monthly)",
    "forecast_months": "Forecast horizon (months)",
    "target_runway_months": "Target runway (months)",
}

_TITLES = {
    "runway": "Runway & Burn Analysis",
    "unit_economics": "Unit Economics Analysis",
    "break_even": "Break-even Analysis",
    "forecast": "Cash-flow Forecast & Scenarios",
}

_STATUS = {
    "cash_flow_positive": "Cash-flow positive (not burning cash)",
    "critical": "Critical (under 3 months)",
    "warning": "Warning (3-6 months)",
    "healthy": "Healthy (6+ months)",
    "out_of_cash": "Out of cash",
}

_HEALTH = {
    "unsustainable": "Unsustainable (LTV below CAC)",
    "below_target": "Below the common 3:1 target",
    "healthy": "Healthy (3:1 to 5:1)",
    "under_investing": "Very high (may be under-investing in growth)",
    "unknown": "Unknown (CAC not provided)",
}


def money(value: Optional[float], currency: Optional[str]) -> str:
    if value is None:
        return "n/a"
    text = f"{value:,.0f}" if abs(value) >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{text} {currency}" if currency else text


def num(value: Optional[float], digits: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{value:,.0f}"


def _month(value: Optional[int]) -> str:
    return f"Month {value}" if value else "Not within horizon"


def title_for(analysis: FinancialAnalysis) -> str:
    return _TITLES.get(analysis.task, "Financial Analysis")


def _inputs_table(analysis: FinancialAnalysis) -> List[str]:
    provided = analysis.inputs.provided_fields()
    lines = ["## Inputs used", "", "| Input | Value |", "| --- | --- |"]
    cur = analysis.currency
    money_fields = {
        "cash_balance", "monthly_revenue", "monthly_expenses", "launch_revenue", "arpu", "cac",
        "sales_marketing_spend", "price_per_unit", "variable_cost_per_unit", "fixed_costs_monthly",
    }
    for field, label in _FIELD_LABELS.items():
        if field not in provided:
            continue
        value = provided[field]
        shown = money(value, cur) if field in money_fields else str(value)
        lines.append(f"| {label} | {shown} |")
    for hire in analysis.inputs.planned_hires:
        lines.append(f"| Hire from month {hire.month}{' (' + hire.role + ')' if hire.role else ''} | {money(hire.monthly_cost, cur)} / month |")
    for event in analysis.inputs.funding_events:
        lines.append(f"| Funding in month {event.month}{' (' + event.source + ')' if event.source else ''} | {money(event.amount, cur)} |")
    return lines


def _scenario_table(scenarios: List[ScenarioResult], currency: Optional[str]) -> List[str]:
    lines = [
        "## Scenarios",
        "",
        "| Scenario | Revenue growth / month | Spend vs plan | Ending cash | Lowest cash | Cash runs out | Operating break-even |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in scenarios:
        lines.append(
            f"| {s.name.title()} | {num(s.revenue_growth_pct_monthly, 2)}% | x{s.expense_multiplier:g} | "
            f"{money(s.ending_cash, currency)} | {money(s.min_cash, currency)} (month {s.min_cash_month}) | "
            f"{_month(s.cash_out_month)} | {_month(s.break_even_month)} |"
        )
    return lines


def _monthly_table(s: ScenarioResult, currency: Optional[str]) -> List[str]:
    unit = f" ({currency})" if currency else ""
    lines = [
        f"## Expected case, month by month{unit}",
        "",
        "| Month | Revenue | COGS | Operating spend | Operating cash flow | Funding | Closing cash |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in s.months:
        lines.append(
            f"| {row.month} | {money(row.revenue, None)} | {money(row.cogs, None)} | {money(row.operating_expenses, None)} | "
            f"{money(row.operating_cash_flow, None)} | {money(row.funding, None)} | {money(row.closing_cash, None)} |"
        )
    return lines


def _recover(orders: Optional[float], arabic: bool = False) -> str:
    if orders is None:
        return "n/a"
    if orders < 1:
        return "أقل من أوردر واحد (أول أوردر بيغطيها)" if arabic else "Less than 1 (the first order covers it)"
    return num(orders)


def render_report(analysis: FinancialAnalysis) -> str:
    """Full deterministic Markdown report for the deliverable."""
    cur = analysis.currency
    lines: List[str] = [f"# {title_for(analysis)}", ""]
    lines += _inputs_table(analysis) + [""]

    if analysis.runway:
        r = analysis.runway
        lines += [
            "## Runway",
            "",
            f"- **Net burn:** {money(r.net_burn_monthly, cur)} per month",
            f"- **Runway:** {num(r.runway_months) + ' months' if r.runway_months is not None else 'Not applicable (cash-flow positive)'}",
            f"- **Status:** {_STATUS[r.status]}",
            "",
        ]

    if analysis.unit_economics:
        u = analysis.unit_economics
        lines += [
            "## Unit economics",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Contribution per customer / month | {money(u.contribution_per_customer_monthly, cur)} |",
            f"| Average customer lifetime | {num(u.avg_customer_lifetime_months)} months |",
            f"| LTV | {money(u.ltv, cur)} |",
            f"| CAC | {money(u.cac, cur)} |",
            f"| LTV:CAC | {num(u.ltv_to_cac, 2) + ':1' if u.ltv_to_cac is not None else 'n/a'} |",
            f"| CAC payback | {num(u.payback_months) + ' months' if u.payback_months is not None else 'n/a'} |",
            f"| Assessment | {_HEALTH[u.health]} |",
            "",
        ]

    if analysis.order_economics:
        o = analysis.order_economics
        lines += [
            "## Unit economics (per order)",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Selling price per order | {money(o.price_per_order, cur)} |",
            f"| Cost per order | {money(o.cost_per_order, cur)} |",
            f"| Profit per order before marketing | {money(o.contribution_per_order, cur)} ({num(o.gross_margin_pct)}% margin) |",
            f"| Orders per customer | {num(o.orders_per_customer)} |",
            f"| Customer value (LTV) | {money(o.ltv, cur)} |",
            f"| CAC | {money(o.cac, cur)} |",
            f"| LTV:CAC | {num(o.ltv_to_cac, 2) + ':1' if o.ltv_to_cac is not None else 'n/a'} |",
            f"| Orders needed to earn back CAC | {_recover(o.orders_to_recover_cac)} |",
            f"| Assessment | {_HEALTH[o.health]} |",
            "",
        ]

    if analysis.break_even:
        b = analysis.break_even
        lines += [
            "## Break-even",
            "",
            f"- **Contribution per unit:** {money(b.contribution_per_unit, cur)} ({num(b.contribution_margin_pct)}% margin)",
            f"- **Break-even volume:** {b.break_even_units:,} units per month",
            f"- **Break-even revenue:** {money(b.break_even_revenue, cur)} per month",
            "",
        ]

    if analysis.scenarios:
        lines += _scenario_table(analysis.scenarios, cur) + [""]
        expected = analysis.scenario("expected")
        if expected:
            lines += _monthly_table(expected, cur) + [""]

    if analysis.funding:
        f = analysis.funding
        lines += [
            "## Funding requirement",
            "",
            f"- **Average monthly burn (expected case):** {money(f.avg_monthly_burn, cur)}",
            f"- **Cash needed for {num(f.target_runway_months)} months of runway:** {money(f.cash_needed_for_target, cur)}",
            f"- **Recommended raise:** {money(f.recommended_raise, cur)}",
            f"- **How it is calculated:** {f.basis}",
            "",
        ]

    if analysis.assumptions:
        lines += ["## Assumptions", ""] + [f"- {a}" for a in analysis.assumptions] + [""]
    if analysis.warnings:
        lines += ["## Warnings", ""] + [f"- {w}" for w in analysis.warnings] + [""]

    lines.append(
        # Asterisk italics: the platform's Markdown parser does not render _underscore_ italics.
        "*Every number above comes from Salma's calculation engine using the inputs listed. "
        "This is business-planning support, not accounting, tax or investment advice.*"
    )
    return "\n".join(lines)


def fallback_summary(analysis: FinancialAnalysis, arabic: bool = False) -> str:
    """Short, number-safe summary used when the LLM explanation is unavailable or fails the check."""
    cur = analysis.currency
    points: List[str] = []

    if analysis.runway:
        r = analysis.runway
        if r.runway_months is None:
            points.append(
                "الشركة لا تحرق كاش حاليًا (الإيرادات تغطي المصروفات)." if arabic
                else "You are not burning cash right now: revenue covers expenses."
            )
        else:
            points.append(
                f"صافي الحرق الشهري {money(r.net_burn_monthly, cur)} والـ runway حوالي {num(r.runway_months)} شهر." if arabic
                else f"Net burn is {money(r.net_burn_monthly, cur)} a month, giving about {num(r.runway_months)} months of runway."
            )
    if analysis.unit_economics:
        u = analysis.unit_economics
        ratio = f"{num(u.ltv_to_cac, 2)}:1" if u.ltv_to_cac is not None else "n/a"
        points.append(
            f"قيمة العميل (LTV) {money(u.ltv, cur)} ونسبة LTV:CAC هي {ratio}." if arabic
            else f"Customer lifetime value is {money(u.ltv, cur)} and LTV:CAC is {ratio}."
        )
    if analysis.order_economics:
        o = analysis.order_economics
        if arabic:
            text = f"كل أوردر بيكسب {money(o.contribution_per_order, cur)} بعد تكلفة المنتج (هامش {num(o.gross_margin_pct)}%)."
            if o.orders_to_recover_cac is not None:
                text += f" وتكلفة جذب العميل {money(o.cac, cur)}: {_recover(o.orders_to_recover_cac, arabic=True)}."
        else:
            text = f"Each order makes {money(o.contribution_per_order, cur)} after product cost ({num(o.gross_margin_pct)}% margin)."
            if o.orders_to_recover_cac is not None:
                text += f" Orders needed to earn back the {money(o.cac, cur)} it costs to win a customer: {_recover(o.orders_to_recover_cac).lower()}."
        points.append(text)
    if analysis.break_even:
        b = analysis.break_even
        points.append(
            f"نقطة التعادل {b.break_even_units:,} وحدة شهريًا ({money(b.break_even_revenue, cur)} إيراد)." if arabic
            else f"You break even at {b.break_even_units:,} units a month ({money(b.break_even_revenue, cur)} in revenue)."
        )
    expected = analysis.scenario("expected")
    if expected:
        out = f"month {expected.cash_out_month}" if expected.cash_out_month else "not within the forecast"
        points.append(
            f"في السيناريو المتوقع الكاش في آخر الفترة {money(expected.ending_cash, cur)}." if arabic
            else f"In the expected case you end the forecast with {money(expected.ending_cash, cur)}; cash runs out: {out}."
        )
    if analysis.funding and analysis.funding.recommended_raise > 0:
        points.append(
            f"المبلغ المقترح للتمويل {money(analysis.funding.recommended_raise, cur)}." if arabic
            else f"The suggested raise is {money(analysis.funding.recommended_raise, cur)}."
        )

    header = "**الخلاصة:**" if arabic else "**Summary:**"
    body = "\n".join(f"- {p}" for p in points)
    tail = "التفاصيل الكاملة والافتراضات في التقرير المرفق." if arabic else "The full tables and assumptions are in the attached report."
    return f"{header}\n{body}\n\n{tail}"
