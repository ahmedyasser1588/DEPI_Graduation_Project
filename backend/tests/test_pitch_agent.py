"""
Unit Tests for Pitch Advisor Agent (Youssef)
--------------------------------------------
Validates Youssef's configuration, tools, English & Arabic intent detection,
workspace-scoped and global agent retrieval, RAG sentinel filtering, catalog &
workspace ContextVar propagation, conversation history, bounded tool-calling
loop, TAM-excluded financial snapshot extraction & Salma deterministic finance
calculator integration, graceful LLM error fallbacks, real-time SSE streaming
(`stream_pitch_agent`), supervisor specialist upsells, and LangGraph
`pitch_node` execution.
"""

import asyncio
import importlib
import sys
import types
from contextvars import ContextVar
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.ai.agents.pitch.agent import (
    _check_specialist_availability,
    _compute_deterministic_finance_notes,
    _detect_pitch_intent,
    _extract_financial_snapshot,
    _fallback_pitch_intent,
    _retrieve_workspace_context,
    pitch_node,
    run_pitch_agent,
    stream_pitch_agent,
)
from app.ai.agents.pitch.config import PitchAgentConfig, pitch_agent_config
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
# 0. Pitch Agent Configuration Tests (Upgrade 1)
# ==============================================================================

def test_pitch_agent_config_uses_auto_provider_and_model():
    """Verifies deprecated llama3-70b-8192 is replaced with 'auto' defaults."""
    fresh_cfg = PitchAgentConfig()
    assert fresh_cfg.provider == "auto"
    assert fresh_cfg.model_name is None
    assert pitch_agent_config.provider == "auto"
    assert pitch_agent_config.model_name is None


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
# 3. Pitch Intent Detection Tests (English & Arabic — Upgrade 3)
# ==============================================================================

def test_fallback_pitch_intent_keywords_and_default():
    # English prompts
    assert _fallback_pitch_intent("Create an investor pitch deck") == "deck"
    assert _fallback_pitch_intent("Review and score my pitch") == "review"
    assert _fallback_pitch_intent("Help me practice investor Q&A questions") == "qna"
    assert _fallback_pitch_intent("Help me with my startup") == "chat"

    # Arabic prompts
    assert _fallback_pitch_intent("اعمل عرض استثماري لشركتي") == "deck"
    assert _fallback_pitch_intent("عايز اجهز بيتش ديك من 10 شرائح") == "deck"
    assert _fallback_pitch_intent("عدل الشريحة الخامسة بالأرقام الجديدة") == "deck"
    assert _fallback_pitch_intent("قيم العرض الاستثماري ده") == "review"
    assert _fallback_pitch_intent("مراجعة العرض قبل الاجتماع") == "review"
    assert _fallback_pitch_intent("عايز اتدرب على أسئلة المستثمرين") == "qna"
    assert _fallback_pitch_intent("محاكاة مقابلة مستثمر") == "qna"
    assert _fallback_pitch_intent("أهلاً يوسف، إزيك؟") == "chat"


def test_detect_pitch_intent_mocked_llm_and_history_cues():
    mock_llm = MagicMock()
    mock_classifier = MagicMock()
    mock_classifier.ainvoke = AsyncMock(return_value={"task": "qna"})
    mock_llm.with_structured_output.return_value = mock_classifier

    history = [
        HumanMessage(content="نجهز لاجتماع مستثمرين الأسبوع القادم."),
        AIMessage(content="ممتاز، هل تحب نتدرب على الأسئلة الصعبة؟"),
    ]

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent.get_llm",
            return_value=mock_llm,
        ) as mock_get_llm:
            result = await _detect_pitch_intent(
                "أيوه يلا نبدأ التدريب",
                invoke_config={"callbacks": []},
                conversation_history=history,
            )
            return result, mock_get_llm

    result, mock_get_llm = asyncio.run(_run())

    assert result == "qna"
    mock_get_llm.assert_called_once_with(
        provider=pitch_agent_config.provider,
        model_name=pitch_agent_config.model_name,
        temperature=0.0,
        max_tokens=128,
        with_fallback=False,
    )
    mock_classifier.ainvoke.assert_awaited_once()
    classifier_messages = mock_classifier.ainvoke.call_args[0][0]
    assert "نجهز لاجتماع مستثمرين الأسبوع القادم." in classifier_messages[1][1]


# ==============================================================================
# 4. Workspace-Scoped, Global Agent RAG & ContextVar Isolation (Upgrade 1)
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
                "page_content": "Global pitch best-practices document.",
                "metadata": {"workspace_id": "global_agent_pitch"},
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
            invoke_config={"callbacks": []},
        )

    result = asyncio.run(_run())

    assert "Matching workspace document." in result
    assert "Global pitch best-practices document." in result
    assert "Other workspace document." not in result
    assert captured_call["workspace_id"] == "workspace_a"
    assert captured_call["query"] == "company traction"
    assert captured_call["top_k"] == 5


@pytest.mark.parametrize(
    "sentinel_output",
    [
        "No documents have been uploaded for this brand workspace yet.",
        "Error retrieving brand knowledge documents: ChromaDB connection failed",
    ],
)
def test_retrieve_workspace_context_ignores_sentinel_and_error_strings(
    sentinel_output,
):
    """Ensures rag_tool empty/error sentinel strings do not leak into LLM context."""

    async def mock_rag_retriever(*, query: str, workspace_id: str, top_k: int):
        return sentinel_output

    result = asyncio.run(
        _retrieve_workspace_context(
            query="company metrics",
            workspace_id="workspace_empty",
            top_k=4,
            rag_retriever=mock_rag_retriever,
            invoke_config={"callbacks": []},
        )
    )

    assert result == ""


def test_retrieve_workspace_context_sets_and_resets_catalog_id_ctx():
    """Verifies active_agent_catalog_id_ctx is set during retrieval and reset after."""
    observed_catalog_ids = []
    temp_ctx: ContextVar[str | None] = ContextVar(
        "active_agent_catalog_id_ctx", default=None
    )
    expected_catalog_id = str(
        getattr(pitch_agent_config, "catalog_id", None)
        or getattr(pitch_agent_config, "agent_id", None)
        or "pitch"
    )
    rag_module = importlib.import_module("app.ai.tools.rag_tool")

    async def mock_rag_retriever(*, query: str, workspace_id: str, top_k: int):
        observed_catalog_ids.append(temp_ctx.get())
        return "Grounded global pitch playbook guidance."

    assert temp_ctx.get() is None

    with patch.object(
        rag_module,
        "active_agent_catalog_id_ctx",
        temp_ctx,
        create=True,
    ):
        result = asyncio.run(
            _retrieve_workspace_context(
                query="seed deck structure",
                workspace_id="workspace_a",
                top_k=4,
                rag_retriever=mock_rag_retriever,
                invoke_config={"callbacks": []},
            )
        )

    assert result == "Grounded global pitch playbook guidance."
    assert observed_catalog_ids == [expected_catalog_id]
    assert temp_ctx.get() is None


def test_run_pitch_agent_sets_and_resets_active_workspace_id_ctx():
    """Verifies active_workspace_id_ctx is bound during run_pitch_agent and reset after."""
    observed_workspaces = []
    temp_ws_ctx: ContextVar[str | None] = ContextVar(
        "active_workspace_id_ctx", default=None
    )
    rag_module = importlib.import_module("app.ai.tools.rag_tool")

    mock_llm = MagicMock()

    async def fake_ainvoke(messages, config=None):
        observed_workspaces.append(temp_ws_ctx.get())
        return AIMessage(content="Focus your opening slide on the customer pain.")

    mock_llm.ainvoke = AsyncMock(side_effect=fake_ainvoke)

    assert temp_ws_ctx.get() is None

    with patch.object(
        rag_module,
        "active_workspace_id_ctx",
        temp_ws_ctx,
        create=True,
    ):
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="chat"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                draft = asyncio.run(
                    run_pitch_agent(
                        user_request="Give me a quick tip on my opening slide.",
                        workspace_id="ws_tenant_999",
                        callbacks=[],
                    )
                )

    assert draft.deliverable_type == "chat_reply"
    assert observed_workspaces == ["ws_tenant_999"]
    assert temp_ws_ctx.get() is None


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
                    callbacks=[],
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

    mock_get_llm.assert_called_once_with(
        provider=pitch_agent_config.provider,
        model_name=pitch_agent_config.model_name,
        temperature=pitch_agent_config.temperature,
        max_tokens=pitch_agent_config.max_tokens,
    )
    mock_llm.with_structured_output.assert_called_once()


# ==============================================================================
# 7. Graceful LLM Error Handling (Upgrade 2)
# ==============================================================================

@pytest.mark.parametrize(
    ("user_request", "expected_substring"),
    [
        (
            "Create a seed investor pitch deck",
            "Sorry, a temporary issue occurred",
        ),
        (
            "اعمل عرض استثماري لشركتي الناشئة",
            "عذراً، حدثت مشكلة مؤقتة",
        ),
    ],
)
def test_run_pitch_agent_graceful_llm_error_fallback(
    user_request,
    expected_substring,
):
    """Ensures LLM failures return a polite localized chat_reply instead of raising RuntimeError."""
    mock_llm = MagicMock()
    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(
        side_effect=RuntimeError("Upstream provider 503 overloaded")
    )
    mock_llm.with_structured_output.return_value = mock_structured_llm

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="deck"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                return await run_pitch_agent(
                    user_request=user_request,
                    workspace_id="ws_error_test",
                    callbacks=[],
                )

    result = asyncio.run(_run())

    assert isinstance(result, DeliverableDraft)
    assert result.deliverable_type == "chat_reply"
    assert expected_substring in result.content
    assert result.metadata["task"] == "deck"
    assert result.metadata["is_deliverable"] is False
    assert result.metadata["error"] is True


# ==============================================================================
# 8. Tool-Calling Loop & Deterministic Finance Calculators (Upgrades 5 & 6)
# ==============================================================================

def test_pitch_agent_bounded_tool_calling_loop():
    """Verifies bind_tools executes requested tools using their registered `.name`."""
    mock_llm = MagicMock()
    mock_bound_llm = MagicMock()

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "call_slide_fmt_1",
                "name": slide_outline_formatter_tool.name,
                "args": {
                    "raw_notes": "## Problem\n- Manual reporting wastes 10h/week."
                },
            }
        ],
    )
    done_thinking_msg = AIMessage(content="Formatted slide outline ready.")
    mock_bound_llm.ainvoke = AsyncMock(
        side_effect=[tool_call_msg, done_thinking_msg]
    )
    mock_llm.bind_tools.return_value = mock_bound_llm

    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(return_value=_make_pitch_deck())
    mock_llm.with_structured_output.return_value = mock_structured_llm

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="deck"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                return await run_pitch_agent(
                    user_request="Turn my notes into a pitch deck.",
                    workspace_id="ws_tools_1",
                    callbacks=[],
                )

    result = asyncio.run(_run())

    assert result.title == "Acme Seed Pitch Deck"
    assert mock_bound_llm.ainvoke.await_count == 2
    mock_structured_llm.ainvoke.assert_awaited_once()

    final_messages = mock_structured_llm.ainvoke.call_args[0][0]
    tool_messages = [m for m in final_messages if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    assert tool_messages[0].tool_call_id == "call_slide_fmt_1"
    assert tool_messages[0].name == slide_outline_formatter_tool.name
    assert "Formatted 1 slide" in tool_messages[0].content


def test_extract_financial_snapshot_ignores_tam_sam_som_market_numbers():
    """Ensures TAM/SAM/SOM market numbers are never misclassified as expenses or cash."""
    market_only_text = (
        "Our Total Addressable Market (TAM) is $20,000,000, SAM is $5,000,000, "
        "and SOM is $1,200,000 across MENA SaaS."
    )
    assert _extract_financial_snapshot(market_only_text) == {}

    mixed_text = (
        "TAM: $20,000,000, SAM: $5,000,000, SOM: $1,200,000. "
        "Cash balance: $240,000, Monthly burn rate: $20,000, MRR: $5,000, "
        "CAC: $150, LTV: $900."
    )
    snapshot = _extract_financial_snapshot(mixed_text)
    assert snapshot == {
        "cash_balance": 240_000.0,
        "monthly_expenses": 20_000.0,
        "monthly_revenue": 5_000.0,
        "cac": 150.0,
        "ltv": 900.0,
    }


def test_deterministic_finance_calculators_injected_into_prompt():
    """Verifies Salma's calc_runway and calc_unit_economics populate Financials context
    while ignoring TAM/SAM/SOM market numbers."""
    fake_finance_engine = types.ModuleType("app.ai.agents.finance.engine")

    def fake_calc_runway(
        cash_balance: float,
        monthly_burn: float,
        monthly_revenue: float = 0.0,
    ):
        net_burn = monthly_burn - monthly_revenue
        months = round(cash_balance / net_burn, 1)
        return {"runway_months": months, "net_burn": net_burn}

    def fake_calc_unit_economics(
        cac: float,
        ltv: float = 0.0,
        arpu: float = 0.0,
    ):
        ratio = round(ltv / cac, 2)
        return {"ltv_cac_ratio": ratio, "ltv": ltv, "cac": cac}

    fake_finance_engine.calc_runway = fake_calc_runway
    fake_finance_engine.calc_unit_economics = fake_calc_unit_economics

    context_text = (
        "TAM: $20,000,000, SAM: $5,000,000. "
        "Cash balance: $240,000, Monthly burn rate: $20,000, MRR: $5,000, "
        "CAC: $150, LTV: $900."
    )

    with patch.dict(
        sys.modules,
        {"app.ai.agents.finance.engine": fake_finance_engine},
    ):
        notes = _compute_deterministic_finance_notes(context_text)

        assert "Deterministic Runway Calculation:" in notes
        assert "'runway_months': 16.0" in notes
        assert "Deterministic Unit Economics Calculation:" in notes
        assert "'ltv_cac_ratio': 6.0" in notes

        # Also verify run_pitch_agent injects these verified metrics into the prompt
        mock_llm = MagicMock()
        mock_structured_llm = MagicMock()
        mock_structured_llm.ainvoke = AsyncMock(return_value=_make_pitch_deck())
        mock_llm.with_structured_output.return_value = mock_structured_llm

        async def _run():
            with patch(
                "app.ai.agents.pitch.agent._detect_pitch_intent",
                new=AsyncMock(return_value="deck"),
            ):
                with patch(
                    "app.ai.agents.pitch.agent.get_llm",
                    return_value=mock_llm,
                ):
                    return await run_pitch_agent(
                        user_request="Build a pitch deck including our Financials slide.",
                        workspace_id="ws_fin_pitch",
                        business_context=context_text,
                        callbacks=[],
                    )

        asyncio.run(_run())

    sent_messages = mock_structured_llm.ainvoke.call_args[0][0]
    prompt_body = sent_messages[-1].content
    assert "Verified deterministic financial calculations (Salma Finance Engine):" in prompt_body
    assert "'runway_months': 16.0" in prompt_body
    assert "'ltv_cac_ratio': 6.0" in prompt_body


# ==============================================================================
# 9. Real-Time Streaming (`stream_pitch_agent` — Upgrade 4)
# ==============================================================================

def test_stream_pitch_agent_chat_mode_yields_status_tokens_and_result():
    """Verifies stream_pitch_agent yields status, live LLM tokens, and DeliverableDraft result."""
    mock_llm = MagicMock()

    async def fake_astream(messages, config=None):
        yield AIMessage(content="Lead with ")
        yield AIMessage(content="your strongest traction metric.")

    mock_llm.astream = fake_astream

    async def _collect():
        events = []
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="chat"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                async for ev in stream_pitch_agent(
                    user_request="How should I open my seed pitch?",
                    workspace_id="ws_stream_chat",
                    callbacks=[],
                ):
                    events.append(ev)
        return events

    events = asyncio.run(_collect())

    status_stages = [
        ev["data"]["stage"] for ev in events if ev["event"] == "status"
    ]
    tokens = [ev["data"]["text"] for ev in events if ev["event"] == "token"]
    results = [ev["data"] for ev in events if ev["event"] == "result"]

    assert "rag" in status_stages
    assert "thinking" in status_stages
    assert tokens == ["Lead with ", "your strongest traction metric."]
    assert len(results) == 1
    assert isinstance(results[0], DeliverableDraft)
    assert results[0].deliverable_type == "chat_reply"
    assert results[0].content == "Lead with your strongest traction metric."


def test_stream_pitch_agent_deck_mode_streams_deliverable_and_resets_ctx():
    """Verifies stream_pitch_agent streams structured deck chunks and resets workspace ctx."""
    mock_llm = MagicMock()
    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(return_value=_make_pitch_deck())
    mock_llm.with_structured_output.return_value = mock_structured_llm

    temp_ws_ctx: ContextVar[str | None] = ContextVar(
        "active_workspace_id_ctx", default=None
    )
    rag_module = importlib.import_module("app.ai.tools.rag_tool")

    async def _collect():
        events = []
        with patch.object(
            rag_module,
            "active_workspace_id_ctx",
            temp_ws_ctx,
            create=True,
        ):
            with patch(
                "app.ai.agents.pitch.agent._detect_pitch_intent",
                new=AsyncMock(return_value="deck"),
            ):
                with patch(
                    "app.ai.agents.pitch.agent.get_llm",
                    return_value=mock_llm,
                ):
                    async for ev in stream_pitch_agent(
                        user_request="Create a seed pitch deck.",
                        workspace_id="ws_stream_deck",
                        callbacks=[],
                    ):
                        events.append(ev)
        return events

    events = asyncio.run(_collect())

    tokens = [ev["data"]["text"] for ev in events if ev["event"] == "token"]
    results = [ev["data"] for ev in events if ev["event"] == "result"]

    assert "".join(tokens).strip() == (
        "# Acme Seed Pitch Deck\n\nAutomating reporting for growing teams."
    )
    assert len(results) == 1
    assert isinstance(results[0], DeliverableDraft)
    assert results[0].deliverable_type == DeliverableType.PITCH_DECK.value
    assert results[0].metadata["task"] == "deck"
    assert temp_ws_ctx.get() is None


# ==============================================================================
# 10. Conversation History, Chat Upsell & LangGraph Node Execution
# ==============================================================================

def test_pitch_agent_includes_conversation_history():
    """Verifies prior conversation messages are included in the LLM prompt."""
    mock_llm = MagicMock()
    mock_structured_llm = MagicMock()
    mock_structured_llm.ainvoke = AsyncMock(return_value=_make_pitch_deck())
    mock_llm.with_structured_output.return_value = mock_structured_llm

    history = [
        HumanMessage(content="Our current MRR is $12,000 across 40 customers."),
        AIMessage(content="Noted. I will include your $12,000 MRR in the traction slide."),
    ]

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="deck"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                return await run_pitch_agent(
                    user_request="Update slide 5 with those traction numbers.",
                    workspace_id="test_workspace_123",
                    conversation_history=history,
                    callbacks=[],
                )

    asyncio.run(_run())

    mock_structured_llm.ainvoke.assert_awaited_once()
    sent_messages = mock_structured_llm.ainvoke.call_args[0][0]

    assert isinstance(sent_messages[0], SystemMessage)
    assert any(
        isinstance(msg, HumanMessage)
        and "Our current MRR is $12,000 across 40 customers." in msg.content
        for msg in sent_messages
    )
    assert any(
        isinstance(msg, AIMessage)
        and "Noted. I will include your $12,000 MRR in the traction slide."
        in msg.content
        for msg in sent_messages
    )
    assert isinstance(sent_messages[-1], HumanMessage)
    assert "Update slide 5 with those traction numbers." in sent_messages[-1].content


@pytest.mark.parametrize(
    "cross_domain_prompt",
    [
        "Can you build a financial model and calculate CAC?",
        "محتاج اعمل نموذج مالي واحسب تكلفة العميل ومعدل الحرق",
    ],
)
def test_check_specialist_availability_resolves_from_supervisor_module(
    cross_domain_prompt,
):
    """Verifies English & Arabic specialist tool lookup in supervisor.py."""
    expected_upsell = {
        "agent": "salma_finance",
        "title": "Financial Modeling Specialist",
        "description": "Build a full CAC and runway model.",
    }

    fake_specialist_tool = MagicMock()
    fake_specialist_tool.name = "check_specialist_availability"
    fake_specialist_tool.ainvoke = AsyncMock(
        return_value={"marketplace_upsell": expected_upsell}
    )

    fake_tools_module = types.ModuleType("app.ai.tools")
    fake_supervisor_module = types.ModuleType("app.ai.orchestration.supervisor")
    fake_supervisor_module.SPECIALIST_SHARED_TOOLS = [fake_specialist_tool]

    with patch.dict(
        sys.modules,
        {
            "app.ai.tools": fake_tools_module,
            "app.ai.orchestration.supervisor": fake_supervisor_module,
        },
    ):
        card = asyncio.run(
            _check_specialist_availability(
                cross_domain_prompt,
                invoke_config={"callbacks": []},
            )
        )

    assert card == expected_upsell
    fake_specialist_tool.ainvoke.assert_awaited_once_with(
        {"query": cross_domain_prompt},
        config={"callbacks": []},
    )


def test_pitch_agent_chat_mode_and_specialist_upsell():
    """Verifies chat mode returns chat_reply and attaches marketplace_upsell."""
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(
        return_value=AIMessage(
            content="Focus on clear unit economics before modeling CAC."
        )
    )
    upsell_card = {
        "agent": "finance",
        "title": "Financial Modeling Specialist",
        "description": "Build a full CAC and runway financial model.",
    }

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="chat"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                with patch(
                    "app.ai.agents.pitch.agent._check_specialist_availability",
                    new=AsyncMock(return_value=upsell_card),
                ) as mock_upsell:
                    result = await run_pitch_agent(
                        user_request="How do I calculate CAC and burn rate?",
                        workspace_id="test_workspace_123",
                        callbacks=[],
                    )
                    return result, mock_upsell

    result, mock_upsell = asyncio.run(_run())

    assert isinstance(result, DeliverableDraft)
    assert result.deliverable_type == "chat_reply"
    assert result.content == "Focus on clear unit economics before modeling CAC."
    assert result.metadata["task"] == "chat"
    assert result.metadata["is_deliverable"] is False
    assert result.metadata["marketplace_upsell"] == upsell_card
    mock_upsell.assert_awaited_once()
    mock_llm.with_structured_output.assert_not_called()


def test_pitch_node_chat_execution():
    """Verifies LangGraph pitch_node sets active_agent and leaves deliverables empty on chat."""
    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(
        return_value=AIMessage(
            content="Keep your elevator pitch under 30 seconds and lead with the problem."
        )
    )

    state = {
        "workspace_id": "workspace_langgraph_1",
        "messages": [
            HumanMessage(content="How long should my elevator pitch be?"),
        ],
        "callbacks": [],
    }

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="chat"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                return await pitch_node(state)

    update = asyncio.run(_run())

    assert update["active_agent"] == "pitch"
    assert update["delegated_agents"] == ["pitch"]
    assert update["deliverable"] is None
    assert update["deliverables"] == []
    assert update["marketplace_upsell"] is None
    assert len(update["messages"]) == 1
    assert isinstance(update["messages"][0], AIMessage)
    assert (
        update["messages"][0].content
        == "Keep your elevator pitch under 30 seconds and lead with the problem."
    )


def test_pitch_node_orchestrator_state_and_deliverable():
    """Verifies pitch_node maps OrchestratorState keys, strips supervisor SystemMessage,
    forwards RunnableConfig callbacks, and populates singular deliverable."""
    mock_llm = MagicMock()
    mock_structured_llm = MagicMock()
    deck_fixture = _make_pitch_deck()
    mock_structured_llm.ainvoke = AsyncMock(return_value=deck_fixture)
    mock_llm.with_structured_output.return_value = mock_structured_llm

    mock_callback = MagicMock()
    orchestrator_state = {
        "workspace_id": "ws_orchestrator_42",
        "brand_context": "Acme builds automated reporting software for SaaS teams.",
        "memories_context": "Keep positioning sharp, quantified, and investor-grade.",
        "messages": [
            SystemMessage(content="You are Alex, the AI Cofounder & Supervisor."),
            HumanMessage(content="We just closed 40 B2B customers."),
            AIMessage(content="Great traction milestone."),
            HumanMessage(content="Create an investor pitch deck for our seed round."),
        ],
    }

    async def _run():
        with patch(
            "app.ai.agents.pitch.agent._detect_pitch_intent",
            new=AsyncMock(return_value="deck"),
        ):
            with patch(
                "app.ai.agents.pitch.agent.get_llm",
                return_value=mock_llm,
            ):
                return await pitch_node(
                    orchestrator_state,
                    config={"callbacks": [mock_callback]},
                )

    update = asyncio.run(_run())

    assert update["active_agent"] == "pitch"
    assert update["delegated_agents"] == ["pitch"]
    assert isinstance(update["deliverable"], dict)
    assert update["deliverable"]["title"] == "Acme Seed Pitch Deck"
    assert update["deliverable"]["metadata"]["task"] == "deck"
    assert len(update["deliverables"]) == 1
    assert isinstance(update["deliverables"][0], DeliverableDraft)

    mock_structured_llm.ainvoke.assert_awaited_once()
    sent_messages = mock_structured_llm.ainvoke.call_args[0][0]
    invoke_cfg = mock_structured_llm.ainvoke.call_args.kwargs["config"]

    assert invoke_cfg == {"callbacks": [mock_callback]}
    assert not any(
        "You are Alex, the AI Cofounder & Supervisor." in getattr(m, "content", "")
        for m in sent_messages
    )
    assert any(
        isinstance(m, HumanMessage)
        and "We just closed 40 B2B customers." in m.content
        for m in sent_messages
    )
    final_prompt = sent_messages[-1].content
    assert "Acme builds automated reporting software for SaaS teams." in final_prompt
    assert "Keep positioning sharp, quantified, and investor-grade." in final_prompt


# ==============================================================================
# 11. Pitch Agent Input Validation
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