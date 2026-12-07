# Salma · Financial Analyst

Salma answers four kinds of finance questions for a workspace (runway and burn, unit economics, break-even, and a monthly forecast with scenarios and a funding need). She also explains finance concepts from a small built-in knowledge base.

**Core rule: the LLM never produces a number.** It classifies the request, copies the numbers the founder stated, and explains results. Every figure comes from `engine.py`, which is plain Python with unit tests.

## Flow (LangGraph `StateGraph`)

```
classify -> gather_context -> extract_inputs -> validate -> compute -> explain -> package
                  \-> answer_concept               \-> ask_for_inputs (status = needs_input)
```

| Step | What it does | LLM? |
| --- | --- | --- |
| `classify` | Picks `runway`, `unit_economics`, `break_even`, `forecast` or `concept` | Yes (falls back to keywords) |
| `gather_context` | Workspace-scoped RAG via `query_workspace_knowledge` (skipped if disabled) | No |
| `extract_inputs` | Copies stated numbers into `FinancialInputs`, then **drops any value not found in the founder's text** | Yes |
| `validate` | Checks the required inputs for the task | No |
| `ask_for_inputs` | Returns questions (Arabic or English) instead of guessing | No |
| `compute` | `engine.compute_analysis()` | No |
| `explain` | Explains the engine's JSON. If the text contains any number the engine didn't produce, it is replaced by a deterministic summary | Yes (checked) |
| `package` | `DeliverableDraft` (type `financial_model`) with the full Markdown report and structured data | No |

## In the chat

- **Streaming:** `stream_finance_agent` sends the stage statuses, then the explanation one sentence at a time. Each sentence is number-checked before it is shown; on the first unsupported number the deterministic summary replaces it.
- **Teammate suggestions:** `upsell.py` suggests Youssef (forecast/fundraising), Tarek (market), Karim (break-even) or Nora (weak LTV:CAC) as a Marketplace card if not hired, or as a follow-up if hired.
- **Save to Notion:** "save this to Notion" / "احفظه في نوشن" exports Salma's latest report in the chat through the platform's Notion sync (`notion_export.py`, same as the Deliverables page). No LLM call and no recalculation. Needs `conversation_id`, which the chat controller passes.

## Shops vs subscriptions

Unit economics has two modes, picked from the numbers given (then from the founder's words):
- **Per order (shops):** selling price and cost per order (or a margin), optional CAC and orders per customer -> profit per order, customer value, LTV:CAC and orders needed to earn back CAC. No churn question.
- **Subscription:** ARPU, gross margin and monthly churn -> LTV, LTV:CAC and payback months.

Prices can come from the workspace knowledge base (e.g. a crawled product page), and are verified against that text like any other number.

## Usage

```python
from app.ai.agents.finance import run_finance_agent

res = await run_finance_agent(
    user_message="We have 600k EGP, spend 95k a month, revenue 40k growing 8% a month, 70% margin. How much should we raise?",
    workspace_id=str(workspace.id),
    business_context="B2B SaaS for clinics, seed stage, Cairo",
)
res.status        # "done" | "needs_input" | "failed"
res.reply         # founder-facing answer (Arabic if the founder wrote in Arabic)
res.questions     # what to ask when status == "needs_input"
res.metrics       # {"finance.runway_months": 9.0, "finance.recommended_raise": ..., ...}
res.deliverable   # DeliverableDraft for MongoDB / Notion
```

Form inputs (from the Financial Workspace page) override text extraction:

```python
await run_finance_agent("Run my forecast", workspace_id, task="forecast",
                        financial_inputs={"cash_balance": 600000, "monthly_revenue": 40000, ...})
```

For the orchestrator, `finance_node(state)` follows the same contract as `sales_node` and returns `messages`, `active_agent="finance"` and `deliverables`.

Other agents can call the engine directly through `FINANCE_TOOLS` (runway, unit economics, break-even, forecast, knowledge search). Youssef should use these instead of writing his own numbers.

## Conventions

- `*_pct` fields are percentages on a 0-100 scale (`75` means 75%).
- `None` means "not provided" and is never treated as 0. Every default the engine applies is listed in `analysis.assumptions`.
- When `gross_margin_pct` is given, `monthly_expenses` means operating spend excluding COGS, and COGS is added from revenue. Runway and the forecast use the same rule.
- Shared metric keys (`finance.runway_months`, `finance.monthly_net_burn`, `finance.cac`, `finance.ltv`, `finance.ltv_to_cac`, `finance.break_even_units`, `finance.recommended_raise`, ...) are in `analysis.metrics` and in the deliverable's `metadata["metrics"]` for cross-checks.

## Files

| File | Purpose |
| --- | --- |
| `engine.py` | All maths: runway, unit economics, break-even, monthly projection, scenarios, funding need |
| `schemas.py` | `FinancialInputs`, result models, `FinancialAnalysis`, `FinanceAgentResponse` |
| `guardrails.py` | Number parsing (45k, 1.2M, Arabic digits, ألف/مليون) and the two number checks |
| `report.py` | Deterministic Markdown report and fallback summary |
| `prompts.py` | Classify / extract / explain / concept prompts and the missing-input questions |
| `config.py` | Model settings, forecast horizon, scenario deltas, runway thresholds |
| `tools.py` | LangChain tools plus the knowledge-base search |
| `kb/` | Finance notes for concept questions. Every section cites its source (U.S. SBA, SCORE, a16z, Carta; accessed 2026-12-06) or is labelled as a Salma setting / policy |

## Tests

```bash
cd backend
pytest tests/test_finance_agent.py -q
```

The tests use a fake LLM, so they need no API key and no network.
