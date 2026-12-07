"""
Chat controller x Salma streaming test.

Runs the controller's real streaming path for a hired Financial Analyst with the database
and LLM faked: checks that stage + token events stream before the final result, that the
result carries Salma's report and engine numbers, and that her Marketplace upsell card is
forwarded (not dropped) when the right teammate is not hired.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.ai.agents.finance.config import FinanceAgentConfig
from app.ai.agents.finance.schemas import FinancialInputs
from app.controllers import chat_controller
from app.enums import AgentCategory
from tests.test_finance_agent import StreamingFakeLLM


def test_salma_streams_through_controller_with_upsell():
    ws = SimpleNamespace(id="ws_stream", settings=None)
    hired = SimpleNamespace(
        category=AgentCategory.FINANCIAL_ANALYST,
        catalog_id="cat_salma",
        custom_instructions=None,
        name="Salma",
        title="Financial Analyst",
    )
    runtime = {
        "callbacks": [],
        "brand_summary": "B2B SaaS, Cairo",
        "memories_summary": "",
        "hired_role_values": {"financial_analyst"},  # Youssef not hired -> upsell expected
        "lc_history": [],
    }
    fake = StreamingFakeLLM(
        task="forecast",
        extracted=FinancialInputs(cash_balance=60000, monthly_revenue=0, monthly_expenses=9000, currency="EGP"),
        text="You burn 9,000 EGP a month. Cash lasts about 6.7 months.",
    )

    async def collect():
        events = []
        with patch.object(chat_controller, "_build_specialist_runtime_inputs", AsyncMock(return_value=runtime)), \
             patch("app.ai.agents.finance.agent.get_llm", side_effect=lambda **_: fake), \
             patch("app.ai.agents.finance.agent.finance_config", FinanceAgentConfig(enable_rag=False)):
            async for name, data in chat_controller._stream_specialist_agent(
                ws=ws, hired_agent=hired, user_text="We have 60k EGP and spend 9k a month. Build my 24-month forecast.",
                history_messages=[],
            ):
                events.append((name, data))
        return events

    events = asyncio.run(collect())
    names = [n for n, _ in events]
    assert names[-1] == "result"
    assert names.index("token") < names.index("result")
    assert any(n == "status" and str(d.get("stage", "")).startswith("finance_") for n, d in events)

    result = events[-1][1]
    assert result["deliverable"]["deliverable_type"] == "financial_model"
    assert "## Scenarios" in result["deliverable"]["content"]
    assert result["marketplace_upsell"]["agent_name"] == "Youssef"
    assert result["marketplace_upsells"] == [result["marketplace_upsell"]]
