"""
Pitch Agent
-----------
Youssef's request pipeline:
1. Detect the pitch task (deck, review, qna, or conversational chat) in English or Arabic.
2. Bind workspace tenant context (`active_workspace_id_ctx`) and retrieve workspace-scoped
   plus global agent context via RAG.
3. Extract verified financial inputs (`_extract_financial_snapshot`) and run Salma's
   deterministic finance calculators (`calc_runway`, `calc_unit_economics`) when numeric
   inputs are present, plus execute a bounded tool-calling loop (`bind_tools`) for live
   market research (`web_search`), structured workspace data, and pitch rubrics.
4. Generate conversational advice (with specialist upsell checks) or validate
   structured deliverables (with conversation history & Langfuse callbacks), supporting
   both batch (`run_pitch_agent`) and real-time SSE streaming (`stream_pitch_agent`).
5. Map results to a `DeliverableDraft` or LangGraph state update (`pitch_node`).
"""

import asyncio
import importlib
import inspect
import json
import logging
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping, Sequence
from typing import Any, Literal

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app.ai.agents.pitch.config import pitch_agent_config
from app.ai.agents.pitch.prompts import (
    PitchTask,
    PITCH_SYSTEM_PROMPT,
    get_pitch_task_prompt,
)
from app.ai.agents.pitch.schemas import (
    PitchDeckDeliverable,
    PitchScoreReport,
    VCQnADeliverable,
)
from app.ai.agents.pitch.tools import (
    pitch_score_rubric_tool,
    score_pitch_text,
    slide_outline_formatter_tool,
)
from app.ai.llm_factory import get_llm
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType


logger = logging.getLogger(__name__)

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")


class _PitchIntent(BaseModel):
    """Structured result for lightweight pitch-task classification."""

    task: Literal["deck", "review", "qna", "chat"] = Field(
        ...,
        description="The single best task label for the user's pitch request.",
    )


_PITCH_OUTPUT_SCHEMAS: dict[PitchTask, type[BaseModel]] = {
    "deck": PitchDeckDeliverable,
    "review": PitchScoreReport,
    "qna": VCQnADeliverable,
}


def _is_arabic(text: str) -> bool:
    """Returns True when the input text contains Arabic script."""
    return bool(_ARABIC_CHAR_RE.search(text or ""))


def _pitch_error_fallback_reply(user_request: str) -> str:
    """Returns a polite localized fallback message when LLM generation fails."""
    if _is_arabic(user_request):
        return (
            "عذراً، حدثت مشكلة مؤقتة أثناء معالجة طلبك. "
            "يرجى المحاولة مرة أخرى بعد لحظات."
        )
    return (
        "Sorry, a temporary issue occurred while processing your pitch request. "
        "Please try again shortly."
    )


def _set_active_workspace_ctx(workspace_id: str) -> tuple[Any | None, Any | None]:
    """Sets `active_workspace_id_ctx` safely if available in the tools package."""
    for module_name in ("app.ai.tools.rag_tool", "app.ai.tools"):
        try:
            module = importlib.import_module(module_name)
            ctx_var = getattr(module, "active_workspace_id_ctx", None)
            if ctx_var is not None and hasattr(ctx_var, "set"):
                token = ctx_var.set(workspace_id)
                return ctx_var, token
        except Exception:
            continue
    return None, None


def _reset_context_var(ctx_var: Any | None, token: Any | None) -> None:
    """Resets a ContextVar token safely without raising cleanup errors."""
    if ctx_var is not None and token is not None:
        try:
            ctx_var.reset(token)
        except Exception:
            logger.debug("Could not reset ContextVar token.", exc_info=True)


def _fallback_pitch_intent(user_request: str) -> PitchTask:
    """Classifies a request with English & Arabic keywords when LLM classification is unavailable."""
    request_lower = user_request.lower()

    review_keywords = (
        "review",
        "critique",
        "score",
        "evaluate",
        "feedback",
        "improve",
        "assess",
        "قيم العرض",
        "تقييم العرض",
        "مراجعة العرض",
        "راجع العرض",
        "نقد العرض",
        "تحليل العرض",
        "قيم البيتش",
        "تقييم",
    )
    qna_keywords = (
        "q&a",
        "qna",
        "questions",
        "practice",
        "mock interview",
        "investor meeting",
        "answer investors",
        "أسئلة مستثمرين",
        "أسئلة المستثمرين",
        "اسئلة مستثمرين",
        "اسئلة المستثمرين",
        "مقابلة مستثمر",
        "مقابلة مستثمرين",
        "تدريب أسئلة",
        "محاكاة مستثمر",
        "سؤال وجواب",
    )
    deck_keywords = (
        "deck",
        "pitch presentation",
        "pitch slides",
        "slides",
        "create a pitch",
        "build a pitch",
        "fundraising presentation",
        "modify slide",
        "edit slide",
        "change slide",
        "عرض استثماري",
        "بيتش ديك",
        "شرائح",
        "سلايدات",
        "عدل الشريحة",
        "تعديل شريحة",
        "أنشئ عرض",
        "انشئ عرض",
        "اعمل عرض",
        "بناء عرض",
        "عرض تقديمي للمستثمرين",
    )

    if any(keyword in request_lower for keyword in review_keywords):
        return "review"
    if any(keyword in request_lower for keyword in qna_keywords):
        return "qna"
    if any(keyword in request_lower for keyword in deck_keywords):
        return "deck"

    return "chat"


def _get_observability_callbacks(
    *,
    session_id: str,
    trace_name: str,
    tags: list[str],
) -> list[Any]:
    """Loads Langfuse callbacks without making observability a hard dependency."""
    module_candidates = (
        "app.ai.observability",
        "app.ai.observability_service",
        "app.ai.services.observability",
        "app.services.observability",
        "app.services.observability_service",
    )

    for module_name in module_candidates:
        try:
            module = importlib.import_module(module_name)
            service = getattr(module, "ObservabilityService", None)
            if service is None:
                continue

            callbacks = service.get_langfuse_callbacks(
                session_id=session_id,
                trace_name=trace_name,
                tags=tags,
            )
            return callbacks or []
        except Exception:
            logger.debug(
                "Could not load observability callbacks from %s.",
                module_name,
                exc_info=True,
            )

    return []


def _make_invoke_config(
    *,
    workspace_id: str,
    callbacks: list[Any] | None,
) -> dict[str, Any]:
    """Creates an invocation config using supplied or automatically loaded callbacks."""
    if callbacks is not None:
        return {"callbacks": callbacks}

    try:
        resolved_callbacks = _get_observability_callbacks(
            session_id=workspace_id,
            trace_name="youssef_pitch_agent",
            tags=["pitch"],
        )
    except Exception:
        logger.warning("Could not initialize Langfuse callbacks.", exc_info=True)
        resolved_callbacks = []

    return {"callbacks": resolved_callbacks}


async def _detect_pitch_intent(
    user_request: str,
    *,
    invoke_config: dict[str, Any],
    conversation_history: Sequence[BaseMessage] | None = None,
) -> PitchTask:
    """Uses a small structured LLM call (supporting English & Arabic) with keyword fallback."""
    try:
        classifier = get_llm(
            provider=pitch_agent_config.provider,
            model_name=pitch_agent_config.model_name,
            temperature=0.0,
            max_tokens=128,
            with_fallback=False,
        ).with_structured_output(_PitchIntent)

        history_snippet = ""
        if conversation_history:
            recent = list(conversation_history)[-4:]
            formatted_turns = []
            for msg in recent:
                role = "Founder" if isinstance(msg, HumanMessage) else "Advisor"
                text = _response_content(msg).strip()
                if text:
                    formatted_turns.append(f"{role}: {text[:240]}")
            if formatted_turns:
                history_snippet = (
                    "\n\nRecent conversation context:\n"
                    + "\n".join(formatted_turns)
                )

        classifier_input = f"{user_request}{history_snippet}"

        result = await classifier.ainvoke(
            [
                (
                    "system",
                    "Classify the founder's request (in English or Arabic) as "
                    "exactly one of 'deck', 'review', 'qna', or 'chat'. "
                    "Choose 'review' for pitch critique, auditing, or scoring "
                    "(e.g., 'قيم العرض', 'مراجعة العرض'); 'qna' for investor "
                    "question practice or mock VC interviews (e.g., 'أسئلة مستثمرين', "
                    "'مقابلة مستثمر'); 'deck' for creating or editing pitch slides "
                    "(e.g., 'عرض استثماري', 'بيتش ديك', 'شرائح', 'عدل الشريحة'); "
                    "and 'chat' for greetings, out-of-scope specialist questions, "
                    "or general conversational investor advice. Return only the "
                    "structured classification.",
                ),
                ("human", classifier_input),
            ],
            config=invoke_config,
        )

        if isinstance(result, _PitchIntent):
            return result.task
        if isinstance(result, Mapping):
            return _PitchIntent.model_validate(result).task

        logger.warning("Pitch intent classifier returned an unexpected result.")
    except Exception:
        logger.warning(
            "Pitch intent classification failed; using keyword fallback.",
            exc_info=True,
        )

    return _fallback_pitch_intent(user_request)


def _get_default_rag_retriever() -> Any | None:
    """Loads the shared RAG tool if the application has made it available."""
    try:
        rag_module = importlib.import_module("app.ai.tools.rag_tool")
    except Exception:
        logger.warning("Shared RAG module is unavailable.", exc_info=True)
        return None

    for attribute_name in ("rag_tool", "retrieve_workspace_context"):
        retriever = getattr(rag_module, attribute_name, None)
        if retriever is not None:
            return retriever

    logger.warning(
        "No supported RAG retriever was found in app.ai.tools.rag_tool."
    )
    return None


async def _invoke_rag_retriever(
    retriever: Any,
    *,
    query: str,
    workspace_id: str,
    top_k: int,
    invoke_config: dict[str, Any],
) -> Any:
    """
    Invokes a retriever with an explicit workspace scope.

    The workspace identifier is always included. For callable retrievers, only
    keyword arguments accepted by the callable are passed. The runnable payload
    includes both "top_k" and "limit" for retrievers that use either parameter.
    """
    payload = {
        "query": query,
        "workspace_id": workspace_id,
        "top_k": top_k,
        "limit": top_k,
    }

    ainvoke = getattr(retriever, "ainvoke", None)
    if callable(ainvoke):
        return await ainvoke(payload, config=invoke_config)

    if not callable(retriever):
        raise TypeError("The configured RAG retriever is not callable.")

    try:
        signature = inspect.signature(retriever)
        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        )
        if accepts_kwargs:
            call_kwargs = payload
        else:
            call_kwargs = {
                name: value
                for name, value in payload.items()
                if name in signature.parameters
            }
    except (TypeError, ValueError):
        call_kwargs = {
            "query": query,
            "workspace_id": workspace_id,
            "top_k": top_k,
        }

    result = await asyncio.to_thread(retriever, **call_kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


_RAG_EMPTY_OR_ERROR_PREFIXES = (
    "no documents have been uploaded for this brand workspace yet.",
    "error retrieving brand knowledge documents:",
)


def _format_rag_result(result: Any, workspace_id: str) -> str:
    """Converts common RAG result shapes into context text."""
    if result is None:
        return ""

    if isinstance(result, str):
        cleaned = result.strip()
        if cleaned.lower().startswith(_RAG_EMPTY_OR_ERROR_PREFIXES):
            return ""
        return cleaned

    if isinstance(result, Mapping):
        documents = result.get("documents") or result.get("chunks")
        if documents is not None:
            result = documents
        elif "content" in result or "page_content" in result:
            result = [result]
        else:
            return str(result).strip()

    if not isinstance(result, (list, tuple)):
        result = [result]

    chunks: list[str] = []
    for item in result:
        if isinstance(item, str):
            text = item.strip()
            if text and not text.lower().startswith(_RAG_EMPTY_OR_ERROR_PREFIXES):
                chunks.append(text)
            continue

        if isinstance(item, Mapping):
            metadata = item.get("metadata", {}) or {}
            text = item.get("page_content") or item.get("content") or ""
        else:
            metadata = getattr(item, "metadata", {}) or {}
            text = getattr(item, "page_content", "") or getattr(item, "content", "")

        if not isinstance(metadata, Mapping):
            metadata = {}

        result_workspace_id = metadata.get("workspace_id")
        if result_workspace_id is not None:
            result_workspace_id = str(result_workspace_id)
            is_matching_workspace = result_workspace_id == workspace_id
            is_global_agent_context = result_workspace_id.startswith(
                "global_agent_"
            )

            if not (is_matching_workspace or is_global_agent_context):
                logger.warning(
                    "Discarding a RAG result whose workspace metadata does not match."
                )
                continue

        text = str(text).strip()
        if text:
            chunks.append(text)

    return "\n\n".join(chunks)


async def _retrieve_workspace_context(
    *,
    query: str,
    workspace_id: str,
    top_k: int,
    rag_retriever: Any | None,
    invoke_config: dict[str, Any],
) -> str:
    """Retrieves RAG context without allowing retrieval failures to stop the run."""
    retriever = rag_retriever or _get_default_rag_retriever()
    if retriever is None:
        return ""

    ctx_var = None
    ctx_token = None
    catalog_id = (
        getattr(pitch_agent_config, "catalog_id", None)
        or getattr(pitch_agent_config, "agent_id", None)
        or "pitch"
    )
    try:
        rag_module = importlib.import_module("app.ai.tools.rag_tool")
        ctx_var = getattr(rag_module, "active_agent_catalog_id_ctx", None)
        if ctx_var is not None and ctx_var.get() is None and catalog_id:
            ctx_token = ctx_var.set(str(catalog_id))
    except Exception:
        ctx_var = None

    try:
        result = await _invoke_rag_retriever(
            retriever,
            query=query,
            workspace_id=workspace_id,
            top_k=top_k,
            invoke_config=invoke_config,
        )
        return _format_rag_result(result, workspace_id)
    except Exception:
        logger.warning(
            "Workspace-scoped RAG retrieval failed for workspace %s.",
            workspace_id,
            exc_info=True,
        )
        return ""
    finally:
        _reset_context_var(ctx_var, ctx_token)


def _format_review_markdown(result: PitchScoreReport) -> str:
    """Renders a validated pitch review as readable Markdown."""
    lines = [
        f"# {result.title}",
        "",
        f"**Overall score:** {result.overall_score}/10",
        f"**Investor verdict:** {result.investor_verdict}",
        "",
        "## Score breakdown",
    ]
    lines.extend(
        f"- **{dimension.replace('_', ' ').title()}:** {score}/10"
        for dimension, score in result.breakdown.items()
    )

    lines.extend(["", "## Strengths"])
    lines.extend(f"- {strength}" for strength in result.strengths)

    lines.extend(["", "## Gaps"])
    lines.extend(f"- {gap}" for gap in result.gaps)

    if result.priority_fixes:
        lines.extend(["", "## Priority fixes"])
        lines.extend(
            f"{index}. {fix}"
            for index, fix in enumerate(result.priority_fixes, start=1)
        )

    if result.revised_narrative:
        lines.extend(["", "## Revised narrative", result.revised_narrative])

    return "\n".join(lines)


def _format_qna_markdown(result: VCQnADeliverable) -> str:
    """Renders a validated investor Q&A session as readable Markdown."""
    lines = [
        f"# {result.title}",
        "",
        f"**Simulated investor:** {result.investor_persona}",
        "",
    ]

    for index, pair in enumerate(result.questions_and_answers, start=1):
        lines.extend(
            [
                f"## {index}. {pair.question}",
                f"**Difficulty:** {pair.difficulty} · **Category:** {pair.category}",
                "",
                pair.answer,
                "",
            ]
        )

    lines.extend(
        [
            "## Coaching notes",
            result.coaching_notes,
            "",
            f"**Tough questions:** {result.tough_question_count}",
        ]
    )
    if result.readiness_score is not None:
        lines.append(f"**Readiness score:** {result.readiness_score}/10")

    return "\n".join(lines)


def _build_deliverable(
    task: PitchTask,
    result: BaseModel,
) -> DeliverableDraft:
    """Maps validated task output into the shared deliverable schema."""
    if task == "deck":
        deck = PitchDeckDeliverable.model_validate(result)
        content = deck.full_narrative_markdown.strip()
        summary = deck.tagline.strip()
        title = deck.title
    elif task == "review":
        review = PitchScoreReport.model_validate(result)
        content = _format_review_markdown(review)
        summary = (
            f"Pitch review score: {review.overall_score}/10; "
            f"investor verdict: {review.investor_verdict}."
        )
        title = review.title
    elif task == "qna":
        qna = VCQnADeliverable.model_validate(result)
        content = _format_qna_markdown(qna)
        summary = (
            f"Prepared {len(qna.questions_and_answers)} investor practice "
            f"questions; {qna.tough_question_count} classified as hard."
        )
        title = qna.title
    else:
        raise ValueError(f"Task {task!r} does not produce a structured deliverable.")

    return DeliverableDraft(
        title=title,
        deliverable_type=DeliverableType.PITCH_DECK.value,
        content=content,
        summary=summary,
        metadata={
            "task": task,
            "structured_output": result.model_dump(),
        },
    )


_SPECIALIST_KEYWORDS = (
    # English cross-domain keywords
    "cac",
    "customer acquisition cost",
    "burn rate",
    "financial model",
    "financial modeling",
    "financial forecast",
    "cash runway",
    "gtm",
    "go-to-market",
    "marketing",
    "cold outreach",
    "outreach sequence",
    "sales prospecting",
    # Arabic cross-domain keywords
    "تسويق",
    "مبيعات",
    "تمويل",
    "تكلفة العميل",
    "تكلفة الاستحواذ",
    "نموذج مالي",
    "حرق الكاش",
    "معدل الحرق",
    "خطة تسويق",
    "استراتيجية مبيعات",
    "توقعات مالية",
    "دراسة سوق",
    "بحث سوق",
    "حملة تسويقية",
)


def _asks_for_specialist(user_request: str) -> bool:
    """Checks whether a request in English or Arabic likely belongs to another specialist."""
    request_lower = user_request.lower()
    return any(keyword in request_lower for keyword in _SPECIALIST_KEYWORDS)


def _specialist_tool_input(specialist_tool: Any, user_request: str) -> dict[str, Any]:
    """Builds an input mapping compatible with common specialist tool schemas."""
    candidate_names = ("query", "user_request", "question", "input")

    args_schema = getattr(specialist_tool, "args_schema", None)
    if args_schema is not None:
        fields = getattr(args_schema, "model_fields", None)
        if fields is None:
            fields = getattr(args_schema, "__fields__", None)
        if isinstance(fields, Mapping):
            for name in candidate_names:
                if name in fields:
                    return {name: user_request}

    signature_target = getattr(specialist_tool, "func", None)
    if signature_target is None:
        signature_target = specialist_tool

    try:
        signature = inspect.signature(signature_target)
        for name in candidate_names:
            if name in signature.parameters:
                return {name: user_request}

        if any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        ):
            return {"query": user_request}
    except (TypeError, ValueError):
        pass

    return {"query": user_request}


def _extract_marketplace_card(result: Any) -> dict[str, Any] | None:
    """Extracts a marketplace upsell payload from common tool result shapes."""
    if isinstance(result, BaseMessage):
        result = result.content

    if isinstance(result, str):
        try:
            result = json.loads(result)
        except (TypeError, json.JSONDecodeError):
            return None

    if isinstance(result, Mapping):
        for key in ("marketplace_upsell", "marketplace_card"):
            card = result.get(key)
            if isinstance(card, Mapping):
                return dict(card)

        data = result.get("data")
        if isinstance(data, Mapping):
            for key in ("marketplace_upsell", "marketplace_card"):
                card = data.get(key)
                if isinstance(card, Mapping):
                    return dict(card)

    return None


def _resolve_specialist_tool() -> Any | None:
    """Finds check_specialist_availability across shared tools and supervisor modules."""
    module_candidates = (
        "app.ai.tools",
        "app.ai.orchestration.supervisor",
    )
    for module_name in module_candidates:
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue

        direct = getattr(module, "check_specialist_availability", None)
        if direct is not None:
            return direct

        for list_name in ("SPECIALIST_SHARED_TOOLS", "ALEX_SUPERVISOR_TOOLS"):
            tool_list = getattr(module, list_name, None) or ()
            for tool_item in tool_list:
                if getattr(tool_item, "name", None) == "check_specialist_availability":
                    return tool_item

    return None


async def _check_specialist_availability(
    user_request: str,
    *,
    invoke_config: dict[str, Any],
) -> dict[str, Any] | None:
    """Runs the shared specialist availability tool for likely cross-domain asks."""
    if not _asks_for_specialist(user_request):
        return None

    try:
        specialist_tool = _resolve_specialist_tool()
        if specialist_tool is None:
            return None

        tool_input = _specialist_tool_input(specialist_tool, user_request)
        ainvoke = getattr(specialist_tool, "ainvoke", None)

        if callable(ainvoke):
            result = await ainvoke(tool_input, config=invoke_config)
        elif callable(specialist_tool):
            if inspect.iscoroutinefunction(specialist_tool):
                result = await specialist_tool(**tool_input)
            else:
                result = await asyncio.to_thread(
                    specialist_tool,
                    **tool_input,
                )
                if inspect.isawaitable(result):
                    result = await result
        else:
            return None

        return _extract_marketplace_card(result)
    except Exception:
        logger.warning(
            "Specialist availability check failed.",
            exc_info=True,
        )
        return None


# ==============================================================================
# Deterministic Finance Integration (Salma's Engine) & Bound Tools
# ==============================================================================

# Number parsing is shared with Salma (app.ai.agents.finance.guardrails) so both agents read
# the same figures from the same text: k / M / bn, English and Arabic thousand/million words,
# and Arabic-Indic digits. Falls back to the original local pattern if Salma's module is absent.
try:
    from app.ai.agents.finance.guardrails import (
        UNSIGNED_AMOUNT_PATTERN as _SHARED_AMOUNT_PATTERN,
        normalize_digits as _shared_normalize_digits,
        parse_amount as _shared_parse_amount,
    )
except Exception:  # pragma: no cover - finance package not installed
    _SHARED_AMOUNT_PATTERN = None
    _shared_normalize_digits = None
    _shared_parse_amount = None

_CURRENCY_NUMBER = (
    r"(?:\$|£|€|egp|usd|sar|aed|ج\.?م\.?|جنيه)?\s*" + _SHARED_AMOUNT_PATTERN
    if _SHARED_AMOUNT_PATTERN
    else r"\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)(?:\s*(k|m|million|thousand)\b)?"
)

_MARKET_CONTEXT_EXCLUSION_RE = re.compile(
    r"\b(?:tam|sam|som|total\s+addressable\s+market|serviceable\s+(?:available|obtainable)\s+market|market\s+size)\b",
    re.IGNORECASE,
)

_CASH_BALANCE_RE = re.compile(
    rf"(?:"
    rf"\bcash\s+(?:balance|on\s+hand|reserves|available|in\s+(?:the\s+)?bank)\b"
    rf"|\bbank\s+balance\b"
    rf"|\bcash(?!\s*(?:burn|flow|outflow|spend|expenses?|costs?|balance|on|reserves|available|in)\b)"
    rf"|رصيد\s+الكاش|النقدية\s+المتاحة|السيولة\s+النقدية"
    rf")(?:\s+(?:is|are|of|at|stands\s+at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)

_BURN_RATE_RE = re.compile(
    rf"\b(?:monthly\s+(?:burn(?:\s+rate)?|expenses?|spend|costs?)|burn(?:\s+rate)?|net\s+burn|operating\s+(?:expenses?|costs?)|expenses?|spend|costs?|معدل\s+الحرق|حرق\s+شهري|المصروفات\s+الشهرية)\b(?:\s+(?:is|are|of|at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)
_MONTHLY_REVENUE_RE = re.compile(
    rf"\b(?:mrr|monthly\s+(?:recurring\s+)?revenue|revenue|الإيرادات\s+الشهرية)\b(?:\s+(?:is|are|of|at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)
_CAC_RE = re.compile(
    rf"\b(?:cac|customer\s+acquisition\s+cost|تكلفة\s+العميل|تكلفة\s+الاستحواذ)\b(?:\s+(?:is|are|of|at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)
_LTV_RE = re.compile(
    rf"\b(?:ltv|lifetime\s+value|القيمة\s+الدائمة\s+للعميل)\b(?:\s+(?:is|are|of|at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)
_ARPU_RE = re.compile(
    rf"\b(?:arpu|average\s+revenue\s+per\s+user|متوسط\s+العائد\s+لكل\s+مستخدم)\b(?:\s+(?:is|are|of|at))?\s*[:=\-]?\s*{_CURRENCY_NUMBER}",
    re.IGNORECASE,
)


def _extract_labeled_amount(
    pattern: re.Pattern[str],
    text: str,
) -> float | None:
    """Finds the first labeled financial figure not directly modified by TAM/SAM/SOM terms."""
    for match in pattern.finditer(text):
        prefix_part = match.group(0).split(":")[0].split("=")[0]
        if _MARKET_CONTEXT_EXCLUSION_RE.search(prefix_part):
            continue
        if _shared_parse_amount is not None:
            try:
                return _shared_parse_amount(match.group(1), match.group(2) or "")
            except ValueError:
                continue
        raw_num = match.group(1).replace(",", "")
        suffix = (match.group(2) or "").lower()
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if suffix in {"k", "thousand"}:
            val *= 1_000.0
        elif suffix in {"m", "million"}:
            val *= 1_000_000.0
        return val
    return None



def _extract_financial_snapshot(combined_text: str) -> dict[str, float]:
    """
    Extracts strictly labeled financial metrics (`cash_balance`, `monthly_expenses`,
    `monthly_revenue`, `cac`, `ltv`, `arpu`) while ignoring TAM/SAM/SOM market figures.
    """
    if not combined_text or not combined_text.strip():
        return {}
    if _shared_normalize_digits is not None:
        combined_text = _shared_normalize_digits(combined_text)

    snapshot: dict[str, float] = {}

    cash_val = _extract_labeled_amount(_CASH_BALANCE_RE, combined_text)
    if cash_val is not None:
        snapshot["cash_balance"] = cash_val

    burn_val = _extract_labeled_amount(_BURN_RATE_RE, combined_text)
    if burn_val is not None:
        snapshot["monthly_expenses"] = burn_val

    mrr_val = _extract_labeled_amount(_MONTHLY_REVENUE_RE, combined_text)
    if mrr_val is not None:
        snapshot["monthly_revenue"] = mrr_val

    cac_val = _extract_labeled_amount(_CAC_RE, combined_text)
    if cac_val is not None:
        snapshot["cac"] = cac_val

    ltv_val = _extract_labeled_amount(_LTV_RE, combined_text)
    if ltv_val is not None:
        snapshot["ltv"] = ltv_val

    arpu_val = _extract_labeled_amount(_ARPU_RE, combined_text)
    if arpu_val is not None:
        snapshot["arpu"] = arpu_val

    return snapshot


def _invoke_finance_engine_fn(fn: Callable[..., Any], kwargs: dict[str, Any]) -> Any:
    """Calls a Salma finance engine function passing only accepted keyword args."""
    sig = inspect.signature(fn)
    accepts_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )
    filtered = (
        kwargs
        if accepts_kwargs
        else {k: v for k, v in kwargs.items() if k in sig.parameters}
    )
    return fn(**filtered)


def _compute_deterministic_finance_notes(combined_text: str) -> str:
    """
    Extracts explicit numeric runway / unit-economics inputs from context and
    computes verified metrics via Salma's deterministic engine (`calc_runway`,
    `calc_unit_economics`) for the Financials slide or investor Q&A.
    """
    snapshot = _extract_financial_snapshot(combined_text)
    if not snapshot:
        return ""

    cash_val = snapshot.get("cash_balance")
    burn_val = snapshot.get("monthly_expenses")
    mrr_val = snapshot.get("monthly_revenue", 0.0)
    cac_val = snapshot.get("cac")
    ltv_val = snapshot.get("ltv")
    arpu_val = snapshot.get("arpu")

    if cash_val is None and cac_val is None:
        return ""

    try:
        engine_module = importlib.import_module("app.ai.agents.finance.engine")
    except Exception:
        return ""

    notes: list[str] = []

    if cash_val is not None and burn_val is not None and burn_val > 0:
        calc_runway_fn = getattr(engine_module, "calc_runway", None)
        if callable(calc_runway_fn):
            try:
                runway_res = _invoke_finance_engine_fn(
                    calc_runway_fn,
                    {
                        "cash_balance": cash_val,
                        "monthly_burn": burn_val,
                        "monthly_expenses": burn_val,
                        "monthly_revenue": mrr_val,
                    },
                )
                notes.append(f"Deterministic Runway Calculation: {runway_res}")
            except Exception:
                logger.debug("calc_runway skipped on partial inputs.", exc_info=True)

    if cac_val is not None and cac_val > 0 and (ltv_val is not None or arpu_val is not None):
        calc_ue_fn = getattr(engine_module, "calc_unit_economics", None)
        if callable(calc_ue_fn):
            try:
                ue_kwargs: dict[str, Any] = {"cac": cac_val}
                if ltv_val is not None:
                    ue_kwargs["ltv"] = ltv_val
                if arpu_val is not None:
                    ue_kwargs["arpu"] = arpu_val
                    ue_kwargs["monthly_arpu"] = arpu_val
                ue_res = _invoke_finance_engine_fn(calc_ue_fn, ue_kwargs)
                notes.append(f"Deterministic Unit Economics Calculation: {ue_res}")
            except Exception:
                logger.debug(
                    "calc_unit_economics skipped on partial inputs.", exc_info=True
                )

    return "\n".join(notes)


def _wrap_finance_engine_tools() -> list[Any]:
    """Loads Salma's `calc_runway` and `calc_unit_economics` as LangChain tools safely."""
    wrapped_tools: list[Any] = []

    for mod_name in ("app.ai.agents.finance.tools", "app.ai.agents.finance.agent"):
        try:
            mod = importlib.import_module(mod_name)
            finance_tools = getattr(mod, "FINANCE_TOOLS", None) or ()
            for item in finance_tools:
                name = getattr(item, "name", "")
                if name in {"calc_runway", "calc_unit_economics"}:
                    wrapped_tools.append(item)
            if wrapped_tools:
                return wrapped_tools
        except Exception:
            continue

    try:
        engine_module = importlib.import_module("app.ai.agents.finance.engine")
    except Exception:
        return []

    calc_runway_fn = getattr(engine_module, "calc_runway", None)
    if callable(calc_runway_fn):

        @tool("calc_runway")
        def calc_runway_tool(
            cash_balance: float,
            monthly_burn: float,
            monthly_revenue: float = 0.0,
        ) -> str:
            """Calculates deterministic cash runway in months from cash balance, monthly burn, and monthly revenue."""
            res = _invoke_finance_engine_fn(
                calc_runway_fn,
                {
                    "cash_balance": cash_balance,
                    "monthly_burn": monthly_burn,
                    "monthly_expenses": monthly_burn,
                    "monthly_revenue": monthly_revenue,
                },
            )
            return json.dumps(res, default=str) if not isinstance(res, str) else res

        wrapped_tools.append(calc_runway_tool)

    calc_ue_fn = getattr(engine_module, "calc_unit_economics", None)
    if callable(calc_ue_fn):

        @tool("calc_unit_economics")
        def calc_unit_economics_tool(
            cac: float,
            arpu: float = 0.0,
            gross_margin: float = 0.8,
            monthly_churn_rate: float = 0.05,
            ltv: float | None = None,
        ) -> str:
            """Calculates deterministic startup unit economics (LTV, LTV:CAC ratio, and CAC payback period)."""
            payload: dict[str, Any] = {
                "cac": cac,
                "arpu": arpu,
                "monthly_arpu": arpu,
                "gross_margin": gross_margin,
                "monthly_churn_rate": monthly_churn_rate,
            }
            if ltv is not None:
                payload["ltv"] = ltv
            res = _invoke_finance_engine_fn(calc_ue_fn, payload)
            return json.dumps(res, default=str) if not isinstance(res, str) else res

        wrapped_tools.append(calc_unit_economics_tool)

    return wrapped_tools


def _resolve_pitch_tools() -> list[Any]:
    """Collects Youssef's local tools, shared web/workspace data tools, and Salma's calculators."""
    tools: list[Any] = [
        slide_outline_formatter_tool,
        pitch_score_rubric_tool,
    ]

    tool_lookups = (
        ("app.ai.tools.web_search", ("web_search_tool", "web_search")),
        ("app.ai.tools.rag_tool", ("rag_tool",)),
        ("app.ai.tools.notion_tool", ("write_to_notion_tool",)),
        (
            "app.ai.tools.database",
            ("query_structured_workspace_data", "database_tool"),
        ),
        (
            "app.ai.tools",
            (
                "rag_tool",
                "web_search_tool",
                "query_structured_workspace_data",
                "database_tool",
                "write_to_notion_tool",
            ),
        ),
    )

    seen_names = {getattr(t, "name", None) or id(t) for t in tools}

    for module_name, attr_names in tool_lookups:
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue

        for attr_name in attr_names:
            candidate = getattr(module, attr_name, None)
            if candidate is None:
                continue
            tool_id = getattr(candidate, "name", None) or attr_name
            if tool_id not in seen_names and (
                callable(getattr(candidate, "ainvoke", None)) or callable(candidate)
            ):
                tools.append(candidate)
                seen_names.add(tool_id)

    for finance_tool in _wrap_finance_engine_tools():
        tool_id = getattr(finance_tool, "name", None) or id(finance_tool)
        if tool_id not in seen_names:
            tools.append(finance_tool)
            seen_names.add(tool_id)

    return tools


async def _execute_single_tool(
    tool_obj: Any,
    tool_args: dict[str, Any],
    invoke_config: dict[str, Any],
) -> str:
    """Executes a bound LangChain tool or callable and serializes its output."""
    ainvoke = getattr(tool_obj, "ainvoke", None)
    if callable(ainvoke):
        out = await ainvoke(tool_args, config=invoke_config)
    elif callable(tool_obj):
        if inspect.iscoroutinefunction(tool_obj):
            out = await tool_obj(**tool_args)
        else:
            out = await asyncio.to_thread(tool_obj, **tool_args)
            if inspect.isawaitable(out):
                out = await out
    else:
        return "Tool is not executable."

    if isinstance(out, str):
        return out
    try:
        return json.dumps(out, default=str, ensure_ascii=False)
    except TypeError:
        return str(out)


async def _run_pitch_tool_loop(
    llm: Any,
    messages: list[BaseMessage],
    *,
    invoke_config: dict[str, Any],
    max_iterations: int = 3,
    on_tool_start: Callable[[str], Awaitable[None]] | None = None,
) -> list[BaseMessage]:
    """
    Runs a bounded tool-calling loop (`bind_tools`) so Youssef can gather live
    competitor/market facts (`web_search`), structured workspace figures, or
    deterministic financial metrics before final synthesis or schema generation.
    """
    bind_tools_fn = getattr(llm, "bind_tools", None)
    if not callable(bind_tools_fn):
        return messages

    tools = _resolve_pitch_tools()
    if not tools:
        return messages

    try:
        bound_llm = bind_tools_fn(tools)
    except Exception:
        logger.debug("LLM does not support bind_tools; skipping tool loop.")
        return messages

    ainvoke_fn = getattr(bound_llm, "ainvoke", None)
    if not (
        inspect.iscoroutinefunction(ainvoke_fn)
        or type(ainvoke_fn).__name__ == "AsyncMock"
    ):
        return messages

    tools_by_name: dict[str, Any] = {}
    for idx, t in enumerate(tools):
        registered_name = getattr(t, "name", None)
        if isinstance(registered_name, str) and registered_name:
            tools_by_name[registered_name] = t
        else:
            tools_by_name[f"tool_{idx}"] = t

    working_messages = list(messages)

    try:
        for _ in range(max_iterations):
            ai_msg = await ainvoke_fn(working_messages, config=invoke_config)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                break

            working_messages.append(ai_msg)
            for tc in tool_calls:
                tc_name = tc.get("name", "") if isinstance(tc, Mapping) else getattr(tc, "name", "")
                tc_args = tc.get("args", {}) if isinstance(tc, Mapping) else getattr(tc, "args", {})
                tc_id = tc.get("id", tc_name) if isinstance(tc, Mapping) else getattr(tc, "id", tc_name)

                if on_tool_start is not None and tc_name:
                    await on_tool_start(tc_name)

                target_tool = tools_by_name.get(tc_name)
                if target_tool is None:
                    tool_output = f"Tool '{tc_name}' is unavailable in this workspace."
                else:
                    try:
                        parsed_args = (
                            json.loads(tc_args)
                            if isinstance(tc_args, str)
                            else dict(tc_args or {})
                        )
                        tool_output = await _execute_single_tool(
                            target_tool,
                            parsed_args,
                            invoke_config,
                        )
                    except Exception as tool_exc:
                        logger.warning(
                            "Pitch tool %s failed: %s", tc_name, tool_exc
                        )
                        tool_output = f"Tool '{tc_name}' error: {tool_exc}"

                working_messages.append(
                    ToolMessage(
                        content=tool_output,
                        tool_call_id=str(tc_id),
                        name=tc_name or None,
                    )
                )
    except Exception:
        logger.debug(
            "Bounded pitch tool loop exited early; proceeding with base context.",
            exc_info=True,
        )
        return messages

    return working_messages


def _response_content(response: Any) -> str:
    """Converts common LLM response content shapes into plain text."""
    content = getattr(response, "content", response)

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                text_parts.append(item)
            elif isinstance(item, Mapping):
                text = item.get("text")
                if text is not None:
                    text_parts.append(str(text))
        if text_parts:
            return "\n".join(text_parts)

    return str(content)


def _build_pitch_messages(
    *,
    task: PitchTask,
    user_request: str,
    business_context: str,
    brand_memory_context: str,
    custom_instructions: str | None,
    retrieved_context: str,
    conversation_history: Sequence[BaseMessage] | None,
) -> list[BaseMessage]:
    """Assembles SystemMessage, conversation history, heuristic baselines, and task prompt."""
    context_parts = [business_context.strip()] if business_context.strip() else []
    if custom_instructions and custom_instructions.strip():
        context_parts.append(
            "Workspace custom instructions:\n" + custom_instructions.strip()
        )

    combined_raw = "\n\n".join(
        part
        for part in (user_request, business_context, retrieved_context)
        if part and part.strip()
    )
    finance_notes = _compute_deterministic_finance_notes(combined_raw)
    if finance_notes:
        context_parts.append(
            "Verified deterministic financial calculations (Salma Finance Engine):\n"
            + finance_notes
        )

    resolved_business_context = "\n\n".join(context_parts)
    resolved_retrieved_context = retrieved_context

    if task == "review":
        baseline = score_pitch_text(combined_raw)
        resolved_retrieved_context = "\n\n".join(
            part
            for part in (
                retrieved_context,
                "Heuristic review baseline:\n" + baseline,
            )
            if part and part.strip()
        )

    prompt_template = get_pitch_task_prompt(task)
    task_prompt = prompt_template.format(
        user_request=user_request,
        business_context=resolved_business_context or "No business context provided.",
        retrieved_context=(
            resolved_retrieved_context or "No workspace documents retrieved."
        ),
        brand_memory_context=(
            brand_memory_context.strip()
            if brand_memory_context and brand_memory_context.strip()
            else "No brand memory provided."
        ),
    )

    history = list(conversation_history or [])[-12:]
    return [
        SystemMessage(content=PITCH_SYSTEM_PROMPT),
        *history,
        HumanMessage(content=task_prompt),
    ]


async def run_pitch_agent(
    user_request: str,
    workspace_id: str,
    business_context: str = "",
    brand_memory_context: str = "",
    custom_instructions: str | None = None,
    rag_retriever: (
        Callable[..., Any]
        | Callable[..., Awaitable[Any]]
        | Any
        | None
    ) = None,
    conversation_history: Sequence[BaseMessage] | None = None,
    callbacks: list[Any] | None = None,
) -> DeliverableDraft:
    """
    Runs Youssef's pitch workflow and returns a shared DeliverableDraft.

    Never crashes on LLM generation errors: catches unexpected runtime errors,
    logs them, and returns a localized polite `chat_reply` DeliverableDraft with
    `metadata["error"] = True`.
    """
    if not user_request or not user_request.strip():
        raise ValueError("user_request must not be empty.")
    if not workspace_id or not workspace_id.strip():
        raise ValueError("workspace_id must not be empty.")

    workspace_id = workspace_id.strip()
    user_request = user_request.strip()

    ws_ctx_var, ws_ctx_token = _set_active_workspace_ctx(workspace_id)
    task: PitchTask = "chat"
    try:
        invoke_config = _make_invoke_config(
            workspace_id=workspace_id,
            callbacks=callbacks,
        )
        task = await _detect_pitch_intent(
            user_request,
            invoke_config=invoke_config,
            conversation_history=conversation_history,
        )

        retrieved_context = await _retrieve_workspace_context(
            query=user_request,
            workspace_id=workspace_id,
            top_k=pitch_agent_config.rag_top_k,
            rag_retriever=rag_retriever,
            invoke_config=invoke_config,
        )

        messages = _build_pitch_messages(
            task=task,
            user_request=user_request,
            business_context=business_context,
            brand_memory_context=brand_memory_context,
            custom_instructions=custom_instructions,
            retrieved_context=retrieved_context,
            conversation_history=conversation_history,
        )

        llm = get_llm(
            provider=pitch_agent_config.provider,
            model_name=pitch_agent_config.model_name,
            temperature=pitch_agent_config.temperature,
            max_tokens=pitch_agent_config.max_tokens,
        )

        enriched_messages = await _run_pitch_tool_loop(
            llm,
            messages,
            invoke_config=invoke_config,
        )

        if task == "chat":
            response = await llm.ainvoke(enriched_messages, config=invoke_config)
            marketplace_card = await _check_specialist_availability(
                user_request,
                invoke_config=invoke_config,
            )

            metadata: dict[str, Any] = {
                "task": "chat",
                "is_deliverable": False,
            }
            if marketplace_card is not None:
                metadata["marketplace_upsell"] = marketplace_card

            return DeliverableDraft(
                title="Pitch Advisor",
                deliverable_type="chat_reply",
                content=_response_content(response).strip(),
                summary="Conversational investor-pitch advice.",
                metadata=metadata,
            )

        schema = _PITCH_OUTPUT_SCHEMAS[task]
        structured_llm = llm.with_structured_output(schema)
        raw_result = await structured_llm.ainvoke(
            enriched_messages,
            config=invoke_config,
        )

        result = (
            raw_result
            if isinstance(raw_result, schema)
            else schema.model_validate(raw_result)
        )
        return _build_deliverable(task, result)
    except Exception:
        logger.error(
            "Pitch agent failed during generation for task %s in workspace %s.",
            task,
            workspace_id,
            exc_info=True,
        )
        return DeliverableDraft(
            title="Pitch Advisor",
            deliverable_type="chat_reply",
            content=_pitch_error_fallback_reply(user_request),
            summary="Temporary service issue.",
            metadata={
                "task": task,
                "is_deliverable": False,
                "error": True,
            },
        )
    finally:
        _reset_context_var(ws_ctx_var, ws_ctx_token)


async def stream_pitch_agent(
    user_request: str,
    workspace_id: str,
    business_context: str = "",
    brand_memory_context: str = "",
    custom_instructions: str | None = None,
    rag_retriever: (
        Callable[..., Any]
        | Callable[..., Awaitable[Any]]
        | Any
        | None
    ) = None,
    conversation_history: Sequence[BaseMessage] | None = None,
    callbacks: list[Any] | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """
    Streams Youssef's execution stages, tool calls, live LLM tokens, and final
    `DeliverableDraft` result matching `stream_sales_agent` and `ChatController`.
    """
    if not user_request or not user_request.strip():
        raise ValueError("user_request must not be empty.")
    if not workspace_id or not workspace_id.strip():
        raise ValueError("workspace_id must not be empty.")

    workspace_id = workspace_id.strip()
    user_request = user_request.strip()

    ws_ctx_var, ws_ctx_token = _set_active_workspace_ctx(workspace_id)
    task: PitchTask = "chat"
    streamed_chunks: list[str] = []

    try:
        yield {
            "event": "status",
            "data": {
                "stage": "rag",
                "message": "Searching workspace documents & pitch playbooks...",
            },
        }

        invoke_config = _make_invoke_config(
            workspace_id=workspace_id,
            callbacks=callbacks,
        )
        task = await _detect_pitch_intent(
            user_request,
            invoke_config=invoke_config,
            conversation_history=conversation_history,
        )

        retrieved_context = await _retrieve_workspace_context(
            query=user_request,
            workspace_id=workspace_id,
            top_k=pitch_agent_config.rag_top_k,
            rag_retriever=rag_retriever,
            invoke_config=invoke_config,
        )

        messages = _build_pitch_messages(
            task=task,
            user_request=user_request,
            business_context=business_context,
            brand_memory_context=brand_memory_context,
            custom_instructions=custom_instructions,
            retrieved_context=retrieved_context,
            conversation_history=conversation_history,
        )

        llm = get_llm(
            provider=pitch_agent_config.provider,
            model_name=pitch_agent_config.model_name,
            temperature=pitch_agent_config.temperature,
            max_tokens=pitch_agent_config.max_tokens,
        )

        tool_events: list[str] = []

        async def _record_tool(tool_name: str) -> None:
            tool_events.append(tool_name)

        enriched_messages = await _run_pitch_tool_loop(
            llm,
            messages,
            invoke_config=invoke_config,
            on_tool_start=_record_tool,
        )

        for tool_name in tool_events:
            yield {
                "event": "status",
                "data": {
                    "stage": "tool",
                    "tool": tool_name,
                    "message": f"Running {tool_name}...",
                },
            }

        yield {
            "event": "status",
            "data": {
                "stage": "thinking",
                "message": "Youssef is crafting your investor response...",
            },
        }

        if task == "chat":
            astream_fn = getattr(llm, "astream", None)
            if callable(astream_fn) and inspect.isasyncgenfunction(astream_fn):
                async for chunk in astream_fn(enriched_messages, config=invoke_config):
                    piece = _response_content(chunk)
                    if piece:
                        streamed_chunks.append(piece)
                        yield {"event": "token", "data": {"text": piece}}
                full_reply = "".join(streamed_chunks).strip()
            else:
                response = await llm.ainvoke(enriched_messages, config=invoke_config)
                full_reply = _response_content(response).strip()
                if full_reply:
                    streamed_chunks.append(full_reply)
                    yield {"event": "token", "data": {"text": full_reply}}

            marketplace_card = await _check_specialist_availability(
                user_request,
                invoke_config=invoke_config,
            )

            metadata: dict[str, Any] = {
                "task": "chat",
                "is_deliverable": False,
            }
            if marketplace_card is not None:
                metadata["marketplace_upsell"] = marketplace_card

            draft = DeliverableDraft(
                title="Pitch Advisor",
                deliverable_type="chat_reply",
                content=full_reply,
                summary="Conversational investor-pitch advice.",
                metadata=metadata,
            )
            yield {"event": "result", "data": draft}
            return

        schema = _PITCH_OUTPUT_SCHEMAS[task]
        structured_llm = llm.with_structured_output(schema)
        raw_result = await structured_llm.ainvoke(
            enriched_messages,
            config=invoke_config,
        )

        result = (
            raw_result
            if isinstance(raw_result, schema)
            else schema.model_validate(raw_result)
        )
        draft = _build_deliverable(task, result)

        words = draft.content.split(" ")
        for idx in range(0, len(words), 6):
            piece = " ".join(words[idx : idx + 6]) + (
                " " if idx + 6 < len(words) else ""
            )
            streamed_chunks.append(piece)
            yield {"event": "token", "data": {"text": piece}}
            await asyncio.sleep(0.005)

        yield {"event": "result", "data": draft}
    except Exception:
        logger.error(
            "Pitch agent streaming failed for task %s in workspace %s.",
            task,
            workspace_id,
            exc_info=True,
        )
        fallback_text = _pitch_error_fallback_reply(user_request)
        if not streamed_chunks:
            yield {"event": "token", "data": {"text": fallback_text}}

        yield {
            "event": "result",
            "data": DeliverableDraft(
                title="Pitch Advisor",
                deliverable_type="chat_reply",
                content="".join(streamed_chunks).strip() or fallback_text,
                summary="Temporary service issue.",
                metadata={
                    "task": task,
                    "is_deliverable": False,
                    "error": True,
                },
            ),
        }
    finally:
        _reset_context_var(ws_ctx_var, ws_ctx_token)


def _message_text(message: Any) -> str:
    """Extracts text from common LangGraph message representations."""
    if isinstance(message, BaseMessage):
        return _response_content(message)

    if isinstance(message, Mapping):
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        return _response_content(content)

    return str(message)


def _is_human_message(message: Any) -> bool:
    """Identifies user messages in LangChain and common dictionary formats."""
    if isinstance(message, HumanMessage):
        return True

    if isinstance(message, Mapping):
        role = message.get("role") or message.get("type")
        return role in {"user", "human"}

    return False


async def pitch_node(
    state: dict[str, Any],
    config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    LangGraph adapter for Youssef's pitch workflow.

    Compatible with both OrchestratorState (`brand_context`, `memories_context`,
    `deliverable`, `delegated_agents`) and direct pitch sub-graph state
    (`business_context`, `brand_memory_context`, `deliverables`, `active_agent`).
    """
    state_messages = list(state.get("messages") or [])
    explicit_request = state.get("user_request") or state.get("input")

    if explicit_request:
        user_request = str(explicit_request)
        raw_history = state_messages
        if (
            state_messages
            and _is_human_message(state_messages[-1])
            and _message_text(state_messages[-1]).strip() == user_request.strip()
        ):
            raw_history = state_messages[:-1]
    else:
        human_message_index = next(
            (
                index
                for index in range(len(state_messages) - 1, -1, -1)
                if _is_human_message(state_messages[index])
            ),
            None,
        )
        if human_message_index is None:
            raise ValueError("pitch_node requires a user message or user_request.")

        user_request = _message_text(state_messages[human_message_index])
        raw_history = state_messages[:human_message_index]

    history = [
        msg
        for msg in raw_history
        if not isinstance(msg, SystemMessage)
        and not (isinstance(msg, Mapping) and msg.get("role") == "system")
    ]

    workspace_id = state.get("workspace_id") or state.get("session_id")
    if not workspace_id:
        raise ValueError("pitch_node requires workspace_id or session_id.")

    business_context = (
        state.get("business_context")
        or state.get("brand_context")
        or ""
    )
    brand_memory_context = (
        state.get("brand_memory_context")
        or state.get("memories_context")
        or ""
    )
    callbacks = state.get("callbacks")
    if callbacks is None and isinstance(config, Mapping):
        callbacks = config.get("callbacks")

    draft = await run_pitch_agent(
        user_request=user_request,
        workspace_id=str(workspace_id),
        business_context=business_context,
        brand_memory_context=brand_memory_context,
        custom_instructions=state.get("custom_instructions"),
        rag_retriever=state.get("rag_retriever"),
        conversation_history=history,
        callbacks=callbacks,
    )

    task = draft.metadata.get("task")
    marketplace_upsell = draft.metadata.get("marketplace_upsell")
    is_structured_deliverable = task in {"deck", "review", "qna"}

    return {
        "messages": [AIMessage(content=draft.content)],
        "active_agent": "pitch",
        "delegated_agents": ["pitch"],
        "deliverable": draft.model_dump() if is_structured_deliverable else None,
        "deliverables": [draft] if is_structured_deliverable else [],
        "marketplace_upsell": marketplace_upsell,
    }