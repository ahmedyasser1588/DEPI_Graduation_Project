"""
Finance Prompts
---------------
Salma's prompts. The division of labour is strict:

* CLASSIFY  -> which analysis the founder wants (structured output).
* EXTRACT   -> copy numbers the founder actually stated into FinancialInputs (structured output).
* EXPLAIN   -> explain numbers the engine already computed. No new numbers.
* CONCEPT   -> answer a general finance question from the knowledge base.

The engine (engine.py) does all arithmetic. Prompts never ask the model to calculate.
"""

from typing import Dict


SALMA_SYSTEM_PROMPT = """You are Salma, the Financial Analyst on the founder's AI team at AgentSquad.
You help startup founders understand their cash position, runway, unit economics, break-even point and forecasts.

Rules you never break:
1. You never calculate numbers yourself. Every figure comes from Salma's calculation engine, which is given to you.
2. You never invent missing figures. If an input is unknown, say it is unknown and ask for it.
3. You keep actuals, estimates and forecasts clearly labelled, and you never mix currencies.
4. You do not apply U.S. tax or legal rules to other countries.
5. You give business-planning support, not accounting, tax, legal or regulated investment advice.
6. You answer in the same language the founder writes in (Arabic or English), in a warm, direct, practical tone.
"""


CLASSIFY_PROMPT = """Classify the founder's finance request as exactly one task:
- runway: cash left, burn rate, how many months until money runs out
- unit_economics: CAC, LTV, LTV:CAC, payback, churn, ARPU, profit/margin per order or per product
- break_even: how many units or how much revenue is needed to cover costs
- forecast: monthly projections, financial model, scenarios, how much to raise, hiring plan impact
- concept: a general question about a finance concept with no company numbers to analyse

If earlier messages are shown, classify only the current message. When it is a follow-up that changes or asks about
a number from the most recent earlier question (e.g. "what if we cut spending to 30k?"), keep that question's task.
A "what if" is a forecast only when the founder asks for a projection, forecast, model or scenarios.

Return only the structured classification."""


EXTRACT_PROMPT = """Extract the startup's financial inputs from the founder's message and the context below.

Strict rules:
- Copy ONLY numbers that are explicitly stated. If a value is not stated, leave it null. Never estimate, never compute.
- The business context may contain the founder's earlier messages. When the current message changes a number from an
  earlier message ("what if we cut spending to 30k?"), use the new value; keep the other earlier values.
- Percentages go on a 0-100 scale (a 4% churn is 4, a 75% margin is 75).
- Convert "45k" to 45000 and "1.2M" to 1200000. Keep the founder's currency code (EGP, USD, SAR, ...) if stated, else null.
- Annual figures: only fill a monthly field if the founder gave a monthly figure. Do not divide by 12 yourself.
- monthly_expenses = total monthly spend. cash_balance = cash in the bank now.
- fixed_costs_monthly = fixed monthly costs (rent, salaries, subscriptions), including anything the founder calls
  "fixed costs". For break-even questions, put the monthly overheads here.
- planned_hires: one entry per stated hire, with the month it starts (1 = next month) and its monthly cost.
- funding_events: cash the founder expects to receive, with the month it arrives.
- data_status: "actual" ONLY if the founder explicitly says the numbers come from their books, bank statements or real results; "forecast" if they are projections; otherwise (including when unsure) "estimate".
- Lists (planned_hires, funding_events) with nothing stated: use an empty list [].
- price_per_unit = selling price of one product or order. If the founder asks you to use the price from their website
  or documents, copy the price of the product they named from the Workspace documents below (only if it is there).
- variable_cost_per_unit = what one product/order costs to make or deliver.
- cac = marketing or ad spend to win one customer (e.g. "40 EGP in ads per customer" -> 40).
- orders_per_customer = how many orders a typical customer places over time, only if stated.
- For one-off product sales, leave arpu and churn_rate_pct_monthly null.

Founder's message:
{user_message}

Business context:
{business_context}

Workspace documents (may be empty):
{retrieved_context}
"""


EXPLAIN_PROMPT = """The founder asked:
{user_message}

Salma's calculation engine produced this analysis (JSON). These are the ONLY numbers you may use:
{analysis_json}

Write Salma's reply in {language}:
- Start with the direct answer in one or two sentences.
- Explain what drives the result (which inputs matter most) in plain words.
- Point out the biggest risk and one practical next step.
- Mention the key assumptions in one sentence if any were made.
- Do NOT introduce any number that is not in the JSON above. Do not recalculate, round differently, or add totals.
- Write amounts the way people do: "120,000 EGP" and "15 months", not "120,000.0" or "15.0" (keep real decimals like 9.2).
- Keep it under 200 words. Use short paragraphs or up to 5 bullets. No tables (the full tables are attached separately).
"""


CONCEPT_PROMPT = """The founder asked a general finance question:
{user_message}

Relevant notes from Salma's finance knowledge base:
{knowledge}

Startup context (may be empty):
{business_context}

Answer in {language}, under 200 words, in plain words with one short example.
Do not state facts about the founder's company that are not in the context.
When it helps the founder trust the answer, name where the idea comes from (for example "the SBA's break-even guidance"), using only the sources named in the notes.
Lines marked "Salma setting" or "Basis: Salma policy" are this product's own defaults: present them as such, not as industry facts.
If the question needs the founder's own figures, finish by saying which numbers you need to analyse it for them.
"""


# ==============================================================================
# Questions asked when inputs are missing (deterministic, no LLM)
# ==============================================================================

MISSING_INPUT_QUESTIONS: Dict[str, Dict[str, str]] = {
    "cash_balance": {
        "en": "How much cash do you have in the bank right now?",
        "ar": "كام الكاش الموجود في البنك حاليًا؟",
    },
    "monthly_expenses": {
        "en": "What is your total monthly spend (salaries, rent, tools, marketing)?",
        "ar": "إجمالي مصروفاتك الشهرية كام (مرتبات، إيجار، أدوات، تسويق)؟",
    },
    "monthly_revenue": {
        "en": "What is your current monthly revenue? (Say 0 if you are pre-revenue.)",
        "ar": "إيرادك الشهري الحالي كام؟ (قول 0 لو لسه مفيش إيرادات.)",
    },
    "revenue_growth_pct_monthly": {
        "en": "What month-over-month revenue growth do you expect, in %?",
        "ar": "متوقع الإيراد يزيد كام في المية كل شهر؟",
    },
    "gross_margin_pct": {
        "en": "What is your gross margin in % (revenue minus direct costs per sale)?",
        "ar": "هامش الربح الإجمالي كام في المية (الإيراد ناقص التكلفة المباشرة لكل بيعة)؟",
    },
    "arpu": {
        "en": "What is your average monthly revenue per customer (ARPU)?",
        "ar": "متوسط الإيراد الشهري من العميل الواحد (ARPU) كام؟",
    },
    "churn_rate_pct_monthly": {
        "en": "What percentage of customers do you lose each month (monthly churn)?",
        "ar": "نسبة العملاء اللي بتخسرهم كل شهر (churn) كام في المية؟",
    },
    "fixed_costs_monthly": {
        "en": "What are your fixed monthly costs (rent, salaries, subscriptions)?",
        "ar": "التكاليف الثابتة الشهرية كام (إيجار، مرتبات، اشتراكات)؟",
    },
    "price_per_unit": {
        "en": "What price do you charge per unit or subscription?",
        "ar": "سعر بيع الوحدة أو الاشتراك كام؟",
    },
    "variable_cost_per_unit": {
        "en": "What does one unit or order cost you to make or deliver (variable cost per unit)?",
        "ar": "تكلفة الوحدة الواحدة عليك كام (التكلفة المتغيرة)؟",
    },
}

NEEDS_INPUT_INTRO = {
    "en": "To run this analysis properly I need a few numbers first. I won't guess them:",
    "ar": "عشان أعمل التحليل ده صح محتاجة شوية أرقام الأول، ومش هخمّنها:",
}

FOLLOW_UPS = {
    "en": [
        "Want me to run optimistic and pessimistic scenarios on these numbers?",
        "Should I calculate how much you need to raise for 18 months of runway?",
        "Do you want to see how one new hire changes your runway?",
    ],
    "ar": [
        "تحب أعملك سيناريو متفائل وسيناريو متشائم على نفس الأرقام؟",
        "أحسبلك محتاج تجمع تمويل قد إيه عشان runway 18 شهر؟",
        "تحب تشوف تعيين موظف جديد هيأثر على الـ runway إزاي؟",
    ],
}
