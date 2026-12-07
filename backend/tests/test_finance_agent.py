"""
Unit Tests for the Financial Analyst Agent (Salma)
--------------------------------------------------
Covers the deterministic engine, the number guardrails, the LangChain tools,
and the full LangGraph workflow with a fake LLM (no API key or network needed).
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.ai.agents.finance.agent import _FinanceIntent, _keyword_task, finance_node, run_finance_agent
from app.ai.agents.finance.config import FinanceAgentConfig
from app.ai.agents.finance.engine import (
    EngineError,
    calc_break_even,
    calc_funding_requirement,
    calc_runway,
    calc_unit_economics,
    compute_analysis,
    missing_inputs,
    project_cash_flow,
)
from app.ai.agents.finance.guardrails import extract_numbers, unsupported_numbers, verify_extracted_inputs
from app.ai.agents.finance.schemas import FinancialInputs, FundingEvent, HireEvent
from app.ai.agents.finance.tools import (
    finance_break_even_tool,
    finance_forecast_tool,
    finance_runway_tool,
    finance_unit_economics_tool,
    search_finance_knowledge,
)
from app.enums.deliverable_type import DeliverableType


FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "finance_synthetic_startups.json").read_text(encoding="utf-8"))
NO_RAG = FinanceAgentConfig(enable_rag=False)


# ==============================================================================
# 1. Engine: runway
# ==============================================================================

@pytest.mark.parametrize("startup", FIXTURES["startups"], ids=lambda s: s["startup_id"])
def test_runway_on_synthetic_startups(startup):
    result = calc_runway(startup["cash_balance"], startup["monthly_expenses"], startup["monthly_revenue"])
    expected = startup["expected"]
    assert result.net_burn_monthly == expected["net_burn_monthly"]
    assert result.runway_months == expected["runway_months"]
    assert result.status == expected["status"]


def test_runway_thresholds():
    assert calc_runway(2000, 1000).status == "critical"      # 2 months
    assert calc_runway(4000, 1000).status == "warning"       # 4 months
    assert calc_runway(-500, 1000).status == "out_of_cash"
    assert calc_runway(-500, 1000).runway_months == 0.0


def test_runway_rejects_negative_expenses():
    with pytest.raises(EngineError):
        calc_runway(1000, -1)


# ==============================================================================
# 2. Engine: unit economics and break-even
# ==============================================================================

def test_unit_economics_with_known_cac():
    ue = calc_unit_economics(50, 80, 5, cac=200)
    assert ue.contribution_per_customer_monthly == 40
    assert ue.avg_customer_lifetime_months == 20
    assert ue.ltv == 800
    assert ue.ltv_to_cac == 4
    assert ue.payback_months == 5
    assert ue.health == "healthy"


def test_unit_economics_derives_cac_from_spend():
    ue = calc_unit_economics(50, 80, 5, sales_marketing_spend=10000, new_customers=50)
    assert ue.cac == 200
    assert ue.ltv_to_cac == 4


def test_unit_economics_flags_unsustainable_ratio():
    assert calc_unit_economics(20, 50, 10, cac=200).health == "unsustainable"


def test_unit_economics_without_cac_leaves_ratio_empty():
    ue = calc_unit_economics(50, 80, 5)
    assert ue.cac is None and ue.ltv_to_cac is None and ue.payback_months is None
    assert ue.health == "unknown"


def test_unit_economics_zero_churn_is_undefined():
    with pytest.raises(EngineError):
        calc_unit_economics(50, 80, 0)


def test_break_even_basic_and_rounding_up():
    be = calc_break_even(10000, 50, 30)
    assert be.contribution_per_unit == 20
    assert be.contribution_margin_pct == 40
    assert be.break_even_units == 500
    assert be.break_even_revenue == 25000
    assert calc_break_even(10001, 50, 30).break_even_units == 501


def test_break_even_revenue_matches_whole_units():
    # Riwaq Top: 20,000 fixed, sells for 900, costs 150 -> 26.7 rounds up to 27 tops = 24,300 EGP (not 24,000).
    be = calc_break_even(20000, 900, 150)
    assert be.break_even_units == 27
    assert be.break_even_revenue == 24300 == be.break_even_units * be.price_per_unit


def test_break_even_impossible_when_price_below_cost():
    with pytest.raises(EngineError):
        calc_break_even(10000, 30, 30)


# ==============================================================================
# 3. Engine: projection, scenarios, funding
# ==============================================================================

def test_projection_first_two_months_by_hand():
    inputs = FinancialInputs(cash_balance=10000, monthly_revenue=1000, revenue_growth_pct_monthly=10,
                             gross_margin_pct=50, monthly_expenses=2000)
    s = project_cash_flow(inputs, months=2)
    m1, m2 = s.months
    assert (m1.revenue, m1.cogs, m1.gross_profit, m1.operating_cash_flow, m1.closing_cash) == (1000, 500, 500, -1500, 8500)
    assert (m2.revenue, m2.gross_profit, m2.closing_cash) == (1100, 550, 7050)


def test_projection_hires_funding_and_cash_out():
    inputs = FinancialInputs(
        cash_balance=3000, monthly_revenue=0, monthly_expenses=1000,
        planned_hires=[HireEvent(month=3, monthly_cost=1000)],
        funding_events=[FundingEvent(month=4, amount=5000)],
    )
    s = project_cash_flow(inputs, months=5)
    assert [m.operating_expenses for m in s.months] == [1000, 1000, 2000, 2000, 2000]
    assert [m.closing_cash for m in s.months] == [2000, 1000, -1000, 2000, 0]
    assert s.cash_out_month == 3
    assert s.min_cash == -1000 and s.min_cash_month == 3


def test_projection_pre_revenue_launch():
    inputs = FinancialInputs(cash_balance=50000, monthly_revenue=0, monthly_expenses=2000,
                             launch_month=3, launch_revenue=1000, revenue_growth_pct_monthly=20)
    revenues = [m.revenue for m in project_cash_flow(inputs, months=4).months]
    assert revenues == [0, 0, 1000, 1200]


def test_scenarios_are_ordered():
    inputs = FinancialInputs(cash_balance=100000, monthly_revenue=10000, revenue_growth_pct_monthly=8,
                             gross_margin_pct=70, monthly_expenses=15000, currency="USD")
    analysis = compute_analysis("forecast", inputs, NO_RAG)
    ending = {s.name: s.ending_cash for s in analysis.scenarios}
    assert ending["optimistic"] > ending["expected"] > ending["pessimistic"]
    assert analysis.metrics["finance.recommended_raise"] is not None


def test_funding_requirement_for_constant_burn():
    inputs = FinancialInputs(cash_balance=15000, monthly_revenue=0, monthly_expenses=2500)
    expected = project_cash_flow(inputs, months=12)
    funding = calc_funding_requirement(expected, current_cash=15000, target_runway_months=18)
    assert funding.avg_monthly_burn == 2500
    assert funding.cash_needed_for_target == 45000
    assert funding.recommended_raise == 30000
    assert funding.shortfall_within_horizon == 15000


def test_funding_covers_cash_gap_when_growth_recovers():
    inputs = FinancialInputs(cash_balance=600000, monthly_revenue=40000, revenue_growth_pct_monthly=8,
                             gross_margin_pct=70, monthly_expenses=95000)
    analysis = compute_analysis("forecast", inputs, NO_RAG)
    expected = analysis.scenario("expected")
    assert expected.cash_out_month == 12 and expected.ending_cash > 0  # dips below zero, then recovers
    assert analysis.funding.recommended_raise == analysis.funding.shortfall_within_horizon > 0
    assert "runs out of cash in month 12" in analysis.funding.basis


def test_llm_null_lists_are_accepted():
    # Groq validates tool calls against this schema server-side; null must be allowed (bug seen live).
    schema = FinancialInputs.model_json_schema()
    for field in ("planned_hires", "funding_events"):
        types = [option.get("type") for option in schema["properties"][field].get("anyOf", [])]
        assert "null" in types
    inputs = FinancialInputs.model_validate({"cash_balance": 20000, "planned_hires": None, "funding_events": None})
    assert inputs.planned_hires == [] and inputs.funding_events == []


def test_missing_inputs_rules():
    assert missing_inputs("runway", FinancialInputs()) == ["cash_balance", "monthly_expenses"]
    growing = FinancialInputs(cash_balance=1, monthly_expenses=1, monthly_revenue=500)
    assert missing_inputs("forecast", growing) == ["revenue_growth_pct_monthly", "gross_margin_pct"]
    pre_revenue = FinancialInputs(cash_balance=1, monthly_expenses=1, monthly_revenue=0)
    assert missing_inputs("forecast", pre_revenue) == []


def test_forecast_runway_matches_month_one_burn():
    inputs = FinancialInputs(cash_balance=600000, monthly_revenue=40000, revenue_growth_pct_monthly=8,
                             gross_margin_pct=70, monthly_expenses=95000, forecast_months=6)
    analysis = compute_analysis("forecast", inputs, NO_RAG)
    month_one = analysis.scenario("expected").months[0]
    assert analysis.runway.net_burn_monthly == -month_one.operating_cash_flow == 67000


def test_compute_analysis_records_assumptions():
    analysis = compute_analysis("runway", FinancialInputs(cash_balance=1000, monthly_expenses=500), NO_RAG)
    joined = " ".join(analysis.assumptions)
    assert "No currency" in joined and "pre-revenue" in joined
    assert analysis.metrics["finance.runway_months"] == 2.0
    assert analysis.warnings  # critical runway warning


# ==============================================================================
# 4. Guardrails
# ==============================================================================

def test_extract_numbers_handles_formats():
    nums = extract_numbers("cash 45k, burn 9,500, raise 1.2M and ٤٥ ألف")
    for value in (45000, 9500, 1200000, 45000):
        assert value in nums


def test_verify_extracted_inputs_drops_invented_values():
    extracted = FinancialInputs(cash_balance=50000, monthly_expenses=9500, monthly_revenue=8000)
    clean, dropped = verify_extracted_inputs(extracted, "We spend 9,500 a month and make 8k.")
    assert clean.cash_balance is None
    assert clean.monthly_expenses == 9500 and clean.monthly_revenue == 8000
    assert dropped == ["cash_balance"]


def test_unsupported_numbers_detects_invention():
    allowed = {13.3, 1500.0, 20000.0}
    assert unsupported_numbers("Runway is 13.3 months with 1,500 burn.", allowed) == []
    assert unsupported_numbers("Runway is 24.7 months.", allowed) == [24.7]
    assert unsupported_numbers("About 13 months, burning 1.5k a month.", allowed) == []
    assert unsupported_numbers("Raise 3M now.", allowed) == [3000000.0]


# ==============================================================================
# 5. LangChain tools and knowledge base
# ==============================================================================

def test_tools_return_engine_results():
    assert finance_runway_tool.invoke({"cash_balance": 20000, "monthly_expenses": 9500, "monthly_revenue": 8000})["runway_months"] == 13.3
    assert finance_unit_economics_tool.invoke({"arpu": 50, "gross_margin_pct": 80, "churn_rate_pct_monthly": 5, "cac": 200})["ltv"] == 800
    assert "error" in finance_break_even_tool.invoke({"fixed_costs_monthly": 1, "price_per_unit": 5, "variable_cost_per_unit": 9})
    forecast = finance_forecast_tool.invoke({"inputs": {"cash_balance": 15000, "monthly_revenue": 0, "monthly_expenses": 2500}})
    assert len(forecast["scenarios"]) == 3


def test_knowledge_search_finds_runway():
    hits = search_finance_knowledge("what is runway and burn rate")
    assert hits and any("Runway" in h["heading"] or "Burn" in h["heading"] for h in hits)


def test_every_knowledge_section_is_sourced_or_labelled():
    from app.ai.agents.finance.tools import _load_kb_sections
    sections = [s for s in _load_kb_sections() if not s["text"].startswith("# ")]
    assert len(sections) >= 15
    for section in sections:
        text = section["text"]
        assert "Source:" in text or "Sources:" in text or "Basis:" in text, f"{section['source']}: {section['heading']}"
        for line in text.splitlines():
            if line.startswith(("Source:", "Sources:")):
                assert "https://" in line, f"source line without a link: {section['heading']}"


def test_report_uses_asterisk_italics_only():
    # The frontend parser renders *italic* but shows _underscores_ literally (seen on the live site).
    from app.ai.agents.finance.report import render_report
    report = render_report(compute_analysis("runway", FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000), NO_RAG))
    footer = report.strip().splitlines()[-1]
    assert footer.startswith("*Every number") and footer.endswith("advice.*")
    assert "_Every" not in report


def test_keyword_task_fallback():
    assert _keyword_task("what's our break-even point?", {}) == "break_even"
    assert _keyword_task("كام شهر الكاش هيخلص", {}) == "runway"
    assert _keyword_task("help", {"arpu": 10, "churn_rate_pct_monthly": 3}) == "unit_economics"


# ==============================================================================
# 6. Full agent workflow with a fake LLM
# ==============================================================================

class FakeLLM:
    """Stands in for the LLMFactory result: structured outputs + a plain chat reply."""

    def __init__(self, task: str = "runway", extracted: Optional[FinancialInputs] = None, text: str = "OK"):
        self.task = task
        self.extracted = extracted or FinancialInputs()
        self.text = text
        self.calls: list = []

    def with_structured_output(self, schema: Any) -> "FakeLLM._Structured":
        return FakeLLM._Structured(self, schema)

    async def ainvoke(self, messages: Any) -> AIMessage:
        self.calls.append("chat")
        return AIMessage(content=self.text)

    class _Structured:
        def __init__(self, parent: "FakeLLM", schema: Any):
            self.parent, self.schema = parent, schema

        async def ainvoke(self, messages: Any) -> Any:
            self.parent.calls.append(self.schema.__name__)
            if self.schema is _FinanceIntent:
                return _FinanceIntent(task=self.parent.task)
            return self.parent.extracted


def _run(fake: Any, **kwargs) -> Any:
    factory = fake if callable(fake) and not isinstance(fake, FakeLLM) else (lambda **_: fake)
    with patch("app.ai.agents.finance.agent.get_llm", side_effect=factory):
        return asyncio.run(run_finance_agent(workspace_id="ws_test", config=NO_RAG, **kwargs))


def test_agent_runway_end_to_end():
    fake = FakeLLM(
        task="runway",
        extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000, currency="EGP"),
        text="You burn 1,500 EGP a month, so you have about 13.3 months of runway.",
    )
    res = _run(fake, user_message="We have 20k EGP in the bank, spend 9,500 a month and make 8,000. What's our runway?")
    assert res.status == "done" and res.task == "runway"
    assert res.metrics["finance.runway_months"] == 13.3
    assert res.reply.startswith("You burn 1,500")
    assert res.deliverable.deliverable_type == DeliverableType.FINANCIAL_MODEL.value
    assert res.deliverable.metadata["explanation_source"] == "llm"
    assert "13.3 months" in res.deliverable.content
    assert res.follow_up_suggestions


def test_agent_rejects_explanation_with_invented_numbers():
    fake = FakeLLM(
        task="runway",
        extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000),
        text="Great news, you have 24.7 months of runway!",
    )
    res = _run(fake, user_message="cash 20000, expenses 9500, revenue 8000. runway?")
    assert res.deliverable.metadata["explanation_source"] == "fallback"
    assert "24.7" not in res.reply and "13.3" in res.reply


def test_agent_drops_invented_extraction_and_asks():
    fake = FakeLLM(task="runway", extracted=FinancialInputs(cash_balance=50000, monthly_expenses=9500))
    res = _run(fake, user_message="We spend 9500 a month. How long will our money last?")
    assert res.status == "needs_input"
    assert res.missing_inputs == ["cash_balance"]
    assert "cash" in res.questions[0].lower()
    assert res.deliverable is None


def test_agent_asks_in_arabic_without_extraction_call():
    fake = FakeLLM(task="runway")
    res = _run(fake, user_message="عايزة أعرف الرن واي بتاعنا")
    assert res.status == "needs_input"
    assert any("الكاش" in q for q in res.questions)
    assert "FinancialInputs" not in fake.calls  # no numbers in the text, so no extraction call


def test_agent_uses_form_inputs_and_forced_task():
    fake = FakeLLM(text="You need 500 units a month to break even.")
    res = _run(
        fake,
        user_message="Calculate my break-even",
        task="break_even",
        financial_inputs={"fixed_costs_monthly": 10000, "price_per_unit": 50, "variable_cost_per_unit": 30, "currency": "USD"},
    )
    assert res.status == "done"
    assert res.metrics["finance.break_even_units"] == 500
    assert "_FinanceIntent" not in fake.calls  # task was forced


def test_form_inputs_do_not_erase_text_values():
    fake = FakeLLM(
        task="forecast",
        extracted=FinancialInputs(
            data_status="actual",
            planned_hires=[HireEvent(month=3, monthly_cost=30000)],
        ),
        text="Forecast ready.",
    )
    res = _run(
        fake,
        user_message="These are actual numbers from our books. We hire an engineer in month 3 at 30000.",
        financial_inputs={"cash_balance": 600000, "monthly_revenue": 0, "monthly_expenses": 95000},
    )
    assert res.analysis.inputs.data_status == "actual"
    assert len(res.analysis.inputs.planned_hires) == 1
    assert res.analysis.inputs.cash_balance == 600000


def test_extraction_retries_once_after_rejected_call():
    class FlakyLLM(FakeLLM):
        def with_structured_output(self, schema):
            structured = super().with_structured_output(schema)
            if schema is not FinancialInputs:
                return structured
            parent = self

            class _Flaky:
                async def ainvoke(self, messages):
                    parent.calls.append("attempt")
                    if parent.calls.count("attempt") == 1:
                        raise RuntimeError("400 tool_use_failed")
                    return parent.extracted
            return _Flaky()

    fake = FlakyLLM(task="runway", extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000),
                    text="About 13.3 months.")
    res = _run(fake, user_message="cash 20000, expenses 9500, revenue 8000. runway?")
    assert res.status == "done" and res.metrics["finance.runway_months"] == 13.3
    assert fake.calls.count("attempt") == 2


def test_agent_survives_llm_outage_with_form_inputs():
    def broken(**_):
        raise RuntimeError("Groq is down")

    res = _run(
        broken,
        user_message="What is our runway?",
        financial_inputs={"cash_balance": 15000, "monthly_expenses": 2500, "monthly_revenue": 0},
    )
    assert res.status == "done" and res.task == "runway"
    assert res.deliverable.metadata["explanation_source"] == "fallback"
    assert "6 months" in res.reply


def test_agent_reports_undefined_maths_as_a_finding():
    res = _run(
        FakeLLM(),
        user_message="break-even please",
        task="break_even",
        financial_inputs={"fixed_costs_monthly": 10000, "price_per_unit": 20, "variable_cost_per_unit": 25},
    )
    assert res.status == "done" and res.deliverable is None
    assert "can't complete" in res.reply


def test_agent_forecast_with_hires_and_funding():
    fake = FakeLLM(task="forecast", text="Here is your forecast.")
    res = _run(
        fake,
        user_message="Build my 12 month forecast",
        financial_inputs={
            "cash_balance": 60000, "monthly_revenue": 5000, "revenue_growth_pct_monthly": 10,
            "gross_margin_pct": 75, "monthly_expenses": 9000, "forecast_months": 12, "currency": "USD",
            "planned_hires": [{"month": 4, "monthly_cost": 3000, "role": "Engineer"}],
            "funding_events": [{"month": 6, "amount": 50000, "source": "Seed"}],
        },
    )
    assert res.status == "done" and res.task == "forecast"
    content = res.deliverable.content
    assert "## Scenarios" in content and "Expected case, month by month" in content
    assert "Hire from month 4 (Engineer)" in content
    assert len(res.analysis.scenario("expected").months) == 12


def test_agent_concept_question():
    fake = FakeLLM(task="concept", text="Runway is how many months your cash lasts at the current burn.")
    res = _run(fake, user_message="What is runway?")
    assert res.status == "done" and res.task == "concept"
    assert res.deliverable is None
    assert "Runway is" in res.reply


def test_agent_requires_workspace():
    with pytest.raises(ValueError):
        asyncio.run(run_finance_agent(user_message="runway?", workspace_id=" "))


def test_finance_node_contract():
    fake = FakeLLM(
        task="runway",
        extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000),
        text="About 13.3 months.",
    )
    state = {
        "workspace_id": "ws_test",
        "messages": [HumanMessage(content="cash 20000, expenses 9500, revenue 8000 - runway?")],
        "deliverables": [],
    }
    with patch("app.ai.agents.finance.agent.get_llm", side_effect=lambda **_: fake), \
         patch("app.ai.agents.finance.agent.finance_config", NO_RAG):
        out = asyncio.run(finance_node(state))
    assert out["active_agent"] == "finance"
    assert out["messages"][0].name == "Salma"
    assert len(out["deliverables"]) == 1


# ==============================================================================
# 7. Streaming (verified sentence-by-sentence) and upsells
# ==============================================================================

from langchain_core.messages import AIMessageChunk  # noqa: E402

from app.ai.agents.finance.agent import stream_finance_agent  # noqa: E402


class StreamingFakeLLM(FakeLLM):
    """FakeLLM that also streams its text in small chunks, like a real chat model."""

    async def astream(self, messages, config=None):
        self.calls.append("stream")
        for i in range(0, len(self.text), 7):
            yield AIMessageChunk(content=self.text[i:i + 7])


def _stream(fake, **kwargs):
    async def collect():
        events = []
        with patch("app.ai.agents.finance.agent.get_llm", side_effect=lambda **_: fake):
            async for ev in stream_finance_agent(workspace_id="ws_test", config=NO_RAG, **kwargs):
                events.append(ev)
        return events
    return asyncio.run(collect())


def test_stream_emits_stages_then_verified_tokens_then_result():
    fake = StreamingFakeLLM(
        task="runway",
        extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000, currency="EGP"),
        text="You burn 1,500 EGP a month. That gives you about 13.3 months of runway.\nCut costs first.",
    )
    events = _stream(fake, user_message="We have 20k EGP, spend 9,500 a month and make 8,000. Runway?")
    kinds = [e["event"] for e in events]
    assert kinds[0] == "status" and kinds[-1] == "result"
    stages = [e["data"]["stage"] for e in events if e["event"] == "status"]
    assert stages == ["finance_classify", "finance_extract_inputs", "finance_compute", "finance_explain"]
    streamed = "".join(e["data"]["text"] for e in events if e["event"] == "token")
    result = events[-1]["data"]
    assert streamed.strip() == result.reply == fake.text
    assert result.metrics["finance.runway_months"] == 13.3
    assert result.deliverable.metadata["explanation_source"] == "llm"
    assert "stream" in fake.calls


def test_stream_never_shows_an_invented_number():
    fake = StreamingFakeLLM(
        task="runway",
        extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500, monthly_revenue=8000),
        text="Your burn is 1,500 a month. Great news, you have 24.7 months of runway! Keep going.",
    )
    events = _stream(fake, user_message="cash 20000, expenses 9500, revenue 8000. runway?")
    tokens = [e["data"]["text"] for e in events if e["event"] == "token"]
    assert tokens and not any("24.7" in t for t in tokens)
    assert tokens[0].startswith("Your burn is 1,500")       # verified sentence was shown
    result = events[-1]["data"]
    assert result.deliverable.metadata["explanation_source"] == "fallback"
    assert "13.3" in result.reply and "24.7" not in result.reply


def test_stream_needs_input_and_arabic():
    events = _stream(StreamingFakeLLM(task="runway"), user_message="عايزة أعرف الرن واي بتاعنا")
    result = events[-1]["data"]
    assert result.status == "needs_input"
    assert "".join(e["data"]["text"] for e in events if e["event"] == "token").strip() == result.reply.strip()


def test_stream_concept_answer_streams_tokens():
    fake = StreamingFakeLLM(task="concept", text="Runway is how many months your cash lasts.")
    events = _stream(fake, user_message="What is runway?")
    assert sum(1 for e in events if e["event"] == "token") > 1
    assert events[-1]["data"].reply == fake.text


def _with_hired_roles(roles):
    from app.ai.orchestration.routing import active_hired_roles_ctx
    return active_hired_roles_ctx, active_hired_roles_ctx.set(roles)


def test_forecast_suggests_youssef_when_not_hired():
    ctx, token = _with_hired_roles({"financial_analyst"})
    try:
        res = _run(FakeLLM(text="Forecast ready."), user_message="Build my forecast", task="forecast",
                   financial_inputs={"cash_balance": 60000, "monthly_revenue": 0, "monthly_expenses": 9000})
    finally:
        ctx.reset(token)
    assert len(res.marketplace_upsells) == 1
    card = res.marketplace_upsells[0]
    assert card["agent_name"] == "Youssef" and card["specialist_role"] == "pitch" and card["reason"]


def test_hired_teammate_becomes_a_follow_up_not_a_card():
    ctx, token = _with_hired_roles({"financial_analyst", "pitch_advisor"})
    try:
        res = _run(FakeLLM(text="Forecast ready."), user_message="Build my forecast", task="forecast",
                   financial_inputs={"cash_balance": 60000, "monthly_revenue": 0, "monthly_expenses": 9000})
    finally:
        ctx.reset(token)
    assert res.marketplace_upsells == []
    assert res.follow_up_suggestions[0].startswith("Ask Youssef")


def test_no_upsell_outside_the_platform():
    res = _run(FakeLLM(text="Forecast ready."), user_message="Build my forecast", task="forecast",
               financial_inputs={"cash_balance": 60000, "monthly_revenue": 0, "monthly_expenses": 9000})
    assert res.marketplace_upsells == []


def test_shared_number_parsing_matches_youssef():
    from app.ai.agents.pitch.agent import _extract_financial_snapshot
    text = "Cash balance: ٢٠ ألف, monthly burn 9.5k, MRR 8,000"
    snap = _extract_financial_snapshot(text)
    assert snap == {"cash_balance": 20000.0, "monthly_expenses": 9500.0, "monthly_revenue": 8000.0}
    for value in snap.values():
        assert value in extract_numbers(text)  # Salma reads the same figures from the same text


# ==============================================================================
# 8. "Save this to Notion" in Salma's chat
# ==============================================================================

from app.ai.agents.finance.notion_export import is_save_request  # noqa: E402


def test_save_request_detection():
    for text in ["save this to Notion", "Export the report to notion please", "save it",
                 "احفظ التقرير في نوشن", "احفظه", "ابعته على Notion"]:
        assert is_save_request(text), text
    for text in ["What is runway?", "We have 20k, save me some runway", "export costs are 5000 a month",
                 "how do I save money", "عندنا ٢٠ ألف، احفظ الرقم ده في نوشن"]:
        assert not is_save_request(text), text


def _save_patch(reply="Saved **[FIN-1] Runway** to Notion: https://notion.so/x"):
    return patch("app.ai.agents.finance.agent.save_latest_report_to_notion",
                 AsyncMock(return_value=(reply, {"title": "[FIN-1] Runway", "url": "https://notion.so/x"})))


def test_save_to_notion_skips_the_llm_and_uses_the_saved_report():
    fake = FakeLLM()
    with _save_patch() as saver:
        res = _run(fake, user_message="save this to Notion", conversation_id="conv_1")
    saver.assert_awaited_once_with("ws_test", "conv_1", "en")
    assert "notion.so/x" in res.reply and res.status == "done" and res.deliverable is None
    assert fake.calls == []


def test_save_request_without_a_chat_runs_normally():
    res = _run(FakeLLM(task="concept", text="Notion is a notes app."), user_message="save this to Notion")
    assert "notion.so" not in res.reply


def test_stream_save_to_notion():
    with _save_patch():
        events = _stream(StreamingFakeLLM(), user_message="احفظه", conversation_id="conv_1")
    assert [e["event"] for e in events] == ["status", "token", "result"]
    assert events[-1]["data"].reply == events[1]["data"]["text"]


def _fake_deliverable_model(deliv):
    from unittest.mock import MagicMock
    model = MagicMock()
    model.find.return_value.sort.return_value.first_or_none = AsyncMock(return_value=deliv)
    return model


def test_notion_export_saves_and_records_the_link():
    from types import SimpleNamespace
    from app.ai.agents.finance.notion_export import save_latest_report_to_notion
    deliv = SimpleNamespace(tracking_code="FIN-2", title="Runway analysis", synced_external_url=None,
                            synced_integration=None, save=AsyncMock())
    sync = AsyncMock(return_value={"synced": True, "url": "https://notion.so/abc"})
    with patch("app.models.Deliverable", _fake_deliverable_model(deliv)), \
         patch("app.services.external_execution.ExternalExecutionService.sync_deliverable_to_notion", sync):
        reply, link = asyncio.run(save_latest_report_to_notion("6560a0a0a0a0a0a0a0a0a0a0", "6560b0b0b0b0b0b0b0b0b0b0"))
    assert link["url"] == "https://notion.so/abc" and "[FIN-2] Runway analysis" in reply
    assert deliv.synced_integration == "Notion" and deliv.synced_external_url == "https://notion.so/abc"
    deliv.save.assert_awaited_once()


def test_notion_export_without_report_or_connection():
    from types import SimpleNamespace
    from app.ai.agents.finance.notion_export import save_latest_report_to_notion
    ids = ("6560a0a0a0a0a0a0a0a0a0a0", "6560b0b0b0b0b0b0b0b0b0b0")
    with patch("app.models.Deliverable", _fake_deliverable_model(None)):
        reply, link = asyncio.run(save_latest_report_to_notion(*ids, language="ar"))
    assert link is None and "تقرير" in reply
    deliv = SimpleNamespace(tracking_code="FIN-3", title="Forecast", synced_external_url=None, save=AsyncMock())
    with patch("app.models.Deliverable", _fake_deliverable_model(deliv)), \
         patch("app.services.external_execution.ExternalExecutionService.sync_deliverable_to_notion",
               AsyncMock(return_value={"synced": False, "mode": "not_configured"})):
        reply, link = asyncio.run(save_latest_report_to_notion(*ids))
    assert link is None and "Integrations" in reply


# ==============================================================================
# 9. Shops: per-order unit economics, website prices, and robust extraction
# ==============================================================================

from app.ai.agents.finance.engine import calc_order_economics, missing_inputs as _missing  # noqa: E402

WEBSITE_PAGE = (
    "Riwaq Top - Seerah (/products/riwaq-top)\n"
    "Riwaq Top. Printed draped top. Regular price LE 450.00 EGP. Sizes S, M, L. Free shipping over 1,500."
)


def test_order_economics_engine():
    o = calc_order_economics(450, variable_cost_per_order=150, cac=40)
    assert (o.contribution_per_order, o.gross_margin_pct, o.ltv) == (300, 66.7, 300)
    assert o.ltv_to_cac == 7.5 and o.orders_to_recover_cac == 0.1 and o.health == "under_investing"
    assert calc_order_economics(200, gross_margin_pct=40, orders_per_customer=3).ltv == 240
    assert calc_order_economics(100, variable_cost_per_order=120, cac=10).health == "unsustainable"
    with pytest.raises(EngineError):
        calc_order_economics(0, variable_cost_per_order=10)


def test_unit_economics_asks_shop_questions_for_shops():
    assert _missing("unit_economics", FinancialInputs(), prefer="per_order") == ["price_per_unit", "variable_cost_per_unit"]
    assert _missing("unit_economics", FinancialInputs(price_per_unit=450)) == ["variable_cost_per_unit"]
    assert _missing("unit_economics", FinancialInputs()) == ["arpu", "gross_margin_pct", "churn_rate_pct_monthly"]


def _run_with_documents(fake, documents=WEBSITE_PAGE, **kwargs):
    factory = fake if callable(fake) and not isinstance(fake, FakeLLM) else (lambda **_: fake)
    with patch("app.ai.agents.finance.agent.get_llm", side_effect=factory), \
         patch("app.ai.tools.rag_tool.query_workspace_knowledge", return_value=documents):
        return asyncio.run(run_finance_agent(workspace_id="ws_test", config=FinanceAgentConfig(), **kwargs))


def test_shop_unit_economics_uses_the_website_price():
    fake = FakeLLM(
        task="unit_economics",
        extracted=FinancialInputs(price_per_unit=450, variable_cost_per_unit=150, cac=40, currency="EGP"),
        text="Each Riwaq Top makes 300 EGP after product cost.",
    )
    res = _run_with_documents(fake, user_message="What are our unit economics for riwaq top? It costs us 150 EGP to make "
                                                 "and we spend about 40 EGP in ads per customer. Use the selling price from our website")
    assert res.status == "done", res.reply
    assert res.metrics["finance.contribution_per_order"] == 300 and res.metrics["finance.ltv_to_cac"] == 7.5
    assert "## Unit economics (per order)" in res.deliverable.content and "450" in res.deliverable.content
    assert "churn" not in res.reply.lower()


def test_shop_question_without_numbers_asks_for_price_not_churn():
    res = _run(FakeLLM(task="unit_economics"), user_message="What are the unit economics of our products?")
    assert res.status == "needs_input"
    assert res.missing_inputs == ["price_per_unit", "variable_cost_per_unit"]


class _FailsWithDocuments(FakeLLM):
    """Extraction fails while the website text is in the prompt (like a reasoning model running out of tokens)."""

    class _Structured(FakeLLM._Structured):
        async def ainvoke(self, messages: Any) -> Any:
            if self.schema is FinancialInputs and "Regular price" in str(messages):
                self.parent.calls.append("failed_with_documents")
                raise ValueError("tool_use_failed: output truncated")
            return await super().ainvoke(messages)

    def with_structured_output(self, schema: Any) -> "FakeLLM._Structured":
        return _FailsWithDocuments._Structured(self, schema)


def test_typed_numbers_survive_when_extraction_with_documents_fails():
    fake = _FailsWithDocuments(
        task="break_even",
        extracted=FinancialInputs(fixed_costs_monthly=20000, price_per_unit=450, variable_cost_per_unit=150),
        text="You need 67 orders a month.",
    )
    res = _run_with_documents(
        fake, documents=WEBSITE_PAGE,
        user_message="Fixed costs are 20,000 a month, each top costs 150 and sells for 450. Break-even?",
    )
    assert "failed_with_documents" in fake.calls
    assert res.status == "done" and res.metrics["finance.break_even_units"] == 67


def test_extraction_uses_a_large_token_budget():
    seen = {}

    def factory(**kwargs):
        seen.setdefault("max_tokens", []).append(kwargs.get("max_tokens"))
        return FakeLLM(task="runway", extracted=FinancialInputs(cash_balance=20000, monthly_expenses=9500))

    _run(factory, user_message="cash 20000, expenses 9500. runway?")
    assert max(seen["max_tokens"]) >= 4096


def test_break_even_uses_monthly_costs_filed_as_expenses():
    # The model put "fixed costs are 20,000 a month" under monthly_expenses (seen live).
    fake = FakeLLM(
        task="break_even",
        extracted=FinancialInputs(monthly_expenses=20000, price_per_unit=450, variable_cost_per_unit=150, currency="EGP"),
        text="You need about 67 Riwaq Tops a month to break even.",
    )
    res = _run_with_documents(fake, user_message="Our fixed costs are 20,000 EGP a month and each Riwaq Top costs us 150 EGP "
                                                 "to make. Using the selling price on our website, how many do we need to sell?")
    assert res.status == "done", res.reply
    assert res.metrics["finance.break_even_units"] == 67
    assert any("fixed costs for break-even" in a for a in res.analysis.assumptions)


# ==============================================================================
# 10. Follow-up questions keep the previous task
# ==============================================================================

RUNWAY_HISTORY = [
    HumanMessage(content="We have 120,000 EGP in the bank, spend 35,000 a month and make 22,000 a month in sales. What's our runway?"),
    AIMessage(content="Net burn is 13,000 EGP a month, giving about 9.2 months of runway."),
]


def test_what_if_follow_up_stays_a_runway_question():
    fake = FakeLLM(
        task="forecast",  # what the LLM classifier said live; the follow-up rule must win
        extracted=FinancialInputs(cash_balance=120000, monthly_expenses=30000, monthly_revenue=22000, currency="EGP"),
        text="Cutting spend to 30,000 EGP brings burn to 8,000 EGP and runway to 15 months.",
    )
    res = _run(fake, user_message="What if we cut spending to 30,000?", conversation_history=RUNWAY_HISTORY)
    assert res.task == "runway" and res.status == "done", res.reply
    assert res.metrics["finance.runway_months"] == 15
    assert "_FinanceIntent" not in fake.calls  # decided without the classifier


def test_follow_up_rule_detection():
    from app.ai.agents.finance.agent import _follow_up_task
    hist = "We have 120k and spend 35k. What's our runway?"
    assert _follow_up_task({"user_message": "What if we cut spending to 30,000?", "history_text": hist}) == "runway"
    assert _follow_up_task({"user_message": "طب لو قللنا المصاريف لـ ٣٠ ألف؟", "history_text": hist}) == "runway"
    # Names a new task itself, so the classifier decides (no forced follow-up).
    assert _follow_up_task({"user_message": "What if we build a forecast instead?", "history_text": hist}) is None
    assert _follow_up_task({"user_message": "What if we cut spending to 30,000?", "history_text": ""}) is None
    assert _follow_up_task({"user_message": "How many units to break even?", "history_text": hist}) is None


def test_classifier_sees_earlier_messages():
    seen = []

    class Recording(FakeLLM):
        class _Structured(FakeLLM._Structured):
            async def ainvoke(self, messages):
                seen.append(str(messages))
                return await super().ainvoke(messages)

        def with_structured_output(self, schema):
            return Recording._Structured(self, schema)

    _run(Recording(task="runway", extracted=FinancialInputs(cash_balance=120000, monthly_expenses=30000)),
         user_message="And the cash we have is 120k, spend 30k", conversation_history=RUNWAY_HISTORY)
    assert "Founder's earlier messages" in seen[0] and "What's our runway?" in seen[0]


class _HistoryConfused(FakeLLM):
    """Like the live bug: with history in the prompt, the model takes the earlier 30,000 over the new 35,000."""

    class _Structured(FakeLLM._Structured):
        async def ainvoke(self, messages: Any) -> Any:
            if self.schema is FinancialInputs:
                text = str(messages)
                if "What if we cut spending to 30,000?" in text:
                    return FinancialInputs(cash_balance=120000, monthly_expenses=30000, monthly_revenue=22000, currency="EGP")
                return FinancialInputs(cash_balance=120000, monthly_expenses=35000, monthly_revenue=22000, currency="EGP")
            return await super().ainvoke(messages)

    def with_structured_output(self, schema: Any) -> "FakeLLM._Structured":
        return _HistoryConfused._Structured(self, schema)


def test_numbers_in_the_current_message_beat_earlier_messages():
    history = RUNWAY_HISTORY + [
        HumanMessage(content="What if we cut spending to 30,000?"),
        AIMessage(content="Burn drops to 8,000 EGP and runway rises to 15 months."),
    ]
    fake = _HistoryConfused(task="runway", text="Net burn is 13,000 EGP a month, about 9.2 months of runway.")
    res = _run(fake, user_message="We have 120,000 EGP in the bank, spend 35,000 a month and make 22,000 a month "
                                  "in sales. What's our runway?", conversation_history=history)
    assert res.analysis.inputs.monthly_expenses == 35000
    assert res.metrics["finance.runway_months"] == 9.2


def test_earlier_messages_still_fill_what_the_current_one_leaves_out():
    class OnlyNewSpend(FakeLLM):
        class _Structured(FakeLLM._Structured):
            async def ainvoke(self, messages: Any) -> Any:
                if self.schema is FinancialInputs:
                    if "120,000 EGP in the bank" in str(messages):  # history included
                        return FinancialInputs(cash_balance=120000, monthly_expenses=35000, monthly_revenue=22000)
                    return FinancialInputs(monthly_expenses=30000)  # current message alone
                return await super().ainvoke(messages)

        def with_structured_output(self, schema):
            return OnlyNewSpend._Structured(self, schema)

    res = _run(OnlyNewSpend(task="runway", text="Runway is 15 months."),
               user_message="What if we cut spending to 30,000?", conversation_history=RUNWAY_HISTORY)
    inputs = res.analysis.inputs
    assert (inputs.cash_balance, inputs.monthly_expenses, inputs.monthly_revenue) == (120000, 30000, 22000)
    assert res.metrics["finance.runway_months"] == 15


# ==============================================================================
# 11. Percentages the model misses or mis-scales
# ==============================================================================

FORECAST_MSG = ("Build a 12-month forecast: 120,000 EGP cash, 35,000 monthly spend, 22,000 monthly sales "
                "growing 8% a month, 45% gross margin.")


def test_growth_written_as_a_fraction_is_kept_as_a_percent():
    fake = FakeLLM(task="forecast", text="Forecast ready.", extracted=FinancialInputs(
        cash_balance=120000, monthly_expenses=35000, monthly_revenue=22000,
        revenue_growth_pct_monthly=0.08, gross_margin_pct=0.45, currency="EGP"))
    res = _run(fake, user_message=FORECAST_MSG)
    assert res.status == "done", res.reply
    assert (res.analysis.inputs.revenue_growth_pct_monthly, res.analysis.inputs.gross_margin_pct) == (8, 45)


def test_growth_the_model_left_out_is_read_from_the_message():
    fake = FakeLLM(task="forecast", text="Forecast ready.", extracted=FinancialInputs(
        cash_balance=120000, monthly_expenses=35000, monthly_revenue=22000, currency="EGP"))
    res = _run(fake, user_message=FORECAST_MSG)
    assert res.status == "done", res.reply
    assert res.analysis.inputs.revenue_growth_pct_monthly == 8 and res.analysis.inputs.gross_margin_pct == 45


def test_stated_percentage_patterns():
    from app.ai.agents.finance.agent import _stated_percentages as found
    assert found("مبيعاتنا بتزيد ٨٪ كل شهر وهامش الربح ٤٥٪") == {"revenue_growth_pct_monthly": 8, "gross_margin_pct": 45}
    assert found("10% monthly growth") == {"revenue_growth_pct_monthly": 10}
    assert found("we will increase prices by 10% next year") == {}
    assert found("we lose 4% of customers a month") == {}


# ==============================================================================
# 12. Answering Salma's questions with just a number
# ==============================================================================

ASKED_GROWTH = [
    HumanMessage(content=FORECAST_MSG.replace(" growing 8% a month,", ",")),
    AIMessage(content="To run this analysis properly I need a few numbers first. I won't guess them:\n"
                      "1. What month-over-month revenue growth do you expect, in %?"),
]


class _BareAnswerConfused(FakeLLM):
    """For a bare "8%" the model files the 8 as the margin (and the earlier pass loses the growth)."""

    class _Structured(FakeLLM._Structured):
        async def ainvoke(self, messages: Any) -> Any:
            if self.schema is FinancialInputs:
                return FinancialInputs(cash_balance=120000, monthly_expenses=35000, monthly_revenue=22000,
                                       gross_margin_pct=8, currency="EGP")
            return await super().ainvoke(messages)

    def with_structured_output(self, schema: Any) -> "FakeLLM._Structured":
        return _BareAnswerConfused._Structured(self, schema)


def test_bare_answer_fills_the_question_salma_asked():
    for answer in ("8%", "8", "٨٪"):
        fake = _BareAnswerConfused(task="concept", text="Forecast ready.")  # classifier would get it wrong too
        res = _run(fake, user_message=answer, conversation_history=ASKED_GROWTH)
        assert res.task == "forecast" and res.status == "done", (answer, res.reply)
        inputs = res.analysis.inputs
        assert inputs.revenue_growth_pct_monthly == 8, answer
        assert inputs.gross_margin_pct == 45, answer  # mis-filed 8 dropped, 45 kept from the earlier message


def test_answers_need_one_number_per_question():
    from app.ai.agents.finance.agent import _answers_to_pending, _pending_fields
    state = {"user_message": "8% and maybe 10%", "last_reply": ASKED_GROWTH[1].content}
    assert _pending_fields(state) == ["revenue_growth_pct_monthly"]
    assert _answers_to_pending(state) == {}
    two = {"user_message": "50k and 12k",
           "last_reply": "To run this analysis properly I need a few numbers first. I won't guess them:\n"
                         "1. How much cash do you have in the bank right now?\n"
                         "2. What is your total monthly spend (salaries, rent, tools, marketing)?"}
    assert _pending_fields(two) == ["cash_balance", "monthly_expenses"]
    assert _answers_to_pending(two) == {"cash_balance": 50000, "monthly_expenses": 12000}
