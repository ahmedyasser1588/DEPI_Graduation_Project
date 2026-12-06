"""
Sales Agent StateGraph (Karim - Deal Closer)
--------------------------------------------
Implements Karim's reasoning and tool-calling execution as a compiled LangGraph StateGraph:
- Nodes:
    * `agent`: Invokes the sales LLM with tool binding.
    * `tools`: Executes tool calls via LangGraph's prebuilt ToolNode.
    * `deliverable_evaluator`: Detects playbook requests and packages official Deliverables.
- Edges:
    * START -> `agent`
    * `agent` -> (conditional: `should_continue`) -> `tools` OR `deliverable_evaluator`
    * `tools` -> `agent` (ReAct feedback loop)
    * `deliverable_evaluator` -> END
"""

import json
import logging
import re
from typing import Annotated, AsyncGenerator, Sequence, TypedDict, Optional, List, Dict, Any, Literal

from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

# Configuration, Prompts, Tools & Schemas
from app.ai.agents.sales.config import sales_config, SalesAgentConfig
from app.ai.agents.sales.prompts import SALES_SYSTEM_PROMPT
from app.ai.agents.sales.schemas import (
    SalesAgentResponse,
    SalesPlaybookDeliverable,
    LeadSentimentAnalysis,
    PendingApprovalAction,
)
from app.ai.agents.sales.tools import SALES_TOOLS, query_workspace_knowledge
from app.ai.tools import ALL_SHARED_TOOLS
from app.ai.tools.rag_tool import active_workspace_id_ctx
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType
from app.ai.llm_factory import get_llm, trim_context_block, trim_history_messages

logger = logging.getLogger(__name__)


# ==============================================================================
# 1. Full Tools Registry (Sales Specialist + Shared Capabilities)
# ==============================================================================

# Karim has his own sales calculators + access to shared tools (web search, calculator, database)
ACTIVE_SALES_TOOLS = SALES_TOOLS + ALL_SHARED_TOOLS


# ==============================================================================
# 2. Sales Agent State Definition
# ==============================================================================

class SalesAgentState(TypedDict):
    """Internal StateGraph state schema for Karim with advanced agentic tracking."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    workspace_id: Optional[str]
    deliverable: Optional[DeliverableDraft]
    sentiment_analysis: Optional[LeadSentimentAnalysis]
    pending_approval: Optional[PendingApprovalAction]
    marketplace_upsell: Optional[Dict[str, Any]]


# ==============================================================================
# 3. LLM Model Resolver
# ==============================================================================

def get_sales_llm(config: Optional[SalesAgentConfig] = None) -> BaseChatModel:
    """
    Retrieves the resilient LLM instance using the centralized LLMFactory.
    Dynamically adapts to whichever provider is available (Groq, OpenAI, Google).
    """
    cfg = config or sales_config
    return get_llm(
        provider=cfg.provider,
        model_name=cfg.model_name,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
        with_fallback=True,
    )


# ==============================================================================
# 4. StateGraph Nodes & Conditional Edges
# ==============================================================================

_PLAYBOOK_TRIGGERS = [
    "sales playbook", "خطة مبيعات", "استراتيجية مبيعات", "دليل مبيعات",
    "conversion funnel", "خطة تحويل", "sales strategy", "playbook",
    "كتالوج مبيعات", "دليل المبيعات"
]

def _is_playbook_requested(message: str) -> bool:
    """Detects if the user prompt requests a comprehensive Sales Playbook deliverable."""
    msg_lower = message.lower()
    return any(trigger in msg_lower for trigger in _PLAYBOOK_TRIGGERS)


async def call_sales_model(
    state: SalesAgentState,
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    """
    Node 1: Executes the LLM with tool binding (forwarding config for live token streaming & callbacks).
    """
    llm = get_sales_llm()
    llm_with_tools = llm.bind_tools(ACTIVE_SALES_TOOLS)

    response = await llm_with_tools.ainvoke(state["messages"], config=config)
    return {"messages": [response]}


def should_continue(state: SalesAgentState) -> Literal["tools", "deliverable_evaluator"]:
    """
    Conditional Edge: Checks if the LLM output requested tool calls.
    - If tool calls exist: Route to `tools` node.
    - If no tool calls: Route to `deliverable_evaluator` node.
    """
    messages = state["messages"]
    last_message = messages[-1]

    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return "deliverable_evaluator"


def _analyze_lead_sentiment(text: str) -> LeadSentimentAnalysis:
    """Extracts prospect sentiment, buying intent, and signals from conversation."""
    lower = text.lower()
    signals = []
    sentiment = "curious"
    intent_score = 0.5
    closing_tactic = "Value Demonstration"

    # Buying signals
    if any(k in lower for k in ["كم السعر", "بكم", "pricing", "cost", "how much", "اشتراك", "عقد"]):
        signals.append("Pricing & Investment Inquiry")
        intent_score += 0.2
    if any(k in lower for k in ["طريقة الدفع", "contract", "payment", "فاتورة", "visa", "start now", "جاهز"]):
        signals.append("Immediate Purchase Intent")
        sentiment = "ready_to_buy"
        intent_score = 0.95
        closing_tactic = "Direct Close (Urgency + Payment Link)"
    if any(k in lower for k in ["غالي", "expensive", "too much", "ميزانية", "budget", "discount", "خصم"]):
        signals.append("Price Resistance / Margin Scrutiny")
        sentiment = "price_resistant"
        intent_score = 0.45
        closing_tactic = "ROI Framing & Scope Reduction"
    if any(k in lower for k in ["منافس", "competitor", "غيركم", "بديل"]):
        signals.append("Competitor Comparison")
        sentiment = "skeptical"
        closing_tactic = "Differentiator Matrix (Feature Advantage)"

    intent_score = max(0.1, min(1.0, intent_score))
    return LeadSentimentAnalysis(
        sentiment=sentiment,
        buying_intent_score=intent_score,
        buying_signals=signals if signals else ["General Qualification Inquiry"],
        recommended_closing_tactic=closing_tactic,
    )


_COMMERCIAL_FIGURE_RE = re.compile(
    r"(?:\$|USD|EGP|SAR|EUR)\s*\d[\d,]*(?:\.\d+)?|"
    r"\d[\d,]*(?:\.\d+)?\s*(?:%|USD|EGP|SAR|EUR|جنيه|ريال|دولار|\$)",
    re.IGNORECASE,
)


def audit_sales_commercial_numbers(
    candidate_text: str,
    prior_messages: Sequence[BaseMessage],
) -> List[float]:
    """
    Reuses Salma's numeric grounding guardrails on prices, currencies, and discount %
    so Karim never pushes unverified commercial quotes into Deliverables or Gmail drafts.
    """
    snippets = _COMMERCIAL_FIGURE_RE.findall(candidate_text or "")
    if not snippets:
        return []

    from app.ai.agents.finance.guardrails import collect_numbers, unsupported_numbers

    source_texts = [
        getattr(m, "content", "")
        for m in prior_messages[:-1]
        if isinstance(getattr(m, "content", None), str)
    ]
    allowed = collect_numbers(*source_texts)
    return unsupported_numbers(" ".join(snippets), allowed, tolerance=0.01)


async def evaluate_deliverable(state: SalesAgentState) -> Dict[str, Any]:
    """
    Node 3: Evaluates whether to package a DeliverableDraft for Notion / MongoDB,
    and extracts HITL pending approvals, marketplace upsells, and buying signals.
    """
    messages = state["messages"]
    last_message = messages[-1]
    final_text = last_message.content if hasattr(last_message, "content") else str(last_message)

    # Check the initial human prompt for deliverable intent
    initial_user_prompt = ""
    for msg in messages:
        if isinstance(msg, HumanMessage):
            initial_user_prompt = str(msg.content)
            break

    ungrounded_figures = audit_sales_commercial_numbers(final_text, messages)

    deliverable_draft: Optional[DeliverableDraft] = None
    if _is_playbook_requested(initial_user_prompt):
        deliv_meta: Dict[str, Any] = {"agent": "Karim", "domain": "sales"}
        if ungrounded_figures:
            deliv_meta["ungrounded_commercial_numbers"] = ungrounded_figures
            deliv_meta["numeric_guardrail_warning"] = (
                f"Review quoted commercial figures not found in Knowledge Base/Calculators: {ungrounded_figures}"
            )
        deliverable_draft = DeliverableDraft(
            title="B2B Sales Playbook & Conversion Engine",
            deliverable_type=DeliverableType.SALES_PLAYBOOK.value,
            content=final_text,
            summary=f"Official Sales Playbook generated for workspace {state.get('workspace_id') or 'default'}.",
            metadata=deliv_meta,
        )

    # Check for HITL tool outputs or Marketplace upsells
    pending_approval: Optional[PendingApprovalAction] = None
    marketplace_upsell: Optional[Dict[str, Any]] = None

    for msg in messages:
        if not (hasattr(msg, "content") and isinstance(msg.content, str)):
            continue
        raw_content = msg.content.strip()

        parsed_tool_data: Optional[Dict[str, Any]] = None
        if raw_content.startswith("{") and raw_content.endswith("}"):
            try:
                candidate = json.loads(raw_content)
                if isinstance(candidate, dict):
                    parsed_tool_data = candidate
            except json.JSONDecodeError:
                parsed_tool_data = None

        if parsed_tool_data and parsed_tool_data.get("status") == "pending_founder_approval":
            recipient = parsed_tool_data.get("recipient", {})
            email_payload = parsed_tool_data.get("payload", {})
            pending_approval = PendingApprovalAction(
                action_type=parsed_tool_data.get("action_type", "email_outreach"),
                destination_platform=parsed_tool_data.get("destination_platform", "Gmail"),
                payload={
                    "recipient_name": recipient.get("name", ""),
                    "recipient_email": recipient.get("email", ""),
                    "subject": email_payload.get("subject", ""),
                    "body": email_payload.get("body", ""),
                    "stage": email_payload.get("stage", "Initial Contact"),
                },
                justification="Outbound email outreach prepared for prospect and requires founder approval.",
                requires_approval=True,
            )
        elif "pending_founder_approval" in raw_content or "Approval Center" in raw_content:
            if pending_approval is None:
                pending_approval = PendingApprovalAction(
                    action_type="email_outreach",
                    destination_platform="Gmail",
                    payload={"preview": final_text[:300]},
                    justification="Outbound email outreach prepared for prospect and requires founder approval.",
                    requires_approval=True,
                )

        if parsed_tool_data and parsed_tool_data.get("action") == "marketplace_upsell":
            card = parsed_tool_data.get("marketplace_card")
            if isinstance(card, dict):
                marketplace_upsell = card
        elif "marketplace_card" in raw_content or "Marketplace" in raw_content:
            if marketplace_upsell is None:
                for agent_key in ["Nora", "Tarek", "Salma", "Youssef"]:
                    if agent_key in raw_content:
                        marketplace_upsell = {
                            "agent_name": agent_key,
                            "price": "$5/month",
                            "cta": f"Hire {agent_key} from Marketplace",
                        }
                        break

    if pending_approval is not None:
        approval_text = json.dumps(pending_approval.payload, ensure_ascii=False)
        approval_ungrounded = audit_sales_commercial_numbers(approval_text, messages)
        if approval_ungrounded:
            pending_approval.justification += (
                f" | Warning: unverified commercial figure(s) {approval_ungrounded} detected — verify before sending."
            )

    sentiment = _analyze_lead_sentiment(initial_user_prompt)

    return {
        "deliverable": deliverable_draft,
        "sentiment_analysis": sentiment,
        "pending_approval": pending_approval,
        "marketplace_upsell": marketplace_upsell,
    }


# ==============================================================================
# 5. Graph Assembly & Compilation
# ==============================================================================

def create_sales_graph() -> Any:
    """
    Constructs and compiles the official LangGraph StateGraph for Karim.
    """
    workflow = StateGraph(SalesAgentState)

    # Add Nodes
    workflow.add_node("agent", call_sales_model)
    workflow.add_node("tools", ToolNode(ACTIVE_SALES_TOOLS))
    workflow.add_node("deliverable_evaluator", evaluate_deliverable)

    # Add Normal & Conditional Edges
    workflow.add_edge(START, "agent")
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "deliverable_evaluator": "deliverable_evaluator",
        }
    )
    # The ToolNode returns ToolMessages; loop back to agent to observe output
    workflow.add_edge("tools", "agent")
    workflow.add_edge("deliverable_evaluator", END)

    return workflow.compile()


# Singleton compiled graph instance
sales_agent_graph = create_sales_graph()


# ==============================================================================
# 6. High-Level Execution Interfaces
# ==============================================================================

def _prepare_sales_invocation(
    user_message: str,
    workspace_id: Optional[str] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[SalesAgentConfig] = None,
    callbacks: Optional[List[Any]] = None,
) -> tuple[SalesAgentState, Dict[str, Any]]:
    """Shared input & Langfuse callback assembly for invoke and real-time streaming runs."""
    cfg = config or sales_config

    brand_context = "No specific brand documentation uploaded yet. Use reasonable assumptions."
    if cfg.enable_rag and workspace_id:
        try:
            retrieved = query_workspace_knowledge(
                query=user_message,
                workspace_id=workspace_id,
                limit=cfg.rag_k,
            )
            if retrieved and retrieved.strip():
                brand_context = trim_context_block(retrieved, max_chars=3500)
        except Exception as e:
            logger.warning(f"RAG retrieval skipped for sales agent: {e}")

    full_system_prompt = (
        f"{SALES_SYSTEM_PROMPT}\n\n"
        f"--- VERIFIED BRAND KNOWLEDGE CONTEXT (FROM CHROMADB) ---\n"
        f"{brand_context}\n"
        f"---------------------------------------------------------"
    )

    initial_messages: List[BaseMessage] = [SystemMessage(content=full_system_prompt)]
    if conversation_history:
        sys_prefix = [m for m in conversation_history if isinstance(m, SystemMessage)]
        chat_turns = [m for m in conversation_history if not isinstance(m, SystemMessage)]
        initial_messages.extend(sys_prefix)
        initial_messages.extend(trim_history_messages(chat_turns, max_messages=10, max_total_chars=5500))
    initial_messages.append(HumanMessage(content=user_message))

    graph_input: SalesAgentState = {
        "messages": initial_messages,
        "workspace_id": workspace_id,
        "deliverable": None,
        "sentiment_analysis": None,
        "pending_approval": None,
        "marketplace_upsell": None,
    }

    invoke_config: Dict[str, Any] = {}
    if callbacks:
        invoke_config["callbacks"] = callbacks
    else:
        try:
            from app.services.observability import ObservabilityService
            auto_cbs = ObservabilityService.get_langfuse_callbacks(
                session_id=workspace_id,
                trace_name="karim_sales_agent",
                tags=["sales", "langgraph"],
            )
            if auto_cbs:
                invoke_config["callbacks"] = auto_cbs
        except Exception:
            pass

    return graph_input, invoke_config


def _build_sales_response(graph_output: Dict[str, Any], fallback_text: str = "") -> SalesAgentResponse:
    final_messages = graph_output.get("messages", [])
    final_reply_text = ""
    for msg in reversed(final_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final_reply_text = str(msg.content)
            break

    default_follow_ups = [
        "هل تحب نجهز سكريبت مكالمة الديمو (Discovery Call Script) بالحرف؟",
        "هل تريد حساب العائد الاستثماري (ROI) لأكبر باقة عندك لمواجهة اعتراض السعر؟",
        "هل تحب نكتب تسلسل رسائل التواصل البارد (Cold Outreach Sequence) لـ LinkedIn؟",
    ]

    return SalesAgentResponse(
        reply=final_reply_text or fallback_text,
        agent_name="Karim",
        role="Sales Specialist",
        deliverable=graph_output.get("deliverable"),
        follow_up_suggestions=default_follow_ups,
        sentiment_analysis=graph_output.get("sentiment_analysis"),
        pending_approval=graph_output.get("pending_approval"),
        marketplace_upsell=graph_output.get("marketplace_upsell"),
    )


_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")


def _sales_error_fallback_reply(user_message: str) -> str:
    if _ARABIC_CHAR_RE.search(user_message or ""):
        return "حصلت مشكلة مؤقتة أثناء التواصل مع خدمة الذكاء الاصطناعي. من فضلك حاول مرة تانية بعد لحظات."
    return "A temporary issue occurred while processing your sales request. Please try again shortly."


async def run_sales_agent(
    user_message: str,
    workspace_id: Optional[str] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[SalesAgentConfig] = None,
    callbacks: Optional[List[Any]] = None,
) -> SalesAgentResponse:
    """Executes Karim via his compiled LangGraph StateGraph with graceful server-error fallback."""
    ws_token = active_workspace_id_ctx.set(workspace_id) if workspace_id else None
    try:
        graph_input, invoke_config = _prepare_sales_invocation(
            user_message=user_message,
            workspace_id=workspace_id,
            conversation_history=conversation_history,
            config=config,
            callbacks=callbacks,
        )

        graph_output = (
            await sales_agent_graph.ainvoke(graph_input, config=invoke_config)
            if invoke_config
            else await sales_agent_graph.ainvoke(graph_input)
        )
        return _build_sales_response(graph_output)
    except Exception:
        logger.error("Sales agent failed for workspace %s.", workspace_id, exc_info=True)
        return SalesAgentResponse(
            reply=_sales_error_fallback_reply(user_message),
            agent_name="Karim",
            role="Sales Specialist",
            follow_up_suggestions=[],
        )
    finally:
        if ws_token is not None:
            active_workspace_id_ctx.reset(ws_token)


async def stream_sales_agent(
    user_message: str,
    workspace_id: Optional[str] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[SalesAgentConfig] = None,
    callbacks: Optional[List[Any]] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """Streams Karim's tool stages and live LLM tokens over LangGraph astream_events(v2)."""
    yield {"event": "status", "data": {"stage": "rag", "message": "Searching brand & sales playbook RAG..."}}
    graph_input, invoke_config = _prepare_sales_invocation(
        user_message=user_message,
        workspace_id=workspace_id,
        conversation_history=conversation_history,
        config=config,
        callbacks=callbacks,
    )

    yield {"event": "status", "data": {"stage": "thinking", "message": "Karim is analyzing your request..."}}
    streamed_chunks: List[str] = []
    final_output: Dict[str, Any] = {}
    ws_token = active_workspace_id_ctx.set(workspace_id) if workspace_id else None
    stream_failed = False
    try:
        async for ev in sales_agent_graph.astream_events(
            graph_input,
            config=invoke_config or None,
            version="v2",
        ):
            kind = ev.get("event")
            if kind == "on_tool_start":
                tool_name = ev.get("name", "tool")
                yield {
                    "event": "status",
                    "data": {"stage": "tool", "tool": tool_name, "message": f"Running {tool_name}..."},
                }
            elif kind == "on_chat_model_stream":
                chunk = ev.get("data", {}).get("chunk")
                chunk_text = getattr(chunk, "content", "") if chunk else ""
                has_tool_chunks = bool(getattr(chunk, "tool_call_chunks", None))
                if isinstance(chunk_text, str) and chunk_text and not has_tool_chunks:
                    streamed_chunks.append(chunk_text)
                    yield {"event": "token", "data": {"text": chunk_text}}
            elif kind == "on_chain_end" and ev.get("name") == "LangGraph":
                candidate = ev.get("data", {}).get("output")
                if isinstance(candidate, dict):
                    final_output = candidate
    except Exception:
        logger.error("Sales agent streaming failed for workspace %s.", workspace_id, exc_info=True)
        stream_failed = True
    finally:
        if ws_token is not None:
            active_workspace_id_ctx.reset(ws_token)

    fallback = _sales_error_fallback_reply(user_message) if stream_failed else "".join(streamed_chunks)
    response = _build_sales_response(final_output, fallback_text=fallback)
    if not streamed_chunks and response.reply:
        yield {"event": "token", "data": {"text": response.reply}}

    yield {"event": "result", "data": response}


async def sales_node(
    state: Dict[str, Any],
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    """
    LangGraph node adapter compatible with OrchestratorState (`brand_context`,
    `memories_context`, `deliverable`, `pending_approval`, `marketplace_upsell`,
    `delegated_agents`) and direct sales sub-graph calls.
    """
    raw_messages = list(state.get("messages") or [])
    workspace_id = state.get("workspace_id") or state.get("session_id")
    explicit_request = state.get("user_request") or state.get("input")

    if explicit_request:
        last_user_message = str(explicit_request)
        raw_history = raw_messages
    else:
        last_user_message = ""
        last_idx = -1
        for idx in range(len(raw_messages) - 1, -1, -1):
            msg = raw_messages[idx]
            if isinstance(msg, HumanMessage) or (isinstance(msg, dict) and msg.get("role") in {"user", "human"}):
                last_user_message = msg.content if hasattr(msg, "content") else msg.get("content", "")
                last_idx = idx
                break
        raw_history = raw_messages[:last_idx] if last_idx >= 0 else raw_messages[:-1]

    if not last_user_message:
        last_user_message = "أهلاً كريم، ساعدني في تحسين مبيعات شركتي."

    history: List[BaseMessage] = []
    brand_context = state.get("brand_context") or state.get("business_context") or ""
    memories_context = state.get("memories_context") or state.get("brand_memory_context") or ""
    if brand_context or memories_context:
        history.append(
            SystemMessage(
                content=f"Company Profile:\n{brand_context}\n"
                + (f"\nBrand Memory:\n{memories_context}" if memories_context else "")
            )
        )

    for m in raw_history:
        if isinstance(m, BaseMessage):
            history.append(m)
        elif isinstance(m, dict):
            role = m.get("role")
            content = m.get("content", "")
            if role in {"user", "human"}:
                history.append(HumanMessage(content=content))
            elif role in {"assistant", "ai"}:
                history.append(AIMessage(content=content))

    callbacks = state.get("callbacks")
    if callbacks is None and isinstance(config, dict):
        callbacks = config.get("callbacks")

    agent_output: SalesAgentResponse = await run_sales_agent(
        user_message=last_user_message,
        workspace_id=str(workspace_id) if workspace_id else None,
        conversation_history=history,
        callbacks=callbacks,
    )

    new_ai_message = AIMessage(
        content=agent_output.reply,
        name="Karim",
        additional_kwargs={
            "agent_name": "Karim",
            "role": "Sales Specialist",
            "follow_up_suggestions": agent_output.follow_up_suggestions,
        },
    )

    updated_deliverables = list(state.get("deliverables", []))
    if agent_output.deliverable:
        updated_deliverables.append(agent_output.deliverable)

    return {
        "messages": [new_ai_message],
        "active_agent": "sales",
        "delegated_agents": ["sales"],
        "deliverable": agent_output.deliverable.model_dump() if agent_output.deliverable else None,
        "deliverables": updated_deliverables,
        "pending_approval": agent_output.pending_approval.model_dump() if agent_output.pending_approval else None,
        "marketplace_upsell": agent_output.marketplace_upsell,
    }
