"""
Routing Logic, Specialist Registry & Marketplace Upsell Guard
-------------------------------------------------------------
Centralized registry of the 6 official Mowuzzuf.ai AI employees and shared
subscription/hired-role availability guard (`check_specialist_availability`).

Reused across:
- Alex (AI Cofounder & Supervisor Orchestrator)
- Karim (Sales Specialist)
- Nora (Marketing), Tarek (Research), Salma (Finance), Youssef (Pitch)
"""

from contextvars import ContextVar
from typing import Any, Dict, List, Optional, Set
from langchain_core.tools import tool

# Populated per-request by ChatController with active HiredAgent.category values
active_hired_roles_ctx: ContextVar[Optional[Set[str]]] = ContextVar(
    "active_hired_roles_ctx", default=None
)

# Canonical 6 Mowuzzuf.ai team members matching seed_catalog.py
OFFICIAL_MARKETPLACE_AGENTS: Dict[str, Dict[str, Any]] = {
    "orchestrator": {
        "name": "Alex",
        "role": "AI Cofounder & Orchestrator",
        "category": "cofounder_orchestrator",
        "rate": "Core Platform ($0/month)",
        "avatar_seed": "AlexCofounder",
        "capabilities": [
            "Company-wide Coordination",
            "Cross-functional Memory",
            "Strategic Alignment",
            "Task Delegation",
        ],
    },
    "sales": {
        "name": "Karim",
        "role": "Sales Specialist",
        "category": "sales_specialist",
        "rate": "$5/month",
        "avatar_seed": "KarimSales",
        "capabilities": [
            "B2B Sales Playbooks",
            "Lead Qualification (BANT)",
            "Objection Handling & ROI",
            "Outreach Email Approvals (HITL)",
        ],
    },
    "marketing": {
        "name": "Nora",
        "role": "Marketing Specialist",
        "category": "marketing_specialist",
        "rate": "$5/month",
        "avatar_seed": "NoraMarketing",
        "capabilities": [
            "GTM Strategy",
            "Content Calendars",
            "Social Media Campaigns",
            "Lead Magnet Copy",
        ],
    },
    "research": {
        "name": "Tarek",
        "role": "Market & Customer Researcher",
        "category": "market_customer_researcher",
        "rate": "$5/month",
        "avatar_seed": "TarekResearch",
        "capabilities": [
            "Market Sizing (TAM/SAM/SOM)",
            "Competitor Benchmarking",
            "Granular ICPs & Personas",
            "Customer Interviews",
        ],
    },
    "finance": {
        "name": "Salma",
        "role": "Financial Analyst",
        "category": "financial_analyst",
        "rate": "$5/month",
        "avatar_seed": "SalmaFinance",
        "capabilities": [
            "Unit Economics (CAC/LTV)",
            "Cash Flow & Runway Modeling",
            "Pricing Sensitivity Analysis",
            "Burn Rate Projections",
        ],
    },
    "pitch": {
        "name": "Youssef",
        "role": "Pitch Advisor",
        "category": "pitch_advisor",
        "rate": "$5/month",
        "avatar_seed": "YoussefPitch",
        "capabilities": [
            "Pitch Deck Generation",
            "Deck Audits",
            "Investor Q&A Simulation",
            "Storyline & Narrative",
        ],
    },
}

_ROLE_ALIASES: Dict[str, List[str]] = {
    "sales": ["sales", "karim", "كريم", "مبيعات", "بيع", "عملاء محتملين", "b2b", "outreach", "closing", "objection"],
    "marketing": ["marketing", "nora", "نورا", "تسويق", "إعلان", "اعلان", "حملة", "محتوى", "content", "gtm", "social"],
    "research": ["research", "tarek", "طارق", "سوق", "بحث", "منافس", "منافسين", "competitor", "tam", "sam", "icp"],
    "finance": ["finance", "financial", "salma", "سلمى", "مالي", "مالية", "أرقام", "محاسب", "ارباح", "تكاليف", "cac", "ltv", "runway"],
    "pitch": ["pitch", "youssef", "يوسف", "عرض", "مستثمر", "مستثمرين", "deck", "investor", "fundraising"],
    "orchestrator": ["orchestrator", "cofounder", "alex", "أليكس", "اليكس", "مدير", "شريك"],
}


def resolve_specialist_key(requested_specialist_role: str) -> Optional[str]:
    """Resolves a role name, person name, or Arabic/English keyword into a canonical agent key."""
    role_lower = (requested_specialist_role or "").strip().lower()
    if not role_lower:
        return None

    for key in OFFICIAL_MARKETPLACE_AGENTS:
        if key in role_lower:
            return key

    for key, terms in _ROLE_ALIASES.items():
        if any(term in role_lower for term in terms):
            return key

    return None


def evaluate_specialist_availability(
    requested_specialist_role: str,
    active_roles_override: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Evaluates whether a requested specialist is hired in the active workspace.
    Returns handoff authorization if hired, or a structured marketplace_upsell payload if not.
    """
    matched_key = resolve_specialist_key(requested_specialist_role)
    if not matched_key:
        return {
            "is_hired": False,
            "can_delegate": False,
            "message": f"No autonomous specialist found for '{requested_specialist_role}' in the Marketplace.",
        }

    spec = OFFICIAL_MARKETPLACE_AGENTS[matched_key]

    if matched_key == "orchestrator":
        return {
            "is_hired": True,
            "can_delegate": True,
            "specialist_key": matched_key,
            "specialist": spec,
            "action": "delegate_to_orchestrator",
            "message": "Alex is available to coordinate across the team.",
        }

    active_roles = active_roles_override if active_roles_override is not None else active_hired_roles_ctx.get()
    if active_roles is not None and spec["category"] in active_roles:
        return {
            "is_hired": True,
            "can_delegate": True,
            "specialist_key": matched_key,
            "specialist": spec,
            "action": "handoff_allowed",
            "message": (
                f"{spec['name']} ({spec['role']}) is currently active in this workspace. "
                "You can collaborate or delegate this subtask directly."
            ),
        }

    return {
        "is_hired": False,
        "can_delegate": False,
        "specialist_key": matched_key,
        "specialist": spec,
        "action": "marketplace_upsell",
        "upsell_pitch": (
            f"{spec['name']} ({spec['role']}) is the dedicated specialist for this domain on our team. "
            f"You can hire them from the Marketplace for {spec['rate']} to deliver expert output immediately."
        ),
        "marketplace_card": {
            "agent_name": spec["name"],
            "title": spec["role"],
            "role": spec["role"],
            "category": spec["category"],
            "price": spec["rate"],
            "cta": f"Hire {spec['name']} from Marketplace",
        },
    }


@tool
def check_specialist_availability(requested_specialist_role: str) -> Dict[str, Any]:
    """
    Checks whether another specialist from the 6 Mowuzzuf.ai team members
    (Karim/Sales, Nora/Marketing, Tarek/Research, Salma/Finance, Youssef/Pitch, Alex/Cofounder)
    is currently hired in this company's workspace before attempting cross-agent work.
    If unhired, returns a structured Marketplace upsell recommendation card.
    """
    return evaluate_specialist_availability(requested_specialist_role)
