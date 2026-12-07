"""
Salma -> Notion
---------------
Lets the founder say "save this to Notion" / "احفظه في نوشن" in Salma's chat, like the
other agents' `write_to_notion` tool. Salma does not call tools, so the request is
detected here without an LLM, and her latest report in this conversation (the saved
Deliverable) is sent through the platform's existing Notion sync, the same one the
Deliverables page uses. The report is exported exactly as computed; nothing is regenerated.
"""

import logging
import re
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

_NOTION = re.compile(r"notion|نوشن|نوتion|نوتشن", re.IGNORECASE)
_SAVE_VERB = re.compile(
    r"\b(save|export|push|send|put|upload|sync|copy|write)\b|احفظ|إحفظ|احفظي|حفظ|صدّر|صدر|ابعت|ابعتي|انقل|ارفع|حط|حطي",
    re.IGNORECASE,
)
_SHORT_SAVE = re.compile(
    r"^\s*(please\s+)?(save|export)\s+(it|this|that|the report|this report|it please)?\s*[.!]?\s*$"
    r"|^\s*(احفظ|احفظي|احفظه|احفظيه|احفظها|احفظيها)\s*(التقرير|ده|دي|دا)?\s*[.!]?\s*$",
    re.IGNORECASE,
)
_HAS_DIGIT = re.compile(r"[0-9٠-٩]")


def is_save_request(text: str) -> bool:
    """True for "save/export ... Notion" requests (or a bare "save it"), never for new finance questions."""
    if not text or _HAS_DIGIT.search(text):
        return False
    if _NOTION.search(text) and _SAVE_VERB.search(text):
        return True
    return bool(_SHORT_SAVE.match(text))


_MESSAGES = {
    "no_report": {
        "en": "There's no financial report in this chat yet. Ask me for a runway, unit economics, "
              "break-even or forecast first, then I can save it to Notion.",
        "ar": "لسه مفيش تقرير مالي في الشات ده. اطلب مني الأول رن واي أو يونت إيكونوميكس أو نقطة التعادل "
              "أو توقعات، وبعدها أحفظه في نوشن.",
    },
    "saved": {
        "en": "Saved **{title}** to Notion: {url}",
        "ar": "حفظت **{title}** في نوشن: {url}",
    },
    "already": {
        "en": "**{title}** is already in Notion: {url}",
        "ar": "**{title}** محفوظ بالفعل في نوشن: {url}",
    },
    "not_configured": {
        "en": "Notion isn't connected for this workspace yet. Connect it from **Integrations**, then ask me again.",
        "ar": "نوشن مش متوصل بالـ workspace لسه. وصّله من **Integrations** وبعدها اطلب مني تاني.",
    },
    "failed": {
        "en": "I couldn't save the report to Notion: {note}",
        "ar": "معرفتش أحفظ التقرير في نوشن: {note}",
    },
}


async def save_latest_report_to_notion(
    workspace_id: str,
    conversation_id: str,
    language: str = "en",
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """
    Exports Salma's newest report in this conversation to Notion.
    Returns (reply, deliverable_link) where deliverable_link is {"title", "url"} on success.
    Never raises.
    """
    lang = "ar" if language == "ar" else "en"
    try:
        from beanie import PydanticObjectId

        from app.enums import DeliverableType
        from app.models import Deliverable
        from app.services.external_execution import ExternalExecutionService

        deliv = (
            await Deliverable.find(
                Deliverable.workspace_id == PydanticObjectId(str(workspace_id)),
                Deliverable.conversation_id == PydanticObjectId(str(conversation_id)),
                Deliverable.deliverable_type == DeliverableType.FINANCIAL_MODEL,
                Deliverable.is_deleted == False,  # noqa: E712 (Beanie query syntax)
            )
            .sort("-created_at")
            .first_or_none()
        )
        if not deliv:
            return _MESSAGES["no_report"][lang], None

        title = f"[{deliv.tracking_code}] {deliv.title}"
        if deliv.synced_external_url:
            return _MESSAGES["already"][lang].format(title=title, url=deliv.synced_external_url), {
                "title": title, "url": deliv.synced_external_url,
            }

        result = await ExternalExecutionService.sync_deliverable_to_notion(PydanticObjectId(str(workspace_id)), deliv)
        if result.get("synced"):
            deliv.synced_integration = "Notion"
            deliv.synced_external_url = result.get("url")
            await deliv.save()
            return _MESSAGES["saved"][lang].format(title=title, url=result.get("url") or ""), {
                "title": title, "url": result.get("url"),
            }
        if result.get("mode") == "not_configured":
            return _MESSAGES["not_configured"][lang], None
        return _MESSAGES["failed"][lang].format(note=result.get("note") or "unknown error"), None
    except Exception as exc:
        logger.warning("Salma Notion export failed: %s", exc, exc_info=True)
        return _MESSAGES["failed"][lang].format(note=str(exc)), None
