"""
Pitch Agent
-----------
Youssef's request pipeline:
1. Detect the pitch task (deck, review, qna, or conversational chat).
2. Retrieve workspace-scoped and global agent context via RAG.
3. Generate conversational advice (with specialist upsell checks) or validate
   structured deliverables (with conversation history & Langfuse callbacks).
4. Map the result to a DeliverableDraft or LangGraph state update (`pitch_node`).

A custom RAG retriever can be injected through ``rag_retriever``. It can accept
``query``, ``workspace_id``, and ``top_k`` or ``limit`` keyword arguments. When no
retriever is injected, the agent looks for a LangChain tool named ``rag_tool`` in
``app.ai.tools.rag_tool`` and calls it with the same workspace-scoped inputs.
"""

import asyncio
import importlib
import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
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
from app.ai.agents.pitch.tools import score_pitch_text
from app.ai.llm_factory import get_llm
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType


logger = logging.getLogger(__name__)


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


def _fallback_pitch_intent(user_request: str) -> PitchTask:
    """Classifies a request with keywords when LLM classification is unavailable."""
    request_lower = user_request.lower()

    review_keywords = (
        "review",
        "critique",
        "score",
        "evaluate",
        "feedback",
        "improve",
        "assess",
    )
    qna_keywords = (
        "q&a",
        "qna",
        "questions",
        "practice",
        "mock interview",
        "investor meeting",
        "answer investors",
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
) -> PitchTask:
    """Uses a small structured LLM call and falls back to keyword detection."""
    try:
        classifier = get_llm(
            temperature=0.0,
            max_tokens=128,
            with_fallback=False,
        ).with_structured_output(_PitchIntent)

        result = await classifier.ainvoke(
            [
                (
                    "system",
                    "Classify the user's request as exactly one of 'deck', "
                    "'review', 'qna', or 'chat'. Choose review for critique or "
                    "scoring, qna for investor-question practice, deck for "
                    "creating or editing slides, and chat for greetings or "
                    "general conversational investor advice. Return only the "
                    "structured classification.",
                ),
                ("human", user_request),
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
        if ctx_var is not None and ctx_token is not None:
            ctx_var.reset(ctx_token)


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
)


def _asks_for_specialist(user_request: str) -> bool:
    """Checks whether a chat request likely belongs to another specialist."""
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

    Args:
        user_request: The founder's pitch-related request.
        workspace_id: Required tenant identifier used to scope RAG retrieval.
        business_context: Known company information for this request.
        brand_memory_context: Retrieved or supplied brand voice and positioning.
        custom_instructions: Optional workspace-specific instructions.
        rag_retriever: Optional workspace-scoped retriever accepting query,
            workspace_id, and top_k keyword arguments.
        conversation_history: Earlier LangChain messages for follow-up requests.
        callbacks: Optional LangChain callbacks. If omitted, Langfuse callbacks
            are loaded automatically when available.

    Returns:
        A validated DeliverableDraft. Chat responses use deliverable_type
        "chat_reply" and metadata indicating that they are not deliverables.

    Raises:
        ValueError: If the request or workspace identifier is empty.
        RuntimeError: If structured LLM generation or output validation fails.
    """
    if not user_request or not user_request.strip():
        raise ValueError("user_request must not be empty.")
    if not workspace_id or not workspace_id.strip():
        raise ValueError("workspace_id must not be empty.")

    workspace_id = workspace_id.strip()
    user_request = user_request.strip()

    invoke_config = _make_invoke_config(
        workspace_id=workspace_id,
        callbacks=callbacks,
    )
    task = await _detect_pitch_intent(
        user_request,
        invoke_config=invoke_config,
    )

    retrieved_context = await _retrieve_workspace_context(
        query=user_request,
        workspace_id=workspace_id,
        top_k=pitch_agent_config.rag_top_k,
        rag_retriever=rag_retriever,
        invoke_config=invoke_config,
    )

    context_parts = [business_context.strip()] if business_context.strip() else []
    if custom_instructions and custom_instructions.strip():
        context_parts.append(
            "Workspace custom instructions:\n" + custom_instructions.strip()
        )

    resolved_business_context = "\n\n".join(context_parts)
    resolved_retrieved_context = retrieved_context

    if task == "review":
        review_material = "\n\n".join(
            part
            for part in (user_request, business_context, retrieved_context)
            if part and part.strip()
        )
        baseline = score_pitch_text(review_material)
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
    messages = [
        SystemMessage(content=PITCH_SYSTEM_PROMPT),
        *history,
        HumanMessage(content=task_prompt),
    ]

    try:
        llm = get_llm(
            temperature=pitch_agent_config.temperature,
            max_tokens=pitch_agent_config.max_tokens,
        )

        if task == "chat":
            response = await llm.ainvoke(messages, config=invoke_config)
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
            messages,
            config=invoke_config,
        )

        result = (
            raw_result
            if isinstance(raw_result, schema)
            else schema.model_validate(raw_result)
        )
        return _build_deliverable(task, result)
    except Exception as exc:
        logger.error(
            "Pitch agent failed during structured generation for task %s "
            "in workspace %s.",
            task,
            workspace_id,
            exc_info=True,
        )
        raise RuntimeError(
            f"Pitch generation failed for task {task!r}."
        ) from exc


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