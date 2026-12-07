"""
Finance Agent StateGraph (Salma - Financial Analyst)
----------------------------------------------------
Salma is a *workflow* with LLM steps, not a free tool-calling loop: her numbers
must be reproducible, so the LLM never does arithmetic.

    START
      -> classify          (LLM structured output, keyword fallback)
      -> gather_context    (workspace-scoped RAG, optional)
      -> [concept?] ---------------------------------> answer_concept -> END
      -> extract_inputs    (LLM structured output, then every number is verified against the founder's text)
      -> validate          (code: are the required inputs present?)
      -> [missing?] ---------------------------------> ask_for_inputs -> END   (status = needs_input)
      -> compute           (engine.py: runway / unit economics / break-even / forecast + scenarios)
      -> explain           (LLM explains the engine's JSON; any unknown number -> deterministic fallback)
      -> package           (DeliverableDraft with the deterministic report)
      -> END

Public interfaces (same shape as Karim and Youssef):
    run_finance_agent(...) -> FinanceAgentResponse
    finance_node(state)    -> partial orchestrator state
"""

import asyncio
import json
import logging
import re
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Tuple, TypedDict, Union

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.ai.agents.finance.config import FinanceAgentConfig, finance_config
from app.ai.agents.finance.engine import EngineError, compute_analysis, missing_inputs
from app.ai.agents.finance.guardrails import (
    collect_numbers,
    extract_numbers,
    normalize_digits,
    unsupported_numbers,
    verify_extracted_inputs,
)
from app.ai.agents.finance.prompts import (
    CLASSIFY_PROMPT,
    CONCEPT_PROMPT,
    EXPLAIN_PROMPT,
    EXTRACT_PROMPT,
    FOLLOW_UPS,
    MISSING_INPUT_QUESTIONS,
    NEEDS_INPUT_INTRO,
    SALMA_SYSTEM_PROMPT,
)
from app.ai.agents.finance.report import fallback_summary, render_report, title_for
from app.ai.agents.finance.schemas import (
    FinanceAgentResponse,
    FinanceTask,
    FinancialAnalysis,
    FinancialInputs,
)
from app.ai.agents.finance.tools import search_finance_knowledge
from app.ai.agents.finance.notion_export import is_save_request, save_latest_report_to_notion
from app.ai.agents.finance.upsell import suggest_specialist
from app.ai.llm_factory import get_llm
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType


logger = logging.getLogger(__name__)

_ARABIC = re.compile(r"[؀-ۿ]")


# ==============================================================================
# 1. State
# ==============================================================================

class FinanceState(TypedDict, total=False):
    # inputs
    user_message: str
    workspace_id: str
    business_context: str
    history_text: str
    last_reply: str
    explicit_inputs: Dict[str, Any]
    forced_task: Optional[FinanceTask]
    config: FinanceAgentConfig
    language: Literal["en", "ar"]
    # working data
    task: FinanceTask
    retrieved_context: str
    input_notes: List[str]
    inputs: FinancialInputs
    dropped_fields: List[str]
    missing: List[str]
    analysis: FinancialAnalysis
    explanation: str
    explanation_source: Literal["llm", "fallback"]
    # outputs
    status: Literal["done", "needs_input", "failed"]
    reply: str
    questions: List[str]
    deliverable: Optional[DeliverableDraft]


def _cfg(state: FinanceState) -> FinanceAgentConfig:
    return state.get("config") or finance_config


def _language_name(state: FinanceState) -> str:
    return "Egyptian Arabic" if state.get("language") == "ar" else "English"


# ==============================================================================
# 2. Classification
# ==============================================================================

class _FinanceIntent(BaseModel):
    task: FinanceTask = Field(..., description="The single best analysis for the founder's request")


_KEYWORDS: List[tuple] = [
    ("break_even", ("break-even", "break even", "breakeven", "نقطة التعادل", "التعادل")),
    ("unit_economics", ("cac", "ltv", "payback", "churn", "arpu", "unit economics", "تكلفة اكتساب", "قيمة العميل")),
    ("forecast", ("forecast", "projection", "financial model", "scenario", "raise", "fundraising", "hire", "hiring",
                  "توقعات", "سيناريو", "نموذج مالي", "تمويل", "نجمع", "تعيين")),
    ("runway", ("runway", "burn", "cash left", "run out", "رن واي", "الكاش", "الحرق", "هيخلص")),
    ("concept", ("what is", "what's", "explain", "difference between", "meaning of", "يعني ايه", "يعني إيه", "ما هو", "ما هي", "اشرح")),
]


def _keyword_match(message: str) -> Optional[FinanceTask]:
    text = message.lower()
    for task, words in _KEYWORDS:
        if any(w in text for w in words):
            return task  # type: ignore[return-value]
    return None


# "What if we cut spending to 30k?" changes a number in the previous question; it is not a new kind of question.
_FOLLOW_UP = re.compile(
    r"^\s*(and\s+)?(what if|what about|how about|suppose|instead|if we|and if|then what)\b"
    r"|^\s*(و?طب|و?طيب)?\s*(لو|ولو)\b|^\s*وماذا لو|^\s*ماذا لو",
    re.IGNORECASE,
)


def _pending_fields(state: FinanceState) -> List[str]:
    """Inputs Salma asked for in her last reply, in the order she asked them."""
    reply = state.get("last_reply") or ""
    if not any(intro in reply for intro in NEEDS_INPUT_INTRO.values()):
        return []
    positions = []
    for field, texts in MISSING_INPUT_QUESTIONS.items():
        found = [reply.find(t) for t in texts.values() if t in reply]
        if found:
            positions.append((min(found), field))
    return [field for _, field in sorted(positions)]


def _answers_to_pending(state: FinanceState) -> Dict[str, float]:
    """"8%" in reply to "What growth do you expect?" -> {revenue_growth_pct_monthly: 8}, matched in order."""
    pending = _pending_fields(state)
    if not pending:
        return {}
    numbers = extract_numbers(state.get("user_message", ""))
    if len(numbers) != len(pending):
        return {}  # ambiguous: let the extraction model decide
    return dict(zip(pending, numbers))


def _follow_up_task(state: FinanceState) -> Optional[FinanceTask]:
    """The previous question's task when the current message is a follow-up that names no new task."""
    message = state["user_message"]
    history = [line for line in (state.get("history_text") or "").splitlines() if line.strip()]
    answering = bool(_pending_fields(state))  # replying to Salma's questions, e.g. just "8%"
    if not history or not (answering or _FOLLOW_UP.search(message)) or _keyword_match(message):
        return None
    for previous in reversed(history):
        task = _keyword_match(previous)
        if task and task != "concept":
            return task
    return None


def _keyword_task(message: str, explicit_inputs: Dict[str, Any]) -> FinanceTask:
    """Keyword fallback when the LLM classifier is unavailable."""
    matched = _keyword_match(message)
    if matched:
        return matched
    # Infer from the shape of explicit form inputs.
    if {"price_per_unit", "variable_cost_per_unit"} & explicit_inputs.keys():
        return "break_even"
    if {"arpu", "churn_rate_pct_monthly"} & explicit_inputs.keys():
        return "unit_economics"
    if "revenue_growth_pct_monthly" in explicit_inputs:
        return "forecast"
    return "runway"


async def classify(state: FinanceState) -> Dict[str, Any]:
    if state.get("forced_task"):
        return {"task": state["forced_task"]}

    follow_up = _follow_up_task(state)
    if follow_up:
        return {"task": follow_up}

    cfg = _cfg(state)
    message = state["user_message"]
    history = state.get("history_text") or ""
    human = (
        f"Founder's earlier messages (oldest first):\n{history}\n\nCurrent message (classify this one):\n{message}"
        if history else message
    )
    try:
        classifier = get_llm(
            provider=cfg.provider,
            model_name=cfg.model_name,
            temperature=cfg.classify_temperature,
            max_tokens=1024,  # reasoning models think before answering; 128 tokens can cut them off
            with_fallback=False,
        ).with_structured_output(_FinanceIntent)
        result = await classifier.ainvoke([("system", CLASSIFY_PROMPT), ("human", human)])
        intent = result if isinstance(result, _FinanceIntent) else _FinanceIntent.model_validate(result)
        return {"task": intent.task}
    except Exception:
        logger.warning("Finance intent classification failed; using keyword fallback.", exc_info=True)
        return {"task": _keyword_task(message, state.get("explicit_inputs") or {})}


# ==============================================================================
# 3. Context retrieval (workspace-scoped)
# ==============================================================================

async def gather_context(state: FinanceState) -> Dict[str, Any]:
    cfg = _cfg(state)
    if not cfg.enable_rag:
        return {"retrieved_context": ""}
    try:
        # Lazy import: the RAG stack (Chroma, sentence-transformers) is heavy and optional.
        from app.ai.tools.rag_tool import query_workspace_knowledge

        text = query_workspace_knowledge(
            query=state["user_message"],
            workspace_id=state["workspace_id"],  # always the caller's workspace, never model-chosen
            limit=cfg.rag_k,
        )
        return {"retrieved_context": text if isinstance(text, str) else str(text or "")}
    except Exception:
        logger.warning("Finance RAG retrieval skipped for workspace %s.", state.get("workspace_id"), exc_info=True)
        return {"retrieved_context": ""}


def route_after_context(state: FinanceState) -> Literal["answer_concept", "extract_inputs"]:
    return "answer_concept" if state.get("task") == "concept" else "extract_inputs"


# ==============================================================================
# 4. Input extraction (LLM) + verification (code)
# ==============================================================================

def _source_text(state: FinanceState) -> str:
    return "\n".join(
        part for part in (
            state.get("history_text", ""),
            state.get("user_message", ""),
            state.get("business_context", ""),
            state.get("retrieved_context", ""),
        ) if part
    )


async def _extract_pass(
    state: FinanceState, extractor: Any, documents: str, with_history: bool
) -> Tuple[Optional[FinancialInputs], List[str]]:
    """
    One extraction pass, verified against exactly the text it was shown.
    with_history=False reads only the current message (plus business context and documents).
    """
    history = state.get("history_text", "") if with_history else ""
    context = "\n".join(p for p in (history, state.get("business_context", "")) if p) or "None"
    # Attempt 1 includes the workspace documents. If it fails (long context, a malformed tool call),
    # attempt 2 drops them so the numbers the founder typed are still read.
    attempts = (True, False) if documents else (False, False)
    for with_documents in attempts:
        prompt = EXTRACT_PROMPT.format(
            user_message=state["user_message"],
            business_context=context,
            retrieved_context=documents if with_documents else "None",
        )
        try:
            raw = await extractor.ainvoke([("system", SALMA_SYSTEM_PROMPT), ("human", prompt)])
        except Exception as exc:
            logger.warning(
                "Finance extraction attempt failed (%s, documents %s, history %s).",
                type(exc).__name__, "included" if with_documents else "excluded",
                "included" if with_history else "excluded", exc_info=True,
            )
            continue
        try:
            parsed = raw if isinstance(raw, FinancialInputs) else FinancialInputs.model_validate(raw)
            source = "\n".join(p for p in (
                history, state.get("user_message", ""), state.get("business_context", ""),
                documents if with_documents else "",
            ) if p)
            return verify_extracted_inputs(parsed, source)
        except Exception:
            logger.warning("Finance extraction returned unusable output.", exc_info=True)
            return None, []
    return None, []


_PCT = r"(\d+(?:\.\d+)?)\s*%"
_GROWTH_PATTERNS = (
    re.compile(
        r"(?:grow(?:s|ing|th)?|increas\w*|نمو|بينمو|بتنمو|بيزيد|بتزيد|تزيد|يزيد)[^%\d]{0,25}" + _PCT
        + r"\s*(?:a|per|each|every|/|كل)?\s*(?:month|monthly|mo\b|mom\b|شهر|شهري|شهريا|شهريًا)",
        re.IGNORECASE,
    ),
    re.compile(_PCT + r"\s*(?:monthly\s+|month-over-month\s+|mom\s+)?(?:growth|نمو)", re.IGNORECASE),
)
_MARGIN_PATTERNS = (
    re.compile(_PCT + r"\s*(?:gross\s+)?margin", re.IGNORECASE),
    re.compile(r"(?:gross\s+)?margin[^%\d]{0,20}" + _PCT, re.IGNORECASE),
    re.compile(r"(?:هامش(?:\s+الربح)?|مارجن)[^%\d]{0,20}" + _PCT),
)


def _stated_percentages(message: str) -> Dict[str, float]:
    """Monthly revenue growth and gross margin written as "growing 8% a month" / "45% gross margin"."""
    text = normalize_digits(message or "").replace("٪", "%")
    found: Dict[str, float] = {}
    for field, patterns in (("revenue_growth_pct_monthly", _GROWTH_PATTERNS), ("gross_margin_pct", _MARGIN_PATTERNS)):
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                found[field] = float(match.group(1))
                break
    return found


def _stated(inputs: Optional[FinancialInputs]) -> Dict[str, Any]:
    if inputs is None:
        return {}
    return {k: v for k, v in inputs.model_dump(exclude_none=True).items() if v != []}


async def extract_inputs(state: FinanceState) -> Dict[str, Any]:
    cfg = _cfg(state)
    explicit = state.get("explicit_inputs") or {}
    merged: Dict[str, Any] = {}
    dropped: List[str] = []

    if extract_numbers(_source_text(state)):  # skip the LLM call when there is nothing to extract
        extractor = get_llm(
            provider=cfg.provider,
            model_name=cfg.model_name,
            temperature=cfg.extract_temperature,
            max_tokens=cfg.extract_max_tokens,  # reasoning models spend part of this on thinking
        ).with_structured_output(FinancialInputs)
        documents = (state.get("retrieved_context") or "")[: cfg.extract_context_chars]

        if state.get("history_text"):
            # Numbers in the current message always win; earlier messages only fill what it leaves out.
            (current, d1), (earlier, d2) = await asyncio.gather(
                _extract_pass(state, extractor, documents, with_history=False),
                _extract_pass(state, extractor, documents, with_history=True),
            )
            answers = _answers_to_pending(state)
            if answers:
                # The message just answers Salma's questions ("8%"): the answers decide. A model that also put
                # one of those numbers into another field mis-assigned it, so that value is dropped.
                earlier_values = {
                    k: v for k, v in _stated(earlier).items()
                    if k in answers or not (isinstance(v, (int, float)) and float(v) in answers.values())
                }
                merged = {**earlier_values, **answers}
            else:
                merged = {**_stated(earlier), **_stated(current)}
            dropped = sorted(set(d1) | set(d2))
        else:
            current, dropped = await _extract_pass(state, extractor, documents, with_history=False)
            merged = {**_answers_to_pending(state), **_stated(current)}
        if dropped:
            logger.info("Dropped unverified extracted inputs: %s", dropped)

    # Backstop for the two percentages models most often miss or mis-scale.
    earlier_lines = [line for line in (state.get("history_text") or "").splitlines() if line.strip()]
    for text in [state.get("user_message", "")] + list(reversed(earlier_lines)):
        for field, value in _stated_percentages(text).items():
            if merged.get(field) is None:
                merged[field] = value

    # Explicit (form) inputs always win over text extraction.
    merged = {**merged, **{k: v for k, v in explicit.items() if v is not None}}
    notes: List[str] = []
    if (
        state.get("task") == "break_even"
        and merged.get("fixed_costs_monthly") is None
        and merged.get("monthly_expenses") is not None
    ):
        # Models often file "fixed costs of 20k a month" under monthly_expenses; for break-even that is the fixed cost.
        merged["fixed_costs_monthly"] = merged["monthly_expenses"]
        notes.append("The stated monthly costs are used as the fixed costs for break-even.")
    inputs = FinancialInputs.model_validate(merged)
    return {"inputs": inputs, "dropped_fields": dropped, "input_notes": notes}


_PER_ORDER_WORDS = re.compile(
    r"\b(products?|orders?|items?|pieces?|units?|shop|store|e-?commerce|sell|selling price|website price|basket)\b"
    r"|منتج|منتجات|اوردر|أوردر|طلبية|قطعة|القطعة|محل|متجر|سعر البيع|بنبيع",
    re.IGNORECASE,
)
_SUBSCRIPTION_WORDS = re.compile(
    r"\b(subscriptions?|subscribers?|saas|mrr|arr|churn|monthly plan|per seat|recurring)\b|اشتراك|اشتراكات|مشتركين",
    re.IGNORECASE,
)


def _unit_model_hint(state: FinanceState) -> Optional[str]:
    """Shop or subscription? Read from the founder's words when the numbers alone don't say."""
    text = " ".join(state.get(k, "") or "" for k in ("user_message", "history_text", "business_context"))
    if _SUBSCRIPTION_WORDS.search(text):
        return "subscription"
    if _PER_ORDER_WORDS.search(text):
        return "per_order"
    return None


def validate(state: FinanceState) -> Dict[str, Any]:
    return {"missing": missing_inputs(state["task"], state["inputs"], prefer=_unit_model_hint(state))}


def route_after_validate(state: FinanceState) -> Literal["ask_for_inputs", "compute"]:
    return "ask_for_inputs" if state.get("missing") else "compute"


def ask_for_inputs(state: FinanceState) -> Dict[str, Any]:
    lang = state.get("language", "en")
    questions = [MISSING_INPUT_QUESTIONS.get(f, {}).get(lang, f) for f in state.get("missing", [])]
    reply = NEEDS_INPUT_INTRO[lang] + "\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(questions, start=1))
    return {"status": "needs_input", "questions": questions, "reply": reply, "deliverable": None}


# ==============================================================================
# 5. Compute (engine) -> explain (LLM, number-checked) -> package
# ==============================================================================

def compute(state: FinanceState) -> Dict[str, Any]:
    try:
        analysis = compute_analysis(state["task"], state["inputs"], _cfg(state))
    except EngineError as exc:
        # The maths is undefined for these inputs (e.g. price below variable cost). That is a finding, not a crash.
        lang = state.get("language", "en")
        prefix = "مش هقدر أكمل الحساب بالأرقام دي: " if lang == "ar" else "I can't complete this calculation with these numbers: "
        return {"status": "done", "reply": prefix + str(exc), "deliverable": None}

    analysis.assumptions.extend(state.get("input_notes") or [])
    if state.get("dropped_fields"):
        analysis.warnings.append(
            "Some values could not be matched to your message and were ignored: " + ", ".join(state["dropped_fields"])
        )
    return {"analysis": analysis}


def route_after_compute(state: FinanceState) -> Literal["explain", "__end__"]:
    return "explain" if state.get("analysis") is not None else "__end__"


def _analysis_for_prompt(analysis: FinancialAnalysis) -> Dict[str, Any]:
    """Compact JSON for the explanation prompt (monthly rows summarised to save tokens)."""
    data = analysis.model_dump(exclude={"scenarios"})
    data["scenarios"] = [
        {
            "name": s.name,
            "revenue_growth_pct_monthly": s.revenue_growth_pct_monthly,
            "expense_multiplier": s.expense_multiplier,
            "ending_cash": s.ending_cash,
            "min_cash": s.min_cash,
            "min_cash_month": s.min_cash_month,
            "cash_out_month": s.cash_out_month,
            "break_even_month": s.break_even_month,
            "total_revenue": s.total_revenue,
        }
        for s in analysis.scenarios
    ]
    return data


async def explain(state: FinanceState) -> Dict[str, Any]:
    cfg = _cfg(state)
    analysis = state["analysis"]
    arabic = state.get("language") == "ar"
    prompt_data = _analysis_for_prompt(analysis)

    try:
        llm = get_llm(
            provider=cfg.provider,
            model_name=cfg.model_name,
            temperature=cfg.explain_temperature,
            max_tokens=cfg.max_tokens,
        )
        result = await llm.ainvoke(
            [
                ("system", SALMA_SYSTEM_PROMPT),
                ("human", EXPLAIN_PROMPT.format(
                    user_message=state["user_message"],
                    analysis_json=json.dumps(prompt_data, ensure_ascii=False, default=str),
                    language=_language_name(state),
                )),
            ]
        )
        text = str(getattr(result, "content", result) or "").strip()
        allowed = collect_numbers(analysis, state["user_message"])
        bad = unsupported_numbers(text, allowed, cfg.number_check_tolerance)
        if text and not bad:
            return {"explanation": text, "explanation_source": "llm"}
        logger.warning("Explanation rejected (empty or unsupported numbers %s); using deterministic summary.", bad[:5])
    except Exception:
        logger.warning("Finance explanation failed; using deterministic summary.", exc_info=True)

    return {"explanation": fallback_summary(analysis, arabic=arabic), "explanation_source": "fallback"}


def _first_point(summary: str) -> Optional[str]:
    for line in summary.splitlines():
        if line.startswith("- "):
            return line[2:].strip()
    return None


def package(state: FinanceState) -> Dict[str, Any]:
    analysis = state["analysis"]
    report = render_report(analysis)
    deliverable = DeliverableDraft(
        title=title_for(analysis),
        deliverable_type=DeliverableType.FINANCIAL_MODEL.value,
        content=report,
        summary=_first_point(fallback_summary(analysis)),
        metadata={
            "agent": "Salma",
            "domain": "finance",
            "task": analysis.task,
            "currency": analysis.currency,
            "data_status": analysis.data_status,
            "metrics": analysis.metrics,
            "explanation_source": state.get("explanation_source"),
            "dropped_inputs": state.get("dropped_fields", []),
            "structured_output": analysis.model_dump(),
        },
    )
    return {"status": "done", "reply": state.get("explanation", ""), "deliverable": deliverable}


# ==============================================================================
# 6. Concept questions
# ==============================================================================

async def answer_concept(state: FinanceState) -> Dict[str, Any]:
    cfg = _cfg(state)
    hits = search_finance_knowledge(state["user_message"])
    knowledge = "\n\n".join(h["text"] for h in hits) or "No matching notes."
    try:
        llm = get_llm(
            provider=cfg.provider,
            model_name=cfg.model_name,
            temperature=cfg.explain_temperature,
            max_tokens=cfg.max_tokens,
        )
        result = await llm.ainvoke(
            [
                ("system", SALMA_SYSTEM_PROMPT),
                ("human", CONCEPT_PROMPT.format(
                    user_message=state["user_message"],
                    knowledge=knowledge,
                    business_context=state.get("business_context") or "None",
                    language=_language_name(state),
                )),
            ]
        )
        text = str(getattr(result, "content", result) or "").strip()
    except Exception:
        logger.warning("Finance concept answer failed; returning knowledge-base notes.", exc_info=True)
        text = ""
    if not text:
        text = hits[0]["text"] if hits else (
            "مش لاقية معلومة كفاية للإجابة دي." if state.get("language") == "ar"
            else "I don't have enough information to answer that yet."
        )
    return {"status": "done", "reply": text, "deliverable": None}


# ==============================================================================
# 7. Graph assembly
# ==============================================================================

def create_finance_graph(for_streaming: bool = False) -> Any:
    """
    for_streaming=False: the full workflow (used by run_finance_agent).
    for_streaming=True : stops after `compute` (and before concept answers) so
                         stream_finance_agent can stream the explanation itself,
                         line by line, with the number check applied before display.
    """
    workflow = StateGraph(FinanceState)

    workflow.add_node("classify", classify)
    workflow.add_node("gather_context", gather_context)
    workflow.add_node("extract_inputs", extract_inputs)
    workflow.add_node("validate", validate)
    workflow.add_node("ask_for_inputs", ask_for_inputs)
    workflow.add_node("compute", compute)

    workflow.add_edge(START, "classify")
    workflow.add_edge("classify", "gather_context")
    workflow.add_edge("extract_inputs", "validate")
    workflow.add_conditional_edges("validate", route_after_validate, ["ask_for_inputs", "compute"])
    workflow.add_edge("ask_for_inputs", END)

    if for_streaming:
        workflow.add_conditional_edges(
            "gather_context", route_after_context, {"answer_concept": END, "extract_inputs": "extract_inputs"}
        )
        workflow.add_edge("compute", END)
    else:
        workflow.add_node("answer_concept", answer_concept)
        workflow.add_node("explain", explain)
        workflow.add_node("package", package)
        workflow.add_conditional_edges("gather_context", route_after_context, ["answer_concept", "extract_inputs"])
        workflow.add_edge("answer_concept", END)
        workflow.add_conditional_edges("compute", route_after_compute, {"explain": "explain", "__end__": END})
        workflow.add_edge("explain", "package")
        workflow.add_edge("package", END)

    return workflow.compile()


finance_agent_graph = create_finance_graph()
finance_stream_graph = create_finance_graph(for_streaming=True)


# ==============================================================================
# 8. Public interfaces
# ==============================================================================

def _history_text(history: Optional[List[BaseMessage]], limit: int = 6) -> str:
    """Founder's recent messages, so numbers given earlier in the chat are not asked for again."""
    if not history:
        return ""
    human = [str(m.content) for m in history if isinstance(m, HumanMessage) and m.content]
    return "\n".join(human[-limit:])


def _last_reply(history: Optional[List[BaseMessage]]) -> str:
    """Salma's most recent reply, to know which numbers she just asked for."""
    for message in reversed(history or []):
        if isinstance(message, AIMessage):
            return str(message.content or "")
    return ""


def _prepare_state(
    user_message: str,
    workspace_id: str,
    business_context: str,
    custom_instructions: Optional[str],
    financial_inputs: Optional[Union[Dict[str, Any], FinancialInputs]],
    task: Optional[FinanceTask],
    conversation_history: Optional[List[BaseMessage]],
    config: Optional[FinanceAgentConfig],
) -> FinanceState:
    if not user_message or not user_message.strip():
        raise ValueError("user_message must not be empty.")
    if not workspace_id or not str(workspace_id).strip():
        raise ValueError("workspace_id must not be empty.")

    # Only fields the caller actually set, so form defaults never overwrite values stated in text.
    explicit: Dict[str, Any] = {}
    if isinstance(financial_inputs, FinancialInputs):
        explicit = financial_inputs.model_dump(exclude_none=True, exclude_unset=True)
    elif financial_inputs:
        explicit = FinancialInputs.model_validate(financial_inputs).model_dump(exclude_none=True, exclude_unset=True)

    context = (business_context or "").strip()
    if custom_instructions and custom_instructions.strip():
        context = (context + "\n\nWorkspace instructions for Salma:\n" + custom_instructions.strip()).strip()

    return {
        "user_message": user_message.strip(),
        "workspace_id": str(workspace_id).strip(),
        "business_context": context,
        "history_text": _history_text(conversation_history),
        "last_reply": _last_reply(conversation_history),
        "explicit_inputs": explicit,
        "forced_task": task,
        "config": config or finance_config,
        "language": "ar" if _ARABIC.search(user_message) else "en",
    }


def _failed_response(language: str) -> FinanceAgentResponse:
    return FinanceAgentResponse(
        reply=("حصلت مشكلة وأنا بحسب. جرّب تاني بعد شوية." if language == "ar"
               else "Something went wrong while running the analysis. Please try again."),
        status="failed",
    )


def _to_response(out: FinanceState) -> FinanceAgentResponse:
    language = out.get("language", "en")
    analysis = out.get("analysis")
    status = out.get("status", "done")
    follow_ups = list(FOLLOW_UPS[language]) if status == "done" and analysis else []
    upsells: List[Dict[str, Any]] = []
    if status == "done":
        upsells, extra = suggest_specialist(out.get("task"), analysis, out.get("user_message", ""), language)
        follow_ups = extra + follow_ups
    return FinanceAgentResponse(
        reply=out.get("reply", ""),
        status=status,
        task=out.get("task"),
        missing_inputs=out.get("missing", []) if status == "needs_input" else [],
        questions=out.get("questions", []),
        metrics=analysis.metrics if analysis else {},
        analysis=analysis,
        deliverable=out.get("deliverable"),
        follow_up_suggestions=follow_ups,
        marketplace_upsells=upsells,
    )


async def _save_to_notion(state: FinanceState, conversation_id: str) -> FinanceAgentResponse:
    """Exports Salma's latest report in this chat to Notion (no LLM, no recalculation)."""
    reply, _link = await save_latest_report_to_notion(state["workspace_id"], conversation_id, state["language"])
    return FinanceAgentResponse(reply=reply, status="done")


async def run_finance_agent(
    user_message: str,
    workspace_id: str,
    business_context: str = "",
    custom_instructions: Optional[str] = None,
    financial_inputs: Optional[Union[Dict[str, Any], FinancialInputs]] = None,
    task: Optional[FinanceTask] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[FinanceAgentConfig] = None,
    callbacks: Optional[List[Any]] = None,
    conversation_id: Optional[str] = None,
) -> FinanceAgentResponse:
    """
    Runs Salma's finance workflow and returns the complete answer.

    Args:
        user_message: The founder's request (Arabic or English).
        workspace_id: Required tenant ID; RAG retrieval is scoped to it.
        business_context: Known startup facts (profile, stage, market).
        custom_instructions: Workspace-specific instructions for Salma.
        financial_inputs: Structured inputs from a form; these override values extracted from text.
        task: Force a task ("runway", "unit_economics", "break_even", "forecast", "concept").
        conversation_history: Earlier messages; the founder's numbers there are reused.
        config: Override FinanceAgentConfig (e.g. disable RAG in tests).
        callbacks: Optional LangChain callbacks (e.g. Langfuse tracing).
        conversation_id: The chat's ID on the platform. Enables "save this to Notion",
            which exports Salma's latest report in this chat.
    """
    state = _prepare_state(user_message, workspace_id, business_context, custom_instructions,
                           financial_inputs, task, conversation_history, config)
    if conversation_id and task is None and is_save_request(user_message):
        return await _save_to_notion(state, conversation_id)
    try:
        out: FinanceState = await finance_agent_graph.ainvoke(state, config={"callbacks": callbacks or []})
    except Exception:
        logger.error("Finance agent failed for workspace %s.", workspace_id, exc_info=True)
        return _failed_response(state["language"])
    return _to_response(out)


# ==============================================================================
# 9. Streaming
# ==============================================================================

_STAGE_MESSAGES: Dict[str, Dict[str, str]] = {
    "classify": {"en": "Salma is reading your question...", "ar": "سلمى بتقرا سؤالك..."},
    "gather_context": {"en": "Checking your workspace documents...", "ar": "بتراجع مستندات شركتك..."},
    "extract_inputs": {"en": "Picking out the numbers you gave...", "ar": "بتطلّع الأرقام اللي ذكرتها..."},
    "compute": {"en": "Running the calculation engine...", "ar": "بتشغّل محرك الحسابات..."},
    "explain": {"en": "Writing the explanation...", "ar": "بتكتب الشرح..."},
}

# A sentence or line is released to the screen only once it is complete and its numbers are verified.
_SEGMENT_END = re.compile(r"(\n|[.!?؟](?=\s))")


def _status(stage: str, language: str) -> Dict[str, Any]:
    return {"event": "status", "data": {"stage": f"finance_{stage}", "message": _STAGE_MESSAGES[stage][language]}}


def _token(text: str) -> Dict[str, Any]:
    return {"event": "token", "data": {"text": text}}


def _chunks(text: str, words: int = 6) -> List[str]:
    parts = text.split(" ")
    return [" ".join(parts[i:i + words]) + (" " if i + words < len(parts) else "") for i in range(0, len(parts), words)]


async def _stream_verified_explanation(state: FinanceState, callbacks: Optional[List[Any]]) -> AsyncIterator[Dict[str, Any]]:
    """
    Streams the LLM explanation one complete sentence/line at a time. Each segment is shown only
    after its numbers match the engine's output. On the first unsupported number, streaming stops
    and the deterministic summary becomes the reply (the frontend replaces the text on `done`).
    Sets state["explanation"] and state["explanation_source"].
    """
    cfg = _cfg(state)
    analysis = state["analysis"]
    allowed = collect_numbers(analysis, state["user_message"])
    shown: List[str] = []
    buffer = ""
    rejected = False

    def release(segment: str) -> bool:
        if unsupported_numbers(segment, allowed, cfg.number_check_tolerance):
            return False
        shown.append(segment)
        return True

    try:
        llm = get_llm(
            provider=cfg.provider,
            model_name=cfg.model_name,
            temperature=cfg.explain_temperature,
            max_tokens=cfg.max_tokens,
        )
        messages = [
            ("system", SALMA_SYSTEM_PROMPT),
            ("human", EXPLAIN_PROMPT.format(
                user_message=state["user_message"],
                analysis_json=json.dumps(_analysis_for_prompt(analysis), ensure_ascii=False, default=str),
                language=_language_name(state),
            )),
        ]
        async for chunk in llm.astream(messages, config={"callbacks": callbacks or []}):
            buffer += str(getattr(chunk, "content", chunk) or "")
            while True:
                match = _SEGMENT_END.search(buffer)
                if not match:
                    break
                segment, buffer = buffer[: match.end()], buffer[match.end():]
                if not release(segment):
                    rejected = True
                    break
                yield _token(segment)
            if rejected:
                break
        if not rejected and buffer:
            if release(buffer):
                yield _token(buffer)
            else:
                rejected = True
    except Exception:
        logger.warning("Streaming explanation failed; using deterministic summary.", exc_info=True)
        rejected = True

    text = "".join(shown).strip()
    if rejected or not text:
        if rejected:
            logger.warning("Streamed explanation stopped at an unsupported number; using deterministic summary.")
        fallback = fallback_summary(analysis, arabic=state.get("language") == "ar")
        if not shown:  # nothing on screen yet: stream the verified summary instead
            for piece in _chunks(fallback):
                yield _token(piece)
        state["explanation"], state["explanation_source"] = fallback, "fallback"
    else:
        state["explanation"], state["explanation_source"] = text, "llm"


async def _stream_concept_answer(state: FinanceState, callbacks: Optional[List[Any]]) -> AsyncIterator[Dict[str, Any]]:
    """Concept answers come from the knowledge base, not the engine, so tokens stream straight through."""
    cfg = _cfg(state)
    hits = search_finance_knowledge(state["user_message"])
    knowledge = "\n\n".join(h["text"] for h in hits) or "No matching notes."
    parts: List[str] = []
    try:
        llm = get_llm(provider=cfg.provider, model_name=cfg.model_name,
                      temperature=cfg.explain_temperature, max_tokens=cfg.max_tokens)
        messages = [
            ("system", SALMA_SYSTEM_PROMPT),
            ("human", CONCEPT_PROMPT.format(
                user_message=state["user_message"],
                knowledge=knowledge,
                business_context=state.get("business_context") or "None",
                language=_language_name(state),
            )),
        ]
        async for chunk in llm.astream(messages, config={"callbacks": callbacks or []}):
            piece = str(getattr(chunk, "content", chunk) or "")
            if piece:
                parts.append(piece)
                yield _token(piece)
    except Exception:
        logger.warning("Streaming concept answer failed; returning knowledge-base notes.", exc_info=True)
    text = "".join(parts).strip()
    if not text:
        text = hits[0]["text"] if hits else (
            "مش لاقية معلومة كفاية للإجابة دي." if state.get("language") == "ar"
            else "I don't have enough information to answer that yet."
        )
        for piece in _chunks(text):
            yield _token(piece)
    state.update({"status": "done", "reply": text, "deliverable": None})


async def stream_finance_agent(
    user_message: str,
    workspace_id: str,
    business_context: str = "",
    custom_instructions: Optional[str] = None,
    financial_inputs: Optional[Union[Dict[str, Any], FinancialInputs]] = None,
    task: Optional[FinanceTask] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[FinanceAgentConfig] = None,
    callbacks: Optional[List[Any]] = None,
    conversation_id: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Streams Salma's work with the same event shape as the other agents:
        {"event": "status", "data": {"stage": ..., "message": ...}}   one per finished step
        {"event": "token",  "data": {"text": ...}}                    verified answer text
        {"event": "result", "data": FinanceAgentResponse}             always last
    Numbers are never streamed before they are checked against the engine.
    """
    state = _prepare_state(user_message, workspace_id, business_context, custom_instructions,
                           financial_inputs, task, conversation_history, config)
    language = state["language"]
    if conversation_id and task is None and is_save_request(user_message):
        yield {"event": "status", "data": {"stage": "finance_notion", "message":
               "بتحفظ التقرير في نوشن..." if language == "ar" else "Saving the report to Notion..."}}
        saved = await _save_to_notion(state, conversation_id)
        yield _token(saved.reply)
        yield {"event": "result", "data": saved}
        return
    try:
        yield _status("classify", language)
        async for update in finance_stream_graph.astream(
            state, config={"callbacks": callbacks or []}, stream_mode="updates"
        ):
            for node, delta in update.items():
                if isinstance(delta, dict):
                    state.update(delta)
                next_stage = {"classify": "gather_context", "gather_context": "extract_inputs",
                              "validate": "compute"}.get(node)
                if next_stage == "gather_context" and not _cfg(state).enable_rag:
                    next_stage = None  # nothing to search; "extract_inputs" is announced after gather_context
                if next_stage == "extract_inputs" and state.get("task") == "concept":
                    next_stage = None
                if next_stage == "compute" and state.get("missing"):
                    next_stage = None
                if next_stage:
                    yield _status(next_stage, language)

        if state.get("task") == "concept" and not state.get("reply"):
            async for event in _stream_concept_answer(state, callbacks):
                yield event
        elif state.get("analysis") is not None:
            yield _status("explain", language)
            async for event in _stream_verified_explanation(state, callbacks):
                yield event
            state.update(package(state))
        else:
            # needs_input questions or an engine finding: deterministic text, send it as-is
            for piece in _chunks(state.get("reply", "")):
                yield _token(piece)
    except Exception:
        logger.error("Finance streaming failed for workspace %s.", workspace_id, exc_info=True)
        failed = _failed_response(language)
        for piece in _chunks(failed.reply):
            yield _token(piece)
        yield {"event": "result", "data": failed}
        return

    yield {"event": "result", "data": _to_response(state)}


async def finance_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Standard LangGraph node interface for the orchestrator (same contract as sales_node)."""
    raw_messages = state.get("messages", [])
    workspace_id = state.get("workspace_id")

    last_user_message = ""
    last_index = -1
    for index in range(len(raw_messages) - 1, -1, -1):
        msg = raw_messages[index]
        if isinstance(msg, HumanMessage) or (isinstance(msg, dict) and msg.get("role") == "user"):
            last_user_message = msg.content if hasattr(msg, "content") else msg.get("content", "")
            last_index = index
            break

    history: List[BaseMessage] = []
    for m in raw_messages[:last_index] if last_index >= 0 else raw_messages:
        if isinstance(m, BaseMessage):
            history.append(m)
        elif isinstance(m, dict):
            if m.get("role") == "user":
                history.append(HumanMessage(content=m.get("content", "")))
            elif m.get("role") == "assistant":
                history.append(AIMessage(content=m.get("content", "")))

    output = await run_finance_agent(
        user_message=last_user_message or "Help me understand my startup's finances.",
        workspace_id=workspace_id or "",
        business_context=state.get("business_context", ""),
        financial_inputs=state.get("financial_inputs"),
        conversation_history=history,
    )

    new_message = AIMessage(
        content=output.reply,
        name="Salma",
        additional_kwargs={
            "agent_name": "Salma",
            "role": "Financial Analyst",
            "status": output.status,
            "questions": output.questions,
            "metrics": output.metrics,
            "follow_up_suggestions": output.follow_up_suggestions,
        },
    )
    deliverables = list(state.get("deliverables", []))
    if output.deliverable:
        deliverables.append(output.deliverable)

    return {
        "messages": [new_message],
        "active_agent": "finance",
        "deliverables": deliverables,
    }
