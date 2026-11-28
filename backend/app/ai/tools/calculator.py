"""
Calculator & Financial Modeling Tool
------------------------------------
Performs deterministic mathematical and unit-economics calculations for startups:
- Safe arithmetic and formula evaluation (via AST)
- Unit Economics: CAC, LTV, LTV/CAC ratio, Payback Period, Churn Rate
- Financial Health: Burn Rate, Runway (months), Gross Margin, Growth Projections
"""

import ast
import math
import operator as op
import logging
from typing import Optional, Dict, Any, Union
from pydantic import BaseModel, Field
from langchain_core.tools import tool

logger = logging.getLogger(__name__)

# Allowed arithmetic operators
_OPERATORS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.FloorDiv: op.floordiv,
    ast.Mod: op.mod,
    ast.Pow: op.pow,
    ast.USub: op.neg,
    ast.UAdd: op.pos,
}

# Allowed math functions
_FUNCTIONS = {
    "sqrt": math.sqrt,
    "round": round,
    "abs": abs,
    "min": min,
    "max": max,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "pow": math.pow,
}


def _safe_eval(node: ast.AST) -> Union[int, float]:
    """Recursively evaluates an AST node strictly against safe whitelist."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise TypeError(f"Literal type {type(node.value).__name__} is not allowed.")

    elif isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _OPERATORS:
            raise TypeError(f"Binary operator {op_type.__name__} is not supported.")
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if op_type is ast.Pow and right > 1000:
            raise ValueError("Exponent too large to prevent overflow.")
        if op_type in (ast.Div, ast.FloorDiv, ast.Mod) and right == 0:
            raise ZeroDivisionError("Division by zero in mathematical expression.")
        return _OPERATORS[op_type](left, right)

    elif isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _OPERATORS:
            raise TypeError(f"Unary operator {op_type.__name__} is not supported.")
        return _OPERATORS[op_type](_safe_eval(node.operand))

    elif isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise TypeError("Function calls must use standard function names.")
        func_name = node.func.id.lower()
        if func_name not in _FUNCTIONS:
            raise ValueError(f"Function '{func_name}' is not in the safe mathematical whitelist.")
        args = [_safe_eval(arg) for arg in node.args]
        return _FUNCTIONS[func_name](*args)

    raise TypeError(f"Unsupported syntax in expression: {type(node).__name__}")


def safe_calculate(expression: str) -> str:
    """
    Safely calculates any mathematical expression string without using eval().

    Args:
        expression: Mathematical string (e.g., '(50000 - 12000) / 12 * 1.15').

    Returns:
        String with calculation result or human-readable error.
    """
    try:
        clean_expr = expression.strip().replace("^", "**")
        tree = ast.parse(clean_expr, mode="eval")
        result = _safe_eval(tree.body)
        
        # Format neatly
        if isinstance(result, float) and result.is_integer():
            formatted = f"{int(result):,}"
        elif isinstance(result, float):
            formatted = f"{result:,.4f}".rstrip("0").rstrip(".")
        else:
            formatted = f"{result:,}"

        return f"Result: {formatted} (exact value: {result})"
    except ZeroDivisionError:
        return "Error: Division by zero is undefined."
    except Exception as e:
        logger.warning(f"Failed to evaluate expression '{expression}': {e}")
        return f"Error evaluating expression: {str(e)}"


# ---------------------------------------------------------------------------
# Specialized Unit-Economics & Financial Health Calculators
# ---------------------------------------------------------------------------
def calculate_cac(marketing_sales_costs: float, new_customers: int) -> Dict[str, Any]:
    """Calculates Customer Acquisition Cost (CAC)."""
    if new_customers <= 0:
        return {"error": "New customers count must be greater than zero."}
    cac = marketing_sales_costs / new_customers
    return {
        "cac": round(cac, 2),
        "total_cost": marketing_sales_costs,
        "new_customers": new_customers,
    }


def calculate_ltv(
    arpu: float, gross_margin_pct: float, churn_rate_pct: float
) -> Dict[str, Any]:
    """Calculates Customer Lifetime Value (LTV)."""
    if churn_rate_pct <= 0:
        return {"error": "Churn rate must be greater than zero."}
    margin_ratio = gross_margin_pct / 100.0 if gross_margin_pct > 1 else gross_margin_pct
    churn_ratio = churn_rate_pct / 100.0 if churn_rate_pct > 1 else churn_rate_pct

    ltv = (arpu * margin_ratio) / churn_ratio
    lifespan_months = 1.0 / churn_ratio
    return {
        "ltv": round(ltv, 2),
        "arpu": arpu,
        "gross_margin_pct": round(margin_ratio * 100, 2),
        "churn_rate_pct": round(churn_ratio * 100, 2),
        "avg_customer_lifespan_months": round(lifespan_months, 1),
    }


def calculate_runway(
    cash_balance: float, monthly_gross_burn: float, monthly_revenue: float = 0.0
) -> Dict[str, Any]:
    """Calculates Net Burn Rate and Runway in months."""
    net_burn = monthly_gross_burn - monthly_revenue
    if net_burn <= 0:
        return {
            "net_burn": round(net_burn, 2),
            "runway_months": "Unlimited (company is profitable or at break-even)",
            "cash_balance": cash_balance,
            "status": "Profitable / Cash-flow positive",
        }

    runway_months = cash_balance / net_burn
    status = (
        "Critical (less than 3 months)"
        if runway_months < 3
        else "Warning (3 to 6 months)"
        if runway_months < 6
        else "Healthy & Stable (more than 6 months)"
    )
    return {
        "cash_balance": cash_balance,
        "net_burn_monthly": round(net_burn, 2),
        "runway_months": round(runway_months, 1),
        "status": status,
    }


def calculate_startup_metrics(
    cac: Optional[float] = None,
    ltv: Optional[float] = None,
    cash_balance: Optional[float] = None,
    monthly_burn: Optional[float] = None,
    monthly_revenue: Optional[float] = None,
    arpu: Optional[float] = None,
    gross_margin_pct: Optional[float] = None,
) -> str:
    """
    Computes a comprehensive financial health and unit economics summary for a startup.
    """
    lines = ["### Startup Financial Health & Unit Economics Report:"]

    # 1. LTV / CAC Ratio
    if ltv is not None and cac is not None and cac > 0:
        ratio = ltv / cac
        benchmark = (
            "⚠️ Unsustainable (< 1:1) - CAC exceeds customer value"
            if ratio < 1
            else "Below Target Benchmark (1:1 - 3:1)"
            if ratio < 3
            else "Healthy & Optimal (3:1 - 5:1) - Startup gold standard"
            if ratio <= 5
            else "Very High (> 5:1) - Opportunity to invest more aggressively in growth"
        )
        lines.append(f"- **LTV/CAC Ratio:** `{ratio:.2f}:1` ({benchmark})")
        lines.append(f"  - Customer Lifetime Value (LTV): `{ltv:,.2f}`")
        lines.append(f"  - Customer Acquisition Cost (CAC): `{cac:,.2f}`")

    # 2. Payback Period
    if cac is not None and arpu is not None and arpu > 0:
        margin = (gross_margin_pct / 100.0) if gross_margin_pct and gross_margin_pct > 1 else (gross_margin_pct or 0.8)
        monthly_contribution = arpu * margin
        if monthly_contribution > 0:
            payback = cac / monthly_contribution
            lines.append(f"- **CAC Payback Period:** `{payback:.1f}` months (Assumed margin: {margin*100:.0f}%)")

    # 3. Runway & Burn Rate
    if cash_balance is not None and monthly_burn is not None:
        rev = monthly_revenue or 0.0
        runway_info = calculate_runway(cash_balance, monthly_burn, rev)
        lines.append(f"- **Monthly Net Burn:** `{runway_info.get('net_burn_monthly', monthly_burn):,.2f}`")
        lines.append(f"- **Runway Remaining:** `{runway_info['runway_months']}` months")
        lines.append(f"- **Runway Status:** {runway_info['status']}")

    if len(lines) == 1:
        return "Please provide inputs to compute financial metrics (e.g. CAC and LTV, or cash balance and monthly burn)."

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# LangChain Tools
# ---------------------------------------------------------------------------
class CalculatorInput(BaseModel):
    expression: str = Field(
        ...,
        description="The mathematical arithmetic expression to evaluate (e.g. '(150000 - 35000) / 12', '5000 * 1.25**3').",
    )


@tool("calculator", args_schema=CalculatorInput)
def calculator_tool(expression: str) -> str:
    """
    Perform deterministic, precise arithmetic calculations.
    Always use this tool for any math calculations, unit costs, pricing, percentages, or formula results.
    """
    return safe_calculate(expression)


class StartupMetricsInput(BaseModel):
    cac: Optional[float] = Field(default=None, description="Customer Acquisition Cost (CAC)")
    ltv: Optional[float] = Field(default=None, description="Customer Lifetime Value (LTV)")
    cash_balance: Optional[float] = Field(default=None, description="Current bank cash reserves")
    monthly_burn: Optional[float] = Field(default=None, description="Monthly gross operating expenses")
    monthly_revenue: Optional[float] = Field(default=0.0, description="Monthly recurring revenue (MRR)")
    arpu: Optional[float] = Field(default=None, description="Average Revenue Per User/Customer monthly")
    gross_margin_pct: Optional[float] = Field(default=80.0, description="Gross margin percentage (default 80%)")


@tool("startup_financial_calculator", args_schema=StartupMetricsInput)
def startup_financial_tool(
    cac: Optional[float] = None,
    ltv: Optional[float] = None,
    cash_balance: Optional[float] = None,
    monthly_burn: Optional[float] = None,
    monthly_revenue: Optional[float] = 0.0,
    arpu: Optional[float] = None,
    gross_margin_pct: Optional[float] = 80.0,
) -> str:
    """
    Calculate startup unit economics and financial indicators:
    LTV/CAC ratio, Payback period in months, Net burn rate, and Runway duration.
    """
    return calculate_startup_metrics(
        cac=cac,
        ltv=ltv,
        cash_balance=cash_balance,
        monthly_burn=monthly_burn,
        monthly_revenue=monthly_revenue,
        arpu=arpu,
        gross_margin_pct=gross_margin_pct,
    )


# Aliases
calculator = calculator_tool
financial_calculator = startup_financial_tool
