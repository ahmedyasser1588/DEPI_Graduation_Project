"""
Unit Tests for Pitch Advisor Agent (Youssef)
--------------------------------------------
Validates Youssef's tools, task intent detection, workspace-scoped retrieval,
deliverable structures, and agent execution.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.ai.agents.pitch.agent import (
    _detect_pitch_intent,
    _fallback_pitch_intent,
    _retrieve_workspace_context,
    run_pitch_agent,
)
from app.ai.agents.pitch.schemas import (
    PitchDeckDeliverable,
    PitchScoreReport,
    PitchSlide,
    QnAPair,
    VCQnADeliverable,
)
from app.ai.agents.pitch.tools import (
    pitch_score_rubric_tool,
    slide_outline_formatter_tool,
)
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType


# ==============================================================================
# 1. Pitch Slide Formatter Tests
# ==============================================================================

def test_slide_outline_formatter_valid_notes():
    raw_notes = """
## The Problem
- Founders spend too much time on manual reporting.
- Existing tools are difficult to use.
> Explain the current workflow before introducing the product.

## Our Solution
- Automate recurring reports.
- Give founders a clear dashboard.
"""

    result = slide_outline_formatter_tool.invoke({"raw_notes": raw_notes})

    assert "Formatted 2 slides" in result
    assert "The Problem" in result
    assert "Our Solution" in result
    assert "problem" in result
    assert "solution" in result
    assert "Explain the current workflow" in result


def test_slide_outline_formatter_empty_guard():
    result = slide_outline_formatter_tool.invoke({"raw_notes": "   "})

    assert "Error: No slide notes provided" in result


# ==============================================================================
# 2. Pitch Score Rubric Tests
# ==============================================================================

def test_pitch_score_rubric_strong_pitch():
    strong_pitch = """
    Our clear, concise, and focused product helps customers increase revenue.
    We have paying customers, growing MRR, strong retention, and signed pilots.
    The founder is a domain expert who previously built a company and has
    15 years of experience. We target a large, growing market with a clear
    TAM, SAM, and SOM. We are seeking a seed raise with a defined use of funds,
    18 months of runway, and clear milestones.
    """

    result = pitch_score_rubric_tool.invoke({"pitch_text": strong_pitch})

    assert "Overall Score" in result
    assert "Fundable" in result


def test_pitch_score_rubric_weak_pitch():
    weak_pitch = """
    The pitch is confusing, vague, and unclear. There is no revenue, no
    customers, no traction, and zero users. The solo founder has no experience
    and the team is unproven. The market is small with no data. There is no ask
    and the funding amount is unknown.
    """

    result = pitch_score_rubric_tool.invoke({"pitch_text": weak_pitch})

    assert "Overall Score" in result
    assert "Not Investor Ready" in result


# ==============================================================================
# 3. Pitch Intent Detection Tests
# ==============================================================================

def test_fallback_pitch_intent_keywords_and_default():
    assert _fallback_pitch_intent("Create an investor pitch deck") == "deck"
    assert _fallback_pitch_intent("Review and score my pitch") == "review"
    assert _fallback_pitch_intent("Help me practice investor Q&A questions") == "qna"
    assert _fallback_pitch_intent("Help me with my startup") == "deck"


def test_detect_pitch_intent_mocked_llm():
    mock_llm = MagicMock()
    mock_classifier = MagicMock()
    mock_classifier.ainvoke = AsyncMock(return_value={"task": "qna"})
    mock_llm.with_structured_output.return_value = mock_classifier

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent.get_llm",
            return_value=mock_llm,
        ) as mock_get_llm:
            result = await _detect_pitch_intent(
                "Help me practice for an investor meeting"
            )
            return result, mock_get_llm

    result, mock_get_llm = asyncio.run(_run())

    assert result == "qna"
    mock_get_llm.assert_called_once()
    mock_classifier.ainvoke.assert_awaited_once()


# ==============================================================================
# 4. Workspace-Scoped RAG Isolation
# ==============================================================================

def test_retrieve_workspace_context_discards_other_workspace_chunks():
    captured_call = {}

    async def mock_rag_retriever(*, query: str, workspace_id: str, top_k: int):
        captured_call.update(
            {
                "query": query,
                "workspace_id": workspace_id,
                "top_k": top_k,
            }
        )
        return [
            {
                "page_content": "Matching workspace document.",
                "metadata": {"workspace_id": "workspace_a"},
            },
            {
                "page_content": "Other workspace document.",
                "metadata": {"workspace_id": "workspace_b"},
            },
        ]

    async def _run():
        return await _retrieve_workspace_context(
            query="company traction",
            workspace_id="workspace_a",
            top_k=5,
            rag_retriever=mock_rag_retriever,
        )

    result = asyncio.run(_run())

    assert "Matching workspace document." in result
    assert "Other workspace document." not in result
    assert captured_call["workspace_id"] == "workspace_a"
    assert captured_call["query"] == "company traction"
    assert captured_call["top_k"] == 5


# ==============================================================================
# 5. Deliverable Schema Fixtures
# ==============================================================================

def _make_pitch_deck() -> PitchDeckDeliverable:
    """Builds a valid structured pitch deck for offline agent tests."""
    return PitchDeckDeliverable(
        title="Acme Seed Pitch Deck",
        tagline="Automating reporting for growing teams.",
        investor_target_profile="Seed-stage B2B SaaS investors.",
        slides=[
            PitchSlide(
                slide_number=1,
                title="The Problem",
                content="- Reporting is slow.\n- Teams rely on manual workflows.",
                slide_type="problem",
            ),
            PitchSlide(
                slide_number=2,
                title="Our Solution",
                content="- Automate recurring reports.",
                slide_type="solution",
            ),
            PitchSlide(
                slide_number=3,
                title="The Market",
                content="- Market data to be validated by the founder.",
                slide_type="market",
            ),
            PitchSlide(
                slide_number=4,
                title="The Product",
                content="- A reporting platform for growing teams.",
                slide_type="product",
            ),
            PitchSlide(
                slide_number=5,
                title="The Ask",
                content="- Funding details to be provided by the founder.",
                slide_type="ask",
            ),
        ],
        full_narrative_markdown=(
            "# Acme Seed Pitch Deck\n\n"
            "Automating reporting for growing teams."
        ),
        stage="Seed",
    )


def _make_pitch_review() -> PitchScoreReport:
    """Builds a valid structured pitch review for offline agent tests."""
    return PitchScoreReport(
        title="Acme Pitch Review",
        overall_score=6.5,
        breakdown={
            "clarity": 7.0,
            "traction": 5.0,
            "team": 6.0,
            "market_size": 7.0,
            "ask": 7.5,
        },
        strengths=["The problem statement is easy to understand."],
        gaps=["Traction evidence needs more detail."],
        priority_fixes=["Add verified customer and revenue metrics."],
        investor_verdict="maybe_with_changes",
    )


def _make_vc_qna() -> VCQnADeliverable:
    """Builds a valid structured Q&A session for offline agent tests."""
    return VCQnADeliverable(
        title="Acme Investor Q&A Practice",
        investor_persona="A skeptical seed-stage B2B SaaS investor.",
        questions_and_answers=[
            QnAPair(
                question="Who experiences this problem most often?",
                answer="Our initial target customer is [founder to specify].",
                difficulty="easy",
                category="market",
            ),
            QnAPair(
                question="What evidence shows customers will pay?",
                answer="We will support this answer with verified customer evidence.",
                difficulty="medium",
                category="traction",
            ),
            QnAPair(
                question="Why will your team win against competitors?",
                answer="We will explain our differentiation using validated product evidence.",
                difficulty="hard",
                category="competition",
            ),
        ],
        tough_question_count=1,
        coaching_notes="Bring verified traction evidence and sharpen the differentiation.",
        readiness_score=6.0,
    )


# ==============================================================================
# 6. Pitch Agent Mock Execution
# ==============================================================================

@pytest.mark.parametrize(
    ("task", "structured_result", "expected_title", "expected_content"),
    [
        (
            "deck",
            _make_pitch_deck(),
            "Acme Seed Pitch Deck",
            "Automating reporting for growing teams.",
        ),
        (
            "review",
            _make_pitch_review(),
            "Acme Pitch Review",
            "Score breakdown",
        ),
        (
            "qna",
            _make_vc_qna(),
            "Acme Investor Q&A Practice",
            "Who experiences this problem most often?",
        ),
    ],
)
def test_pitch_agent_mock_execution(
    task,
    structured_result,
    expected_title,
    expected_content,
):
    """Validates run_pitch_agent for each structured pitch task offline."""
    mock_llm = MagicMock()
    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(return_value=structured_result)
    mock_llm.with_structured_output.return_value = mock_structured_llm

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value=task),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ) as mock_get_llm:
                result = await run_pitch_agent(
                    user_request="Prepare the pitch deliverable.",
                    workspace_id="test_workspace_123",
                    business_context="Acme builds reporting software.",
                    brand_memory_context="Clear and practical brand voice.",
                )
                return result, mock_get_llm

    result, mock_get_llm = asyncio.run(_run())

    assert isinstance(result, DeliverableDraft)
    assert result.title == expected_title
    assert result.deliverable_type == DeliverableType.PITCH_DECK.value
    assert expected_content in result.content
    assert result.summary
    assert result.metadata["task"] == task
    assert result.metadata["structured_output"] == structured_result.model_dump()

    mock_get_llm.assert_called_once()
    mock_llm.with_structured_output.assert_called_once()


# ==============================================================================
# 7. Pitch Agent Input Validation
# ==============================================================================

def test_pitch_agent_empty_user_request_raises_value_error():
    with pytest.raises(ValueError, match="user_request must not be empty"):
        asyncio.run(
            run_pitch_agent(
                user_request=" ",
                workspace_id="test_workspace_123",
            )
        )


def test_pitch_agent_empty_workspace_id_raises_value_error():
    with pytest.raises(ValueError, match="workspace_id must not be empty"):
        asyncio.run(
            run_pitch_agent(
                user_request="Create a pitch deck.",
                workspace_id=" ",
            )
        )