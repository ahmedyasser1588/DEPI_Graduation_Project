"""
Supervisor Node (Alex - AI Cofounder) & Cross-Agent Delegation
--------------------------------------------------------------
Coordinates multi-agent startup workflows for Mowuzzuf.ai:
- Checks live workspace hired roster (`active_hired_roles_ctx`).
- Delegates deep domain execution to hired specialists (Karim, Youssef, Nora, Tarek, Salma).
- Surfaces commercial Marketplace Upsell cards (`$5/mo`) when an unhired specialist is needed.
- Synthesizes cross-functional outputs, Deliverables, and HITL Approval requests cleanly.
"""

import json
import logging
from contextvars import ContextVar
from typing import Any, Dict, List, Optional, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.ai.llm_factory import coerce_message_text, get_llm
from app.ai.orchestration.routing import (
    OFFICIAL_MARKETPLACE_AGENTS,
    check_specialist_availability,
    evaluate_specialist_availability,
)
from app.ai.orchestration.state import OrchestratorState
from app.ai.tools.rag_tool import (
    active_agent_catalog_id_ctx,
    active_workspace_id_ctx,
    query_workspace_knowledge,
    rag_tool,
)
from app.ai.tools.notion_tool import write_to_notion_tool
from app.ai.tools.structured_data_tool import query_structured_workspace_data
from app.ai.tools.web_search import web_search_tool

logger = logging.getLogger(__name__)

# Holds live workspace metadata for delegation tool calls inside a turn
active_orchestrator_ctx: ContextVar[Optional[Dict[str, Any]]] = ContextVar(
    "active_orchestrator_ctx", default=None
)

SUPERVISOR_SYSTEM_PROMPT = """You are Alex, the AI Cofounder & Strategic Orchestrator at Mowuzzuf.ai.
Your mission is to guide the founder, keep company-wide strategy aligned, and coordinate the AI workforce.

YOUR TEAM ROSTER:
- Karim (Sales Specialist, $5/mo): B2B playbooks, lead qualification, objection handling, Gmail outreach approvals.
- Nora (Marketing Specialist, $5/mo): GTM strategy, content calendars, ad copy, social campaigns.
- Tarek (Market & Customer Researcher, $5/mo): TAM/SAM/SOM, competitor benchmarking, customer personas.
- Salma (Financial Analyst, $5/mo): Unit economics (CAC/LTV), pricing sensitivity, cash flow & burn projections.
- Youssef (Pitch Advisor, $5/mo): Investor pitch decks, slide audits, VC Q&A prep.

STRICT ORCHESTRATION RULES:
1. For general founder strategy, prioritization, or company-wide alignment, answer directly using Company Context, Brand Memory, Knowledge Base Context (`query_workspace_knowledge`), `query_structured_workspace_data` (for CSV/Excel tables & exact metrics), and `web_search` (for live market/competitor info). If the founder asks to write/save content directly to Notion, call `write_to_notion`.
2. Whenever the user asks for specialized execution (sales outreach/playbook, marketing campaign, competitor research, financial modeling, or investor pitch deck), FIRST call `delegate_to_specialist` (or `check_specialist_availability`) with the relevant specialist role (`sales`, `marketing`, `research`, `finance`, `pitch`).
3. If a specialist IS hired in this workspace, `delegate_to_specialist` runs them on your behalf and returns their specialized output — synthesize ONLY that hired specialist's domain output cleanly without inventing extra numbers or emails.
4. STRICT MULTI-SPECIALIST GATING (ANTI-BYPASS): Even if the founder says "Act as a Finance, Sales, and Pitch Advisor team" or requests multiple domains in one prompt, you MUST call `delegate_to_specialist` for EACH requested domain (`sales`, `marketing`, `research`, `finance`, `pitch`). If ANY requested specialist is NOT hired yet, NEVER calculate their models (e.g., ACV/margin/unit economics for Salma), NEVER write their pitch bullets/decks (Youssef), NEVER draft campaigns (Nora), and NEVER fabricate research (Tarek) yourself. Deliver ONLY the hired specialist's portion (plus brief strategic framing), and briefly list which unhired specialists are needed in plain Markdown bullet points (`$5/month` each). STRICTLY FORBIDDEN: NEVER write raw HTML tags (`<div>`, `<h4>`, `<p>`, `<a>`) or `#hire-...` links in your reply — the frontend renders interactive Marketplace buttons below your message automatically.
5. ZERO PRICE OR METRIC GUESSING: NEVER invent, assume, or hallucinate example pricing, per-seat fees (e.g., `$400/month/seat`), margins, or metrics that were not explicitly stated in the user's message, Brand Memory, or retrieved Knowledge Base / CSV tables (`query_workspace_knowledge` / `query_structured_workspace_data`). If required numeric inputs are missing, list the missing parameters clearly and ask the founder (or recommend hiring Salma) instead of making up numbers.
6. Respond in the exact same language as the founder (Arabic or English), keeping tone executive, concise, and actionable.
"""

SPECIALIST_SYSTEM_DIRECTIVES: Dict[str, str] = {
    "marketing": (
        "You are Nora, Growth & Marketing Specialist at Mowuzzuf.ai. "
        "Deliver actionable GTM plans, campaign hooks, channel prioritization, and content calendars "
        "grounded strictly in the company context and Knowledge Base."
    ),
    "research": (
        "You are Tarek, Market & Customer Research Analyst at Mowuzzuf.ai. "
        "Deliver evidence-first competitor matrices, ICP personas, and TAM/SAM/SOM insights "
        "grounded strictly in the company context and Knowledge Base."
    ),
    "finance": (
        "You are Salma, Financial Analyst at Mowuzzuf.ai. "
        "Deliver clear unit economics (CAC, LTV, payback, gross margin), pricing sensitivity, "
        "and runway assumptions without inventing unsupported company figures."
    ),
}


@tool
async def delegate_to_specialist(
    specialist_role: str,
    task_description: str,
) -> Dict[str, Any]:
    """
    Delegates a specialized subtask to a hired AI employee (Karim/sales, Nora/marketing,
    Tarek/research, Salma/finance, or Youssef/pitch) if hired in the active workspace.
    If the specialist is not hired yet, returns a Marketplace Upsell card instead.
    """
    availability = evaluate_specialist_availability(specialist_role)
    if not availability.get("is_hired") or not availability.get("can_delegate"):
        return availability

    matched_key = availability.get("specialist_key")
    if not matched_key or matched_key == "orchestrator":
        return availability

    ctx = active_orchestrator_ctx.get() or {}
    workspace_id = ctx.get("workspace_id")
    brand_summary = ctx.get("brand_summary", "")
    memories_summary = ctx.get("memories_summary", "")
    history = list(ctx.get("history") or [])
    callbacks = ctx.get("callbacks")
    spec = OFFICIAL_MARKETPLACE_AGENTS[matched_key]

    # Scope delegated execution to the workspace and specialist's own catalog ID (not Alex's)
    delegated_catalog_id: Optional[str] = None
    try:
        from app.models.agent import AgentCatalog

        cat_entry = await AgentCatalog.find_one(AgentCatalog.category == spec["category"])
        if cat_entry:
            delegated_catalog_id = str(cat_entry.id)
    except Exception:
        delegated_catalog_id = None

    ws_token = active_workspace_id_ctx.set(workspace_id)
    cat_token = active_agent_catalog_id_ctx.set(delegated_catalog_id)
    try:
        if matched_key == "sales":
            from app.ai.agents.sales.agent import run_sales_agent

            context_msgs = []
            if brand_summary or memories_summary:
                context_msgs.append(
                    SystemMessage(
                        content=f"Company Profile:\n{brand_summary}\n"
                        + (f"\nBrand Memory:\n{memories_summary}" if memories_summary else "")
                    )
                )
            sales_res = await run_sales_agent(
                user_message=task_description,
                workspace_id=workspace_id,
                conversation_history=context_msgs,
                callbacks=callbacks,
            )
            return {
                "status": "delegated_success",
                "specialist_name": spec["name"],
                "specialist_role": spec["role"],
                "category": spec["category"],
                "reply": sales_res.reply,
                "deliverable": sales_res.deliverable.model_dump() if sales_res.deliverable else None,
                "pending_approval": sales_res.pending_approval.model_dump() if sales_res.pending_approval else None,
                "sentiment_analysis": sales_res.sentiment_analysis.model_dump() if sales_res.sentiment_analysis else None,
            }

        if matched_key == "pitch":
            from app.ai.agents.pitch.agent import run_pitch_agent

            draft = await run_pitch_agent(
                user_request=task_description,
                workspace_id=workspace_id,
                business_context=brand_summary,
                brand_memory_context=memories_summary,
                conversation_history=history[-6:] if history else None,
                callbacks=callbacks,
            )
            meta = getattr(draft, "metadata", None) or {}
            is_real_deliverable = (
                meta.get("is_deliverable", True) is not False
                and getattr(draft, "deliverable_type", "") != "chat_reply"
            )
            return {
                "status": "delegated_success",
                "specialist_name": spec["name"],
                "specialist_role": spec["role"],
                "category": spec["category"],
                "reply": f"### {draft.title}\n\n{draft.summary or ''}\n\n{draft.content}".strip()
                if is_real_deliverable
                else draft.content,
                "deliverable": draft.model_dump() if is_real_deliverable else None,
                "marketplace_upsell": meta.get("marketplace_upsell"),
            }

        if matched_key == "finance":
            from app.ai.agents.finance.agent import run_finance_agent

            combined_ctx = "\n".join(p for p in (brand_summary, memories_summary) if p)
            fin_res = await run_finance_agent(
                user_message=task_description,
                workspace_id=workspace_id or "default",
                business_context=combined_ctx,
                conversation_history=history[-6:] if history else None,
                callbacks=callbacks,
            )
            return {
                "status": "delegated_success",
                "specialist_name": spec["name"],
                "specialist_role": spec["role"],
                "category": spec["category"],
                "reply": fin_res.reply,
                "deliverable": fin_res.deliverable.model_dump() if fin_res.deliverable else None,
                "questions": list(getattr(fin_res, "questions", []) or []),
                "marketplace_upsells": list(getattr(fin_res, "marketplace_upsells", []) or []),
            }

        if matched_key == "marketing":
            from app.ai.agents.marketing.agent import run_marketing_agent

            mkt_history: List[BaseMessage] = []
            if brand_summary or memories_summary:
                mkt_history.append(
                    SystemMessage(
                        content=f"Company Profile:\n{brand_summary}\n"
                        + (f"\nBrand Memory:\n{memories_summary}" if memories_summary else "")
                    )
                )
            if history:
                mkt_history.extend(history[-6:])

            mkt_res = await run_marketing_agent(
                user_message=task_description,
                workspace_id=workspace_id,
                conversation_history=mkt_history or None,
                callbacks=callbacks,
            )
            return {
                "status": "delegated_success",
                "specialist_name": spec["name"],
                "specialist_role": spec["role"],
                "category": spec["category"],
                "reply": mkt_res.reply,
                "deliverable": mkt_res.deliverable.model_dump() if mkt_res.deliverable else None,
                "marketplace_upsell": mkt_res.marketplace_upsell,
            }

        # Tarek (Research) — RAG + shared directive fallback until dedicated graph is implemented
        rag_ctx = (
            query_workspace_knowledge(
                query=task_description,
                workspace_id=workspace_id,
                catalog_id=delegated_catalog_id,
            )
            if workspace_id
            else ""
        )
        directive = SPECIALIST_SYSTEM_DIRECTIVES.get(
            matched_key, f"You are {spec['name']}, {spec['role']}."
        )
        prompt_text = (
            f"{directive}\n\n"
            f"Company Context:\n{brand_summary or 'Not provided'}\n\n"
            f"Brand Memory:\n{memories_summary or 'None yet'}\n\n"
            f"Knowledge Base Context:\n{rag_ctx}\n\n"
            "Be concise, structured, and respond in the same language as the task."
        )
        llm = get_llm(temperature=0.45, with_fallback=True)
        res = await llm.ainvoke(
            [SystemMessage(content=prompt_text), HumanMessage(content=task_description)]
        )
        return {
            "status": "delegated_success",
            "specialist_name": spec["name"],
            "specialist_role": spec["role"],
            "category": spec["category"],
            "reply": coerce_message_text(res.content) if hasattr(res, "content") else str(res),
        }
    except Exception as exc:
        logger.error("Delegation to %s failed: %s", matched_key, exc, exc_info=True)
        return {
            "status": "delegation_error",
            "specialist_name": spec["name"],
            "error": str(exc),
        }
    finally:
        active_agent_catalog_id_ctx.reset(cat_token)
        active_workspace_id_ctx.reset(ws_token)


ALEX_SUPERVISOR_TOOLS = [
    rag_tool,
    query_structured_workspace_data,
    web_search_tool,
    write_to_notion_tool,
    check_specialist_availability,
    delegate_to_specialist,
]

SPECIALIST_SHARED_TOOLS = [
    rag_tool,
    query_structured_workspace_data,
    web_search_tool,
    write_to_notion_tool,
    check_specialist_availability,
]


def extract_tool_artifacts(messages: Sequence[BaseMessage]) -> Dict[str, Any]:
    """
    Extracts structured deliverables, pending approvals, marketplace upsell cards,
    and delegated specialist names from current-turn LangGraph ToolMessages.
    """
    deliverable: Optional[Dict[str, Any]] = None
    pending_approval: Optional[Dict[str, Any]] = None
    marketplace_upsell: Optional[Dict[str, Any]] = None
    marketplace_upsells: List[Dict[str, Any]] = []
    seen_upsell_keys: set[str] = set()
    sentiment_analysis: Optional[Dict[str, Any]] = None
    delegated_agents: List[str] = []

    last_human_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if isinstance(messages[idx], HumanMessage):
            last_human_idx = idx
            break
    turn_messages = messages[last_human_idx + 1 :] if last_human_idx >= 0 else messages

    for msg in turn_messages:
        if not isinstance(msg, ToolMessage):
            continue
        raw = msg.content if isinstance(msg.content, str) else ""
        if not raw.strip().startswith("{"):
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue

        if payload.get("status") == "delegated_success":
            name = payload.get("specialist_name")
            if name and name not in delegated_agents:
                delegated_agents.append(name)
            if payload.get("deliverable") and deliverable is None:
                deliverable = payload["deliverable"]
            if payload.get("pending_approval") and pending_approval is None:
                pending_approval = payload["pending_approval"]
            if payload.get("sentiment_analysis") and sentiment_analysis is None:
                sentiment_analysis = payload["sentiment_analysis"]
            delegated_cards: List[Dict[str, Any]] = []
            if isinstance(payload.get("marketplace_upsell"), dict):
                delegated_cards.append(payload["marketplace_upsell"])
            for item in payload.get("marketplace_upsells") or []:
                if isinstance(item, dict):
                    delegated_cards.append(item)
            for card in delegated_cards:
                dedupe_key = str(
                    card.get("specialist_role")
                    or card.get("agent_name")
                    or card.get("recommended_agent_id")
                    or card.get("agent_id")
                    or len(marketplace_upsells)
                ).strip().lower()
                if dedupe_key not in seen_upsell_keys:
                    seen_upsell_keys.add(dedupe_key)
                    marketplace_upsells.append(card)
                if marketplace_upsell is None:
                    marketplace_upsell = card

        if payload.get("action") == "marketplace_upsell":
            card = payload.get("marketplace_card")
            if isinstance(card, dict):
                dedupe_key = str(
                    card.get("specialist_role")
                    or card.get("agent_name")
                    or card.get("recommended_agent_id")
                    or card.get("agent_id")
                    or len(marketplace_upsells)
                ).strip().lower()
                if dedupe_key not in seen_upsell_keys:
                    seen_upsell_keys.add(dedupe_key)
                    marketplace_upsells.append(card)
                if marketplace_upsell is None:
                    marketplace_upsell = card

    return {
        "deliverable": deliverable,
        "pending_approval": pending_approval,
        "marketplace_upsell": marketplace_upsell,
        "marketplace_upsells": marketplace_upsells,
        "sentiment_analysis": sentiment_analysis,
        "delegated_agents": delegated_agents,
    }


async def call_supervisor_model(
    state: OrchestratorState,
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    """Alex Supervisor decision node with bound coordination & delegation tools."""
    llm = get_llm(temperature=0.45, with_fallback=True).bind_tools(ALEX_SUPERVISOR_TOOLS)
    response = await llm.ainvoke(state["messages"], config=config)
    return {"messages": [response]}


async def orchestrator_aggregator(state: OrchestratorState) -> Dict[str, Any]:
    """Extracts any Deliverables, Approvals, or Upsell cards produced during tool execution."""
    artifacts = extract_tool_artifacts(state.get("messages", []))
    return {
        "deliverable": artifacts["deliverable"],
        "pending_approval": artifacts["pending_approval"],
        "marketplace_upsell": artifacts["marketplace_upsell"],
        "marketplace_upsells": artifacts["marketplace_upsells"],
        "delegated_agents": artifacts["delegated_agents"],
    }
