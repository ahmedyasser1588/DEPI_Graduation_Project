"""
Pitch Agent
-----------
Youssef's request pipeline:
1. Detect the pitch task.
2. Retrieve workspace-scoped context.
3. Generate and validate structured output.
4. Map the result to a DeliverableDraft.

A custom RAG retriever can be injected through ``rag_retriever``. It must accept
``query``, ``workspace_id``, and ``top_k`` keyword arguments. When no retriever
is injected, the agent looks for a LangChain tool named ``rag_tool`` in
``app.ai.tools.rag_tool`` and calls it with the same workspace-scoped inputs.
"""

import asyncio
import importlib
import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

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

    task: Literal["deck", "review", "qna"] = Field(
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
    )

    if any(keyword in request_lower for keyword in review_keywords):
        return "review"
    if any(keyword in request_lower for keyword in qna_keywords):
        return "qna"
    if any(keyword in request_lower for keyword in deck_keywords):
        return "deck"

    # Deck generation is the safest default for an ambiguous pitch request.
    return "deck"


async def _detect_pitch_intent(user_request: str) -> PitchTask:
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
                    "Classify the user's pitch-related request as exactly one of "
                    "'deck', 'review', or 'qna'. Choose review for critique or "
                    "scoring, qna for investor-question practice, and deck for "
                    "creating or editing a pitch deck. Return only the structured "
                    "classification.",
                ),
                ("human", user_request),
            ]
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
) -> Any:
    """
    Invokes a retriever with an explicit workspace scope.

    The workspace identifier is always included. This function deliberately
    does not retry with an unscoped query if a retriever rejects its inputs.
    """
    payload = {
        "query": query,
        "workspace_id": workspace_id,
        "top_k": top_k,
    }

    ainvoke = getattr(retriever, "ainvoke", None)
    if callable(ainvoke):
        return await ainvoke(payload)

    if not callable(retriever):
        raise TypeError("The configured RAG retriever is not callable.")

    result = await asyncio.to_thread(
        retriever,
        query=query,
        workspace_id=workspace_id,
        top_k=top_k,
    )
    if inspect.isawaitable(result):
        return await result
    return result


def _format_rag_result(result: Any, workspace_id: str) -> str:
    """Converts common RAG result shapes into context text."""
    if result is None:
        return ""

    if isinstance(result, str):
        return result.strip()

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
            if text:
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

        # Reject explicitly mismatched tenant metadata. A properly scoped
        # retriever should also enforce this constraint in its database query.
        result_workspace_id = metadata.get("workspace_id")
        if (
            result_workspace_id is not None
            and str(result_workspace_id) != workspace_id
        ):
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
) -> str:
    """Retrieves RAG context without allowing retrieval failures to stop the run."""
    retriever = rag_retriever or _get_default_rag_retriever()
    if retriever is None:
        return ""

    try:
        result = await _invoke_rag_retriever(
            retriever,
            query=query,
            workspace_id=workspace_id,
            top_k=top_k,
        )
        return _format_rag_result(result, workspace_id)
    except Exception:
        logger.warning(
            "Workspace-scoped RAG retrieval failed for workspace %s.",
            workspace_id,
            exc_info=True,
        )
        return ""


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
    else:
        qna = VCQnADeliverable.model_validate(result)
        content = _format_qna_markdown(qna)
        summary = (
            f"Prepared {len(qna.questions_and_answers)} investor practice "
            f"questions; {qna.tough_question_count} classified as hard."
        )
        title = qna.title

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
) -> DeliverableDraft:
    """
    Runs Youssef's pitch workflow and returns a shared DeliverableDraft.

    Args:
        user_request: The founder's pitch-related request.
        workspace_id: Required tenant identifier used to scope RAG retrieval.
        business_context: Known company information for this request.
        brand_memory_context: Retrieved or supplied brand voice and positioning.
        custom_instructions: Optional workspace-specific instructions.
        rag_retriever: Optional workspace-scoped retriever accepting ``query``,
            ``workspace_id``, and ``top_k`` keyword arguments.

    Returns:
        A validated DeliverableDraft containing the task output and metadata.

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

    task = await _detect_pitch_intent(user_request)

    retrieved_context = await _retrieve_workspace_context(
        query=user_request,
        workspace_id=workspace_id,
        top_k=pitch_agent_config.rag_top_k,
        rag_retriever=rag_retriever,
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
            part for part in (retrieved_context, "Heuristic review baseline:\n" + baseline)
            if part and part.strip()
        )

    prompt_template = get_pitch_task_prompt(task)
    task_prompt = prompt_template.format(
        user_request=user_request,
        business_context=resolved_business_context or "No business context provided.",
        retrieved_context=resolved_retrieved_context or "No workspace documents retrieved.",
        brand_memory_context=(
            brand_memory_context.strip()
            if brand_memory_context and brand_memory_context.strip()
            else "No brand memory provided."
        ),
    )

    schema = _PITCH_OUTPUT_SCHEMAS[task]
    messages = [
        ("system", PITCH_SYSTEM_PROMPT),
        ("human", task_prompt),
    ]

    try:
        llm = get_llm(
            temperature=pitch_agent_config.temperature,
            max_tokens=pitch_agent_config.max_tokens,
        )
        structured_llm = llm.with_structured_output(schema)
        raw_result = await structured_llm.ainvoke(messages)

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
