"""
Unit Tests for Sales Specialist Agent (Karim)
---------------------------------------------
Validates Karim's tools, schemas, deliverable structures, and node execution.
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from langchain_core.messages import AIMessage, HumanMessage

from app.ai.agents.sales.tools import (
    calculate_lead_score,
    calculate_sales_roi,
    calculate_discount_impact,
    check_email_subject_line,
    prepare_email_approval_payload,
)
from app.ai.agents.sales.schemas import (
    SalesPlaybookDeliverable,
    BANTQualification,
    EmailCadenceStep,
    ObjectionItem,
    SalesAgentResponse,
)
from app.ai.agents.sales.agent import (
    _is_playbook_requested,
    run_sales_agent,
    sales_node,
)
from app.enums.deliverable_type import DeliverableType
from app.ai.llm_factory import LLMFactory, LLMProvider, get_llm


# ==============================================================================
# 0. LLM Factory Tests
# ==============================================================================

def test_llm_factory_detect_provider():
    with patch("app.core.config.settings.GOOGLE_API_KEY", "gza_dummy_google_key"), \
         patch("app.core.config.settings.GROQ_API_KEY", "gsk_dummy_test_key"):
        assert LLMFactory.detect_available_provider() == LLMProvider.GOOGLE

    with patch("app.core.config.settings.GOOGLE_API_KEY", ""), \
         patch("app.core.config.settings.OPENAI_API_KEY", ""), \
         patch("app.core.config.settings.GROQ_API_KEY", "gsk_dummy_test_key"):
        assert LLMFactory.detect_available_provider() == LLMProvider.GROQ


def test_llm_factory_create_groq():
    with patch("app.core.config.settings.GROQ_API_KEY", "gsk_dummy_test_key"):
        with patch("langchain_groq.ChatGroq") as mock_groq:
            llm = LLMFactory.create(provider=LLMProvider.GROQ, model_name="llama-3.3-70b-versatile")
            mock_groq.assert_called_once()

def test_lead_score_hot_lead():
    res = calculate_lead_score.invoke({
        "has_budget": True,
        "is_decision_maker": True,
        "pain_urgency": "high",
        "timeline_days": 10,
    })
    assert res["score"] == 100
    assert res["tier"] == "HOT"
    assert "High Priority" in res["recommended_action"]


def test_lead_score_warm_lead():
    res = calculate_lead_score.invoke({
        "has_budget": True,
        "is_decision_maker": False,  # influencer (10 pts)
        "pain_urgency": "medium",    # (15 pts)
        "timeline_days": 30,         # (20 pts)
    })
    assert res["score"] == 70
    assert res["tier"] == "WARM"


def test_lead_score_cold_lead():
    res = calculate_lead_score.invoke({
        "has_budget": False,
        "is_decision_maker": False,
        "pain_urgency": "low",
        "timeline_days": 90,
    })
    assert res["score"] < 50
    assert res["tier"] == "COLD"


# ==============================================================================
# 2. Sales ROI Calculator Tests
# ==============================================================================

def test_sales_roi_metrics():
    # Software costs $200/mo, saves 20 hours/mo at $25/hr
    res = calculate_sales_roi.invoke({
        "software_monthly_cost": 200.0,
        "hours_saved_per_month": 20.0,
        "hourly_labor_cost": 25.0,
        "additional_monthly_revenue": 0.0,
    })
    # Total benefit: 20 * 25 = $500/mo
    # Net savings: 500 - 200 = $300/mo
    # ROI: (300 / 200) * 100 = 150%
    assert res["monthly_benefit"] == 500.0
    assert res["net_monthly_savings"] == 300.0
    assert res["roi_percentage"] == 150.0
    assert res["payback_days"] == 12.0  # 200 / (500 / 30) = 12 days


def test_sales_roi_zero_cost_guard():
    res = calculate_sales_roi.invoke({
        "software_monthly_cost": 0.0,
        "hours_saved_per_month": 10.0,
        "hourly_labor_cost": 20.0,
    })
    assert "error" in res


# ==============================================================================
# 3. Discount Protection Calculator Tests
# ==============================================================================

def test_aggressive_discount_impact():
    res = calculate_discount_impact.invoke({
        "base_monthly_price": 500.0,
        "requested_discount_pct": 30.0,
        "target_annual_contract": True,
    })
    assert res["risk_level"] == "HIGH"
    # Monthly loss: 500 * 0.30 = $150 -> Annual loss: 150 * 12 = $1,800
    assert res["annual_revenue_loss"] == 1800.0
    assert "Never concede price on monthly billing" in res["counter_negotiation_strategy"]


def test_acceptable_discount_impact():
    res = calculate_discount_impact.invoke({
        "base_monthly_price": 200.0,
        "requested_discount_pct": 10.0,
    })
    assert res["risk_level"] == "ACCEPTABLE"
    assert res["annual_revenue_loss"] == 240.0


# ==============================================================================
# 4. Subject Line & Spam Score Checker Tests
# ==============================================================================

def test_subject_line_clean():
    res = check_email_subject_line.invoke({
        "subject_line": "Quick question regarding warehouse ops"
    })
    assert res["quality_score"] == 100
    assert res["verdict"] == "EXCELLENT"


def test_subject_line_spam_triggers_english_and_arabic():
    res_en = check_email_subject_line.invoke({
        "subject_line": "FREE 100% GUARANTEE BUY NOW!!!"
    })
    assert res_en["quality_score"] < 50
    assert res_en["verdict"] == "NEEDS_REVISION"

    res_ar = check_email_subject_line.invoke({
        "subject_line": "فرصة ذهبية مجانا لشركتك"
    })
    assert res_ar["quality_score"] < 80
    assert any("فرصة ذهبية" in issue or "مجانا" in issue for issue in res_ar["issues"])


# ==============================================================================
# 5. Approval Payload Builder Tests
# ==============================================================================

def test_prepare_email_approval_payload():
    draft = prepare_email_approval_payload.invoke({
        "recipient_email": "founder@acme.com",
        "recipient_name": "John Doe",
        "subject": "Improving your B2B conversions",
        "body": "Hi John, noticed your recent expansion...",
    })
    assert draft["action_type"] == "email_outreach"
    assert draft["destination_platform"] == "Gmail"
    assert draft["requires_human_approval"] is True
    assert draft["status"] == "pending_founder_approval"


# ==============================================================================
# 6. Deliverable Conversion Schema Test
# ==============================================================================

def test_sales_playbook_to_deliverable_draft():
    playbook = SalesPlaybookDeliverable(
        title="Acme Sales Playbook Q1",
        target_icp="B2B Logistics Companies with 20-100 employees",
        value_proposition="Automate fleet dispatching in 1 click",
        qualification_framework=BANTQualification(
            budget_questions=["What is your current software budget?"],
            authority_questions=["Who signs off on vendor contracts?"],
            need_questions=["What is your top dispatch bottleneck?"],
            timeline_questions=["When do you aim to implement a solution?"],
        ),
        outreach_cadence=[
            EmailCadenceStep(
                step_number=1,
                timing="Day 1",
                body="Hi {{first_name}}, quick question on dispatch...",
                goal="Spark curiosity"
            )
        ],
        objection_matrix=[
            ObjectionItem(
                objection="Price is too high",
                root_cause="Lack of clear ROI",
                response_script="We understand. Compared to manual dispatcher wages...",
                follow_up_question="Would a 5-min ROI demo make sense?"
            )
        ],
        closing_tactics=["Offer 14-day risk-free pilot"],
        content_markdown="# Acme Sales Playbook\n\nFull strategy details here..."
    )

    draft = playbook.to_deliverable_draft()
    assert draft.title == "Acme Sales Playbook Q1"
    assert draft.deliverable_type == DeliverableType.SALES_PLAYBOOK.value
    assert draft.metadata["target_icp"] == "B2B Logistics Companies with 20-100 employees"
    assert draft.metadata["outreach_steps_count"] == 1


# ==============================================================================
# 7. Playbook Intent Detection & Mock Node Execution
# ==============================================================================

def test_playbook_intent_detection():
    assert _is_playbook_requested("اعملي خطة مبيعات كاملة للشركة") is True
    assert _is_playbook_requested("Please prepare our B2B sales playbook") is True
    assert _is_playbook_requested("أرد بإيه على العميل لما يقول سعرك غالي؟") is False


def test_sales_agent_mock_execution():
    """Validates run_sales_agent end-to-end using a mocked LLM."""
    import asyncio
    mock_llm = MagicMock()
    mock_llm.bind_tools.return_value = mock_llm
    mock_response = AIMessage(
        content="أهلاً بك! إليك أفضل طريقة للرد على اعتراض السعر...",
        tool_calls=[]
    )
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    async def _run():
        with patch("app.ai.agents.sales.agent.get_sales_llm", return_value=mock_llm):
            return await run_sales_agent(
                user_message="كيف أرد على اعتراض السعر؟",
                workspace_id="test_ws_123",
            )

    result = asyncio.run(_run())
    assert isinstance(result, SalesAgentResponse)
    assert result.agent_name == "Karim"
    assert result.role == "Sales Specialist"
    assert "أهلاً بك" in result.reply
    assert len(result.follow_up_suggestions) == 3


def test_sales_node_langgraph_execution():
    """Validates sales_node in LangGraph workflow format."""
    import asyncio
    mock_llm = MagicMock()
    mock_llm.bind_tools.return_value = mock_llm
    mock_response = AIMessage(
        content="هذه مسودة خطة مبيعات متكاملة...",
        tool_calls=[]
    )
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    initial_state = {
        "messages": [HumanMessage(content="اعملي خطة مبيعات كاملة")],
        "workspace_id": "test_workspace_456",
        "deliverables": [],
    }

    async def _run():
        with patch("app.ai.agents.sales.agent.get_sales_llm", return_value=mock_llm):
            return await sales_node(initial_state)

    new_state = asyncio.run(_run())
    assert new_state["active_agent"] == "sales"
    assert len(new_state["messages"]) == 1
    assert new_state["messages"][0].name == "Karim"
    assert len(new_state["deliverables"]) == 1
    assert new_state["deliverables"][0].deliverable_type == DeliverableType.SALES_PLAYBOOK.value


def test_sales_agent_handles_list_content_blocks():
    """Gemini can return AIMessage.content as a list of text blocks; ensure no TypeError."""
    import asyncio

    mock_llm = MagicMock()
    mock_llm.bind_tools.return_value = mock_llm
    mock_response = AIMessage(
        content=[{"type": "text", "text": "خطة مبيعات متكاملة بسعر $500 بعد مراجعة الـ RAG."}],
        tool_calls=[],
    )
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    async def _run():
        with patch("app.ai.agents.sales.agent.get_sales_llm", return_value=mock_llm):
            return await run_sales_agent(
                user_message="اعملي خطة مبيعات كاملة",
                workspace_id="test_ws_list",
            )

    result = asyncio.run(_run())
    assert isinstance(result, SalesAgentResponse)
    assert "خطة مبيعات متكاملة" in result.reply
    assert result.deliverable is not None
    assert "خطة مبيعات متكاملة" in result.deliverable.content
