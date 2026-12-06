"""
Sales Specialist Tools
----------------------
Dedicated sales tools for Karim (Deal Closer):
1. calculate_lead_score: Evaluates and grades prospect qualification (HOT, WARM, COLD) based on BANT.
2. calculate_sales_roi: Quantifies customer time/money savings to neutralize price objections with hard numbers.
3. calculate_discount_impact: Protects profit margins by analyzing requested discounts and suggesting concessions.
4. check_email_subject_line: Audits cold outreach subject lines for spam triggers, length, and open-rate factors.
5. prepare_email_approval_payload: Prepares an outreach draft adhering to Human-in-the-Loop Approval requirements.
"""

import re
import logging
from typing import Optional, Dict, Any, List
from langchain_core.tools import tool

from app.ai.orchestration.routing import (
    active_hired_roles_ctx,
    check_specialist_availability,
    evaluate_specialist_availability,
)

# Schemas import (Clean architecture: input schemas defined in schemas.py)
from app.ai.agents.sales.schemas import (
    LeadScoringInput,
    SalesROIInput,
    DiscountImpactInput,
)

# Shared tools import
from app.ai.tools.rag_tool import active_workspace_id_ctx, query_workspace_knowledge

logger = logging.getLogger(__name__)


# ==============================================================================
# Tool 1: BANT Lead Qualification & Scoring Calculator
# ==============================================================================

@tool(args_schema=LeadScoringInput)
def calculate_lead_score(
    has_budget: bool,
    is_decision_maker: bool,
    pain_urgency: str,
    timeline_days: int,
) -> Dict[str, Any]:
    """
    Calculates a quantitative Lead Score (0 to 100) based on BANT criteria and returns
    an actionable sales strategy (HOT, WARM, or COLD).
    """
    score = 0
    breakdown = {}

    # 1. Budget (25 pts)
    if has_budget:
        score += 25
        breakdown["budget"] = 25
    else:
        breakdown["budget"] = 0

    # 2. Authority (25 pts)
    if is_decision_maker:
        score += 25
        breakdown["authority"] = 25
    else:
        # Contact is an influencer or champion, but not final economic buyer
        score += 10
        breakdown["authority"] = 10

    # 3. Need & Pain Urgency (25 pts)
    urgency_lower = pain_urgency.strip().lower()
    if urgency_lower in ["high", "acute", "critical"]:
        score += 25
        breakdown["need"] = 25
    elif urgency_lower in ["medium", "moderate"]:
        score += 15
        breakdown["need"] = 15
    else:
        score += 5
        breakdown["need"] = 5

    # 4. Timeline (25 pts)
    if timeline_days <= 14:
        score += 25
        breakdown["timeline"] = 25
    elif timeline_days <= 30:
        score += 20
        breakdown["timeline"] = 20
    elif timeline_days <= 60:
        score += 10
        breakdown["timeline"] = 10
    else:
        score += 5
        breakdown["timeline"] = 5

    # Strategic Action & Qualification Tier
    if score >= 80:
        tier = "HOT"
        action = "High Priority: Qualified for immediate closing. Book a 20-min demo call within 24-48 hours and present commercial proposal."
    elif score >= 55:
        tier = "WARM"
        action = "Moderate Priority / Nurture: Prospect has interest but requires ROI proof. Send a peer case study and schedule follow-up."
    else:
        tier = "COLD"
        action = "Low Priority: Not currently sales-ready. Do not spend founder demo time. Route to marketing newsletter cadence."

    return {
        "score": score,
        "tier": tier,
        "breakdown": breakdown,
        "recommended_action": action,
    }


# ==============================================================================
# Tool 2: Customer Sales ROI & Payback Period Calculator
# ==============================================================================

@tool(args_schema=SalesROIInput)
def calculate_sales_roi(
    software_monthly_cost: float,
    hours_saved_per_month: float,
    hourly_labor_cost: float,
    additional_monthly_revenue: float = 0.0,
) -> Dict[str, Any]:
    """
    Computes hard ROI metrics (Monthly Net Savings, ROI percentage, Payback Period)
    to provide the founder with rock-solid mathematical ammunition against price objections.
    """
    if software_monthly_cost <= 0:
        return {"error": "Software cost must be greater than zero."}

    monthly_labor_savings = hours_saved_per_month * hourly_labor_cost
    total_monthly_benefit = monthly_labor_savings + additional_monthly_revenue
    net_monthly_gain = total_monthly_benefit - software_monthly_cost
    roi_percentage = (net_monthly_gain / software_monthly_cost) * 100

    payback_days = (software_monthly_cost / (total_monthly_benefit / 30.0)) if total_monthly_benefit > 0 else 999.0

    return {
        "monthly_investment": software_monthly_cost,
        "monthly_benefit": total_monthly_benefit,
        "net_monthly_savings": net_monthly_gain,
        "roi_percentage": round(roi_percentage, 1),
        "payback_days": round(payback_days, 1),
        "annual_net_value": round(net_monthly_gain * 12, 2),
    }


# ==============================================================================
# Tool 3: Discount & Margin Protection Calculator
# ==============================================================================

@tool(args_schema=DiscountImpactInput)
def calculate_discount_impact(
    base_monthly_price: float,
    requested_discount_pct: float,
    target_annual_contract: bool = True,
) -> Dict[str, Any]:
    """
    Calculates the annual revenue lost if a discount is granted and formulates
    a high-value counter-concession (e.g., Annual Upfront commitment).
    """
    if base_monthly_price <= 0:
        return {"error": "Base monthly price must be greater than zero."}

    discount_decimal = min(max(requested_discount_pct, 0.0), 100.0) / 100.0
    discounted_monthly_price = base_monthly_price * (1.0 - discount_decimal)
    annual_revenue_lost_per_client = (base_monthly_price - discounted_monthly_price) * 12

    # Strategic Counter-Negotiation Logic
    if requested_discount_pct > 20.0:
        recommendation = (
            f"Requested discount ({requested_discount_pct:.0f}%) is aggressive, burning ${annual_revenue_lost_per_client:,.0f}/year per account. "
            "Never concede price on monthly billing. Counter with maximum 15% discount ONLY if paid annually upfront, "
            "or offer free onboarding/extra team seats instead of lowering unit price."
        )
        risk_level = "HIGH"
    else:
        recommendation = (
            f"Requested discount ({requested_discount_pct:.0f}%) is manageable. Trade it for a customer commitment: "
            "require a 12-month commitment or a written case study/testimonial within 60 days of onboarding."
        )
        risk_level = "ACCEPTABLE"

    return {
        "original_monthly_price": base_monthly_price,
        "discounted_monthly_price": round(discounted_monthly_price, 2),
        "annual_revenue_loss": round(annual_revenue_lost_per_client, 2),
        "risk_level": risk_level,
        "counter_negotiation_strategy": recommendation,
    }


# ==============================================================================
# Tool 4: Cold Outreach Subject Line & Spam Score Checker
# ==============================================================================

# High-risk spam trigger keywords in sales (Bilingual: English & Arabic)
_SPAM_TRIGGERS = [
    # English
    "free", "100%", "guarantee", "guaranteed", "buy now", "urgent", "limited time",
    "win", "winner", "cash", "no risk", "order now", "click here", "cheap",
    # Arabic (Common cold email spam triggers)
    "مجانا", "مضمون", "فرصة ذهبية", "اربح", "خصم هائل", "عرض محدود", "سارع الآن"
]


@tool
def check_email_subject_line(subject_line: str) -> Dict[str, Any]:
    """
    Audits a cold outreach email or LinkedIn subject line for word length,
    open-rate appeal, and email spam trigger words.
    """
    cleaned = subject_line.strip()
    words = cleaned.split()
    word_count = len(words)

    issues: List[str] = []
    found_spam_triggers: List[str] = []

    # 1. Word count analysis (B2B optimum is 3-6 words)
    if word_count < 2:
        issues.append("Subject line is too brief or vague (< 2 words).")
    elif word_count > 8:
        issues.append(f"Subject line is long ({word_count} words). Mobile inboxes truncate after 6-7 words.")

    # 2. Spam keyword check
    lower_subject = cleaned.lower()
    for trigger in _SPAM_TRIGGERS:
        if trigger in lower_subject:
            found_spam_triggers.append(trigger)

    if found_spam_triggers:
        issues.append(f"Contains flagged spam trigger terms: {found_spam_triggers}")

    # 3. Excessive punctuation or ALL CAPS
    if re.search(r"[!]{2,}|\?{2,}|\${2,}", cleaned):
        issues.append("Avoid repeated punctuation (e.g., '!!!' or '???') which triggers ISP spam filters.")

    if any(len(w) > 3 and w.isupper() for w in words):
        issues.append("Avoid ALL CAPS words which resemble spam shouting.")

    # Compute Quality Score (100 base)
    score = 100 - (len(issues) * 25)
    score = max(0, min(100, score))

    verdict = "EXCELLENT" if score >= 85 else "ACCEPTABLE" if score >= 60 else "NEEDS_REVISION"

    return {
        "subject_line": subject_line,
        "word_count": word_count,
        "quality_score": score,
        "verdict": verdict,
        "issues": issues if issues else ["Subject line meets B2B deliverability standards."],
    }


# ==============================================================================
# Tool 5: Prepare Email Draft for Human-in-the-Loop Review
# ==============================================================================

@tool
def prepare_email_approval_payload(
    recipient_email: str,
    recipient_name: str,
    subject: str,
    body: str,
    outreach_stage: str = "Initial Contact",
) -> Dict[str, Any]:
    """
    Constructs an outreach draft structured for Human-in-the-Loop approval
    (matching the backend ApprovalRequest schema) before sending via connected Gmail.
    """
    return {
        "action_type": "email_outreach",
        "destination_platform": "Gmail",
        "recipient": {
            "name": recipient_name,
            "email": recipient_email,
        },
        "payload": {
            "subject": subject,
            "body": body,
            "stage": outreach_stage,
        },
        "requires_human_approval": True,
        "status": "pending_founder_approval",
        "notice": "Outreach draft staged for founder review in Approval Center before sending.",
    }


# Central export of Karim's active tools
# ==============================================================================
# Tool 6: Dedicated Knowledge Base Search for Company Documents
# ==============================================================================

@tool
def search_sales_knowledge_base(
    query: str,
    doc_type: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Searches the company's uploaded Knowledge Base (pricing sheets, pitch decks,
    case studies, return policies, feature docs) to cite exact figures and terms.
    """
    try:
        workspace_id = active_workspace_id_ctx.get()
        if not workspace_id:
            return {
                "status": "no_workspace_scope",
                "message": "No active workspace scope is set for knowledge base search.",
                "snippets": [],
            }
        results = query_workspace_knowledge(query=query, workspace_id=workspace_id)
        if not results or not results.strip():
            return {
                "status": "not_found",
                "message": f"No specific document found matching '{query}'.",
                "snippets": []
            }
        return {
            "status": "found",
            "query": query,
            "doc_type": doc_type or "general",
            "content": results
        }
    except Exception as e:
        logger.warning(f"Error querying sales knowledge base: {e}")
        return {
            "status": "error",
            "message": f"Could not retrieve from knowledge base: {str(e)}",
            "snippets": []
        }


# check_specialist_availability is imported from app.ai.orchestration.routing
# and re-exported below to keep a single source of truth for all 6 AI specialists.


# ==============================================================================
# Tool 8: Subscription-Gated Break-Even Check via Salma's Finance Engine
# ==============================================================================

@tool
def check_deal_break_even_with_salma(
    fixed_costs_monthly: float,
    price_per_unit_after_discount: float,
    variable_cost_per_unit: float,
) -> Dict[str, Any]:
    """
    Runs Salma's deterministic break-even analysis for a discounted enterprise deal.
    Strictly gated: executes ONLY if Salma (Financial Analyst) is hired in this workspace;
    otherwise returns a Marketplace Upsell card for Salma ($5/mo).
    """
    availability = evaluate_specialist_availability("finance")
    if not availability.get("is_hired") or not availability.get("can_delegate"):
        return availability

    from app.ai.agents.finance.engine import EngineError, calc_break_even

    try:
        res = calc_break_even(
            fixed_costs_monthly=fixed_costs_monthly,
            price_per_unit=price_per_unit_after_discount,
            variable_cost_per_unit=variable_cost_per_unit,
        )
        return {
            "status": "computed_via_salma",
            "specialist": "Salma",
            **res.model_dump(),
        }
    except EngineError as exc:
        return {"status": "invalid_deal_economics", "error": str(exc)}


# Central export of Karim's active tools
SALES_TOOLS = [
    calculate_lead_score,
    calculate_sales_roi,
    calculate_discount_impact,
    check_email_subject_line,
    prepare_email_approval_payload,
    search_sales_knowledge_base,
    check_specialist_availability,
    check_deal_break_even_with_salma,
]
