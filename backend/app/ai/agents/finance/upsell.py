"""
Finance Upsell / Hand-off Suggestions
-------------------------------------
After an analysis, Salma points the founder to the one teammate who can act on it:

    forecast / fundraising, or deck & investor words  -> Youssef (pitch)
    break-even                                         -> Karim (sales)
    unit economics with LTV:CAC below 3                -> Nora (marketing)
    market size, competitors, pricing research words   -> Tarek (research)

It uses the team's shared `evaluate_specialist_availability` (app.ai.orchestration.routing):
* specialist NOT hired -> a Marketplace card, same shape Nora/Tarek/Alex send (`marketplace_card`) + `reason`
* specialist hired     -> a follow-up suggestion to ask them instead (no card)

Only runs inside the platform, where the chat controller has set `active_hired_roles_ctx`.
In scripts and tests (no hired-roles context) it suggests nothing, so nothing is mis-sold.
At most one suggestion per answer, to avoid noise.
"""

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.agents.finance.schemas import FinancialAnalysis


logger = logging.getLogger(__name__)

_PITCH_WORDS = re.compile(r"\b(?:deck|pitch|investors?|vc|fundrais\w*|raise|seed|series\s+a)\b|مستثمر|عرض|تمويل|نجمع", re.I)
_RESEARCH_WORDS = re.compile(r"\b(?:market\s+size|tam|sam|som|competitors?|competition|pricing\s+research)\b|منافس|حجم\s+السوق", re.I)

_REASONS: Dict[str, Dict[str, str]] = {
    "pitch": {
        "en": "Youssef can turn these numbers into the Financials and Ask slides of your investor deck.",
        "ar": "يوسف يقدر يحوّل الأرقام دي لشرايح الـ Financials والـ Ask في عرض المستثمرين.",
    },
    "sales": {
        "en": "Karim can build the sales plan to reach your break-even volume each month.",
        "ar": "كريم يقدر يعمل خطة مبيعات توصلك لنقطة التعادل كل شهر.",
    },
    "marketing": {
        "en": "Nora can work on channels and campaigns to bring your customer acquisition cost down.",
        "ar": "نورا تقدر تشتغل على القنوات والحملات عشان تقلل تكلفة اكتساب العميل.",
    },
    "research": {
        "en": "Tarek can research market size, competitors and pricing to back these assumptions.",
        "ar": "طارق يقدر يبحث حجم السوق والمنافسين والأسعار عشان يدعم الافتراضات دي.",
    },
}

_ASK_HIRED: Dict[str, Dict[str, str]] = {
    "pitch": {"en": "Ask Youssef to put these numbers into your investor deck.", "ar": "اطلب من يوسف يحط الأرقام دي في عرض المستثمرين."},
    "sales": {"en": "Ask Karim for a sales plan to reach this break-even volume.", "ar": "اطلب من كريم خطة مبيعات توصلك لنقطة التعادل."},
    "marketing": {"en": "Ask Nora how to lower your customer acquisition cost.", "ar": "اسأل نورا إزاي نقلل تكلفة اكتساب العميل."},
    "research": {"en": "Ask Tarek to check these assumptions against the market.", "ar": "اطلب من طارق يراجع الافتراضات دي على السوق."},
}


def pick_specialist(task: Optional[str], analysis: Optional[FinancialAnalysis], user_message: str) -> Optional[str]:
    """The single most useful teammate for this answer, or None."""
    text = user_message or ""
    if _RESEARCH_WORDS.search(text):
        return "research"
    if task == "forecast" or _PITCH_WORDS.search(text):
        return "pitch"
    if task == "break_even" and analysis is not None and analysis.break_even is not None:
        return "sales"
    if task == "unit_economics" and analysis is not None and (analysis.unit_economics or analysis.order_economics):
        ratio = (analysis.unit_economics or analysis.order_economics).ltv_to_cac
        if ratio is not None and ratio < 3:
            return "marketing"
    return None


def suggest_specialist(
    task: Optional[str],
    analysis: Optional[FinancialAnalysis],
    user_message: str,
    language: str = "en",
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Returns (marketplace_upsells, extra_follow_ups).
    Never raises: a routing problem must not break Salma's answer.
    """
    role = pick_specialist(task, analysis, user_message)
    if role is None:
        return [], []
    lang = "ar" if language == "ar" else "en"
    try:
        from app.ai.orchestration.routing import active_hired_roles_ctx, evaluate_specialist_availability

        if active_hired_roles_ctx.get() is None:  # outside the platform: unknown team, suggest nothing
            return [], []
        result = evaluate_specialist_availability(role)
    except Exception:
        logger.debug("Specialist availability check unavailable; skipping upsell.", exc_info=True)
        return [], []

    if result.get("is_hired"):
        return [], [_ASK_HIRED[role][lang]]
    card = result.get("marketplace_card")
    if result.get("action") != "marketplace_upsell" or not isinstance(card, dict):
        return [], []
    return [{**card, "specialist_role": role, "reason": _REASONS[role][lang]}], []
