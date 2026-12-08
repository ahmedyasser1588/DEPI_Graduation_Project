"""
Chat & Agent Execution Orchestrator Controller (Phase 3)
--------------------------------------------------------
Manages workspace conversation threads, persisted chat history,
multi-agent routing (Karim Sales, Youssef Pitch, Alex Cofounder & specialists),
auto-persistence of generated Deliverables and HITL ApprovalRequests,
and Server-Sent Events (SSE) live response streaming.
"""

import asyncio
import json
import logging
import re
from typing import AsyncGenerator, Dict, Any, List, Optional, Tuple

from beanie import PydanticObjectId
from fastapi import HTTPException, status
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from app.ai.llm_factory import trim_context_block, trim_history_messages
from app.ai.orchestration.routing import active_hired_roles_ctx
from app.ai.tools.rag_tool import (
    active_agent_catalog_id_ctx,
    active_turn_sources_ctx,
    active_workspace_id_ctx,
    query_workspace_knowledge,
)

from app.core.security import parse_object_id, verify_workspace_access
from app.enums import (
    AgentCategory,
    AgentStatus,
    DeliverableType,
    MessageSender,
)
from app.models.agent import AgentCatalog, HiredAgent
from app.models.approval import ApprovalRequest, ApprovalStatus, ExternalActionType
from app.models.chat import ChatMessage, Conversation
from app.models.deliverable import Deliverable
from app.models.memory import BrandMemory
from app.models.user import User
from app.models.workspace import Workspace
from app.routes.schemas import (
    ChatMessageResponse,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationResponse,
    ConversationUpdateRequest,
)

logger = logging.getLogger(__name__)

_TRACKING_PREFIXES: Dict[AgentCategory, str] = {
    AgentCategory.SALES_SPECIALIST: "SALE",
    AgentCategory.MARKETING_SPECIALIST: "MKT",
    AgentCategory.MARKET_CUSTOMER_RESEARCHER: "RES",
    AgentCategory.FINANCIAL_ANALYST: "FIN",
    AgentCategory.PITCH_ADVISOR: "PITCH",
    AgentCategory.COFOUNDER_ORCHESTRATOR: "STRAT",
}


def _to_conversation_response(conv: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=str(conv.id),
        workspace_id=str(conv.workspace_id),
        hired_agent_id=str(conv.hired_agent_id),
        title=conv.title,
        is_pinned=conv.is_pinned,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _to_message_response(msg: ChatMessage) -> ChatMessageResponse:
    return ChatMessageResponse(
        id=str(msg.id),
        conversation_id=str(msg.conversation_id),
        workspace_id=str(msg.workspace_id),
        sender=msg.sender,
        sender_name=msg.sender_name,
        content=msg.content,
        thought_process=msg.thought_process,
        deliverable_ids=[str(d) for d in msg.deliverable_ids],
        metadata=msg.metadata,
        created_at=msg.created_at,
    )


_DEFAULT_TITLE_PREFIXES = ("new conversation", "chat with ")


def _is_default_conversation_title(title: Optional[str]) -> bool:
    t = (title or "").strip().lower()
    return not t or t == "new conversation" or t.startswith("chat with ")


def generate_conversation_title(prompt: str, max_len: int = 56) -> str:
    """Builds a concise thread title from the founder's opening prompt (EN & AR safe)."""
    cleaned = " ".join((prompt or "").split()).strip(" \"'`-•*#")
    if not cleaned:
        return "New Conversation"

    greeting_re = re.compile(
        r"^(?:السلام عليكم(?:\s+ورحمة الله(?:\s+وبركاته)?)?|اهلا(?:\s+بك)?|أهلاً(?:\s+بك)?|مرحبا|hi|hello|hey)(?:[\s,!،.:-]+)+",
        re.IGNORECASE,
    )
    stripped = greeting_re.sub("", cleaned).strip()
    if len(stripped) >= 8:
        cleaned = stripped

    if len(cleaned) <= max_len:
        return cleaned

    cut = cleaned[:max_len]
    last_space = cut.rfind(" ")
    if last_space >= max_len // 2:
        cut = cut[:last_space]
    return cut.rstrip(" ,،.;:-") + "..."


async def _load_recent_conversations_context(
    ws_id: PydanticObjectId,
    current_conversation_id: Optional[str] = None,
    max_convs: int = 3,
) -> str:
    """Summarizes recent prior workspace threads so new chats retain cross-session awareness."""
    try:
        current_conv_obj_id = PydanticObjectId(current_conversation_id) if current_conversation_id else None
    except Exception:
        current_conv_obj_id = None

    try:
        recent_convs = (
            await Conversation.find(
                Conversation.workspace_id == ws_id,
                Conversation.is_deleted == False,
            )
            .sort("-updated_at")
            .limit(max_convs + 3)
            .to_list()
        )
    except Exception as exc:
        logger.debug("Skipping cross-chat conversation scan: %s", exc)
        return ""

    blocks: List[str] = []
    for conv in recent_convs:
        if current_conv_obj_id is not None and conv.id == current_conv_obj_id:
            continue
        if len(blocks) >= max_convs:
            break
        try:
            msgs = (
                await ChatMessage.find(
                    ChatMessage.conversation_id == conv.id,
                    ChatMessage.is_deleted == False,
                )
                .sort("-created_at")
                .limit(4)
                .to_list()
            )
        except Exception:
            continue
        if not msgs:
            continue

        date_str = ""
        dt = getattr(conv, "updated_at", None) or getattr(conv, "created_at", None)
        if dt:
            try:
                date_str = f" ({dt.strftime('%Y-%m-%d')})"
            except Exception:
                date_str = ""

        lines = [f"- Thread \"{conv.title}\"{date_str}:"]
        for m in reversed(msgs):
            snippet = " ".join((m.content or "").split())
            if len(snippet) > 150:
                snippet = snippet[:147].rstrip() + "..."
            if not snippet:
                continue
            speaker = "Founder" if m.sender == MessageSender.USER else (m.sender_name or "Agent")
            lines.append(f"  * {speaker}: {snippet}")

        if len(lines) > 1:
            blocks.append("\n".join(lines))

    if not blocks:
        return ""

    summary = (
        "Recent Cross-Session Context (from earlier workspace threads — reference seamlessly if relevant):\n"
        + "\n".join(blocks)
    )
    return trim_context_block(summary, max_chars=1400)


async def _load_brand_summary(ws: Workspace) -> tuple[str, str]:
    """Builds concise workspace profile & durable brand memory context strings."""
    profile_parts = [f"Brand Name: {ws.name}"]
    if ws.industry:
        profile_parts.append(f"Industry: {ws.industry}")
    if ws.brand_description:
        profile_parts.append(f"Overview: {ws.brand_description}")
    if ws.target_audience:
        profile_parts.append(f"Target Audience / ICP: {ws.target_audience}")
    if ws.website_url:
        profile_parts.append(f"Website: {ws.website_url}")
    if ws.settings and ws.settings.brand_tone:
        profile_parts.append(f"Brand Tone: {ws.settings.brand_tone}")

    memories = await BrandMemory.find(
        BrandMemory.workspace_id == ws.id,
        BrandMemory.is_deleted == False,
    ).to_list()
    memory_lines = [
        f"- [{m.category}] {m.title}: {m.content}"
        for m in memories[:15]
    ]
    return "\n".join(profile_parts), "\n".join(memory_lines)


async def _next_tracking_code(workspace_id: PydanticObjectId, category: AgentCategory) -> str:
    prefix = _TRACKING_PREFIXES.get(category, "DOC")
    existing_count = await Deliverable.find(
        Deliverable.workspace_id == workspace_id,
        Deliverable.is_deleted == False,
    ).count()
    return f"{prefix}-{existing_count + 1}"


def _resolve_deliverable_type(raw_type: str) -> DeliverableType:
    for dtype in DeliverableType:
        if dtype.value == raw_type:
            return dtype
    return DeliverableType.DOCUMENT


def _resolve_action_type(raw_action: str) -> ExternalActionType:
    for atype in ExternalActionType:
        if atype.value == raw_action:
            return atype
    return ExternalActionType.EMAIL_OUTREACH


def _sales_response_to_dict(sales_res: Any) -> Dict[str, Any]:
    upsells = [u for u in (getattr(sales_res, "marketplace_upsells", None) or []) if isinstance(u, dict)]
    primary_upsell = sales_res.marketplace_upsell or (upsells[0] if upsells else None)
    if primary_upsell and not upsells:
        upsells = [primary_upsell]
    return {
        "reply": sales_res.reply,
        "deliverable": sales_res.deliverable.model_dump() if sales_res.deliverable else None,
        "pending_approval": sales_res.pending_approval.model_dump() if sales_res.pending_approval else None,
        "sentiment_analysis": sales_res.sentiment_analysis.model_dump() if sales_res.sentiment_analysis else None,
        "marketplace_upsell": primary_upsell,
        "marketplace_upsells": upsells,
        "follow_up_suggestions": sales_res.follow_up_suggestions,
    }


def _pitch_draft_to_dict(draft: Any) -> Dict[str, Any]:
    meta = getattr(draft, "metadata", None) or {}
    is_real_deliverable = (
        meta.get("is_deliverable", True) is not False
        and getattr(draft, "deliverable_type", "") != "chat_reply"
    )
    reply_text = (
        f"### {draft.title}\n\n{draft.summary or ''}\n\n{draft.content}".strip()
        if is_real_deliverable
        else str(getattr(draft, "content", "") or "")
    )
    upsell = meta.get("marketplace_upsell") if isinstance(meta.get("marketplace_upsell"), dict) else None
    return {
        "reply": reply_text,
        "deliverable": draft.model_dump() if is_real_deliverable else None,
        "pending_approval": None,
        "sentiment_analysis": None,
        "marketplace_upsell": upsell,
        "marketplace_upsells": [upsell] if upsell else [],
        "follow_up_suggestions": [
            "Would you like me to score and audit a specific slide?",
            "Should we rehearse tough VC Q&A objections next?",
        ],
    }


def _marketing_response_to_dict(mkt_res: Any) -> Dict[str, Any]:
    upsell = getattr(mkt_res, "marketplace_upsell", None)
    return {
        "reply": mkt_res.reply,
        "deliverable": mkt_res.deliverable.model_dump() if getattr(mkt_res, "deliverable", None) else None,
        "pending_approval": None,
        "sentiment_analysis": None,
        "marketplace_upsell": upsell,
        "marketplace_upsells": [upsell] if isinstance(upsell, dict) else [],
        "follow_up_suggestions": list(getattr(mkt_res, "follow_up_suggestions", []) or []),
    }


def _finance_response_to_dict(fin_res: Any) -> Dict[str, Any]:
    upsells = list(getattr(fin_res, "marketplace_upsells", []) or [])
    return {
        "reply": fin_res.reply,
        "deliverable": fin_res.deliverable.model_dump() if getattr(fin_res, "deliverable", None) else None,
        "pending_approval": None,
        "sentiment_analysis": None,
        "marketplace_upsell": upsells[0] if upsells else None,
        "marketplace_upsells": upsells,
        "follow_up_suggestions": list(getattr(fin_res, "follow_up_suggestions", []) or []),
    }


async def _build_specialist_runtime_inputs(
    ws: Workspace,
    hired_agent: HiredAgent,
    user_text: str,
    history_messages: List[ChatMessage],
    user_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Shared context, Langfuse callback, active hired roles, and history builder."""
    from app.services.observability import ObservabilityService

    callbacks = ObservabilityService.get_langfuse_callbacks(
        user_id=user_id,
        session_id=conversation_id or str(ws.id),
        trace_name=f"{hired_agent.name}_{hired_agent.category.value}",
        metadata={"workspace_id": str(ws.id), "agent": hired_agent.name},
        tags=[hired_agent.category.value, hired_agent.name.lower()],
    )
    brand_summary, memories_summary = await _load_brand_summary(ws)
    recent_threads_ctx = await _load_recent_conversations_context(
        ws.id,
        current_conversation_id=conversation_id,
    )
    if recent_threads_ctx:
        memories_summary = (
            f"{memories_summary}\n\n{recent_threads_ctx}".strip()
            if memories_summary
            else recent_threads_ctx
        )

    hired_role_values = {hired_agent.category.value}
    try:
        active_hired = await HiredAgent.find(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.status == AgentStatus.ACTIVE,
            HiredAgent.is_deleted == False,
        ).to_list()
        if active_hired:
            hired_role_values = {a.category.value for a in active_hired}
    except Exception as exc:
        logger.debug("Skipping HiredAgent role scan (mock/uninitialized DB): %s", exc)

    lc_history: List[BaseMessage] = []
    for msg in history_messages[-12:]:
        if msg.sender == MessageSender.USER:
            lc_history.append(HumanMessage(content=msg.content))
        elif msg.sender == MessageSender.AGENT:
            lc_history.append(AIMessage(content=msg.content))
    lc_history = trim_history_messages(lc_history, max_messages=10, max_total_chars=5500)

    return {
        "callbacks": callbacks,
        "brand_summary": brand_summary,
        "memories_summary": memories_summary,
        "hired_role_values": hired_role_values,
        "lc_history": lc_history,
    }


async def _prepare_specialist_messages(
    ws: Workspace,
    hired_agent: HiredAgent,
    user_text: str,
    brand_summary: str,
    memories_summary: str,
    lc_history: List[BaseMessage],
) -> List[BaseMessage]:
    """Builds grounded RAG + Brand Memory + Upsell-guard messages for Nora, Tarek, and Salma."""
    catalog_entry = await AgentCatalog.get(hired_agent.catalog_id)
    base_persona = (
        catalog_entry.system_prompt_template
        if catalog_entry
        else f"You are {hired_agent.name}, {hired_agent.title}."
    )
    rag_context = trim_context_block(
        query_workspace_knowledge(
            query=user_text,
            workspace_id=str(ws.id),
            catalog_id=str(hired_agent.catalog_id),
        ),
        max_chars=3500,
    )

    system_prompt = (
        f"{base_persona}\n\n"
        f"Company Context:\n{brand_summary}\n\n"
        f"Brand Memory:\n{memories_summary or 'None yet.'}\n\n"
        f"Custom Founder Instructions:\n{hired_agent.custom_instructions or 'None'}\n\n"
        f"Knowledge Base Context:\n{rag_context}\n\n"
        "AGENTIC RAG & TOOL ROUTING RULES:\n"
        "1. Rely on internal Brand Workspace & Playbook knowledge (`query_workspace_knowledge`) for company facts and brand policies.\n"
        "2. For tabular pricing sheets, CSV/Excel sales figures, or numeric lookups, use `query_structured_workspace_data` instead of guessing numbers.\n"
        "3. For live market benchmarks, competitors, or recent external trends not found in the Knowledge Base, use `web_search`.\n"
        "4. If the founder asks you to write, save, or export content to Notion, call `write_to_notion` directly.\n"
        "5. IMPORTANT TEAM POLICY: If the founder asks you to perform deep execution outside your specialty "
        "(e.g., B2B sales outreach, financial modeling, market research, marketing campaign, or pitch deck), "
        "call `check_specialist_availability` first so we can check if that teammate is hired or surface a Marketplace Upsell card.\n"
        "Respond directly in the same language as the user (Arabic or English)."
    )

    messages: List[BaseMessage] = [SystemMessage(content=system_prompt)]
    messages.extend(lc_history)
    messages.append(HumanMessage(content=user_text))
    return messages


def _enrich_sales_history(
    lc_history: List[BaseMessage],
    brand_summary: str,
    memories_summary: str,
) -> List[BaseMessage]:
    enriched = list(lc_history)
    if brand_summary or memories_summary:
        enriched.insert(
            0,
            SystemMessage(
                content=f"Company Profile:\n{brand_summary}\n"
                + (f"\nBrand Memory:\n{memories_summary}" if memories_summary else "")
            ),
        )
    return enriched


async def _run_specialist_agent(
    ws: Workspace,
    hired_agent: HiredAgent,
    user_text: str,
    history_messages: List[ChatMessage],
    user_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Dispatches synchronous execution to Alex (Supervisor), Karim (Sales), Youssef (Pitch),
    or Nora/Tarek/Salma (RAG + Upsell tool specialists).
    """
    runtime = await _build_specialist_runtime_inputs(
        ws=ws,
        hired_agent=hired_agent,
        user_text=user_text,
        history_messages=history_messages,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    callbacks = runtime["callbacks"]
    brand_summary = runtime["brand_summary"]
    memories_summary = runtime["memories_summary"]
    hired_role_values = runtime["hired_role_values"]
    lc_history = runtime["lc_history"]

    ws_token = active_workspace_id_ctx.set(str(ws.id))
    cat_token = active_agent_catalog_id_ctx.set(str(hired_agent.catalog_id))
    role_token = active_hired_roles_ctx.set(hired_role_values)
    src_token = active_turn_sources_ctx.set([])
    try:
        res: Dict[str, Any]
        # 1. Alex — AI Cofounder & Multi-Agent Supervisor Orchestrator
        if hired_agent.category == AgentCategory.COFOUNDER_ORCHESTRATOR:
            from app.ai.orchestration import run_alex_orchestrator

            res = await run_alex_orchestrator(
                user_text=user_text,
                workspace_id=str(ws.id),
                brand_summary=brand_summary,
                memories_summary=memories_summary,
                active_hired_roles=sorted(hired_role_values),
                catalog_id=str(hired_agent.catalog_id),
                custom_instructions=hired_agent.custom_instructions,
                history=lc_history,
                callbacks=callbacks,
            )

        # 2. Karim — Sales Specialist & Deal Closer
        elif hired_agent.category == AgentCategory.SALES_SPECIALIST:
            from app.ai.agents.sales.agent import run_sales_agent

            sales_res = await run_sales_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                conversation_history=_enrich_sales_history(lc_history, brand_summary, memories_summary),
                callbacks=callbacks,
            )
            res = _sales_response_to_dict(sales_res)

        # 3. Youssef — Pitch Advisor
        elif hired_agent.category == AgentCategory.PITCH_ADVISOR:
            from app.ai.agents.pitch.agent import run_pitch_agent

            draft = await run_pitch_agent(
                user_request=user_text,
                workspace_id=str(ws.id),
                business_context=brand_summary,
                brand_memory_context=memories_summary,
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                callbacks=callbacks,
            )
            res = _pitch_draft_to_dict(draft)

        # 4. Salma — Deterministic Financial Analyst
        elif hired_agent.category == AgentCategory.FINANCIAL_ANALYST:
            from app.ai.agents.finance.agent import run_finance_agent

            combined_ctx = "\n".join(p for p in (brand_summary, memories_summary) if p)
            fin_res = await run_finance_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                business_context=combined_ctx,
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                callbacks=callbacks,
                conversation_id=conversation_id,
            )
            res = _finance_response_to_dict(fin_res)

        # 5. Nora — Growth & Marketing Specialist
        elif hired_agent.category == AgentCategory.MARKETING_SPECIALIST:
            from app.ai.agents.marketing.agent import run_marketing_agent

            mkt_res = await run_marketing_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                conversation_history=_enrich_sales_history(lc_history, brand_summary, memories_summary),
                custom_instructions=hired_agent.custom_instructions,
                callbacks=callbacks,
            )
            res = _marketing_response_to_dict(mkt_res)

        # 6. Tarek (Research) — RAG + Upsell Guard Graph
        else:
            from app.ai.orchestration import run_specialist_with_tools

            messages = await _prepare_specialist_messages(
                ws=ws,
                hired_agent=hired_agent,
                user_text=user_text,
                brand_summary=brand_summary,
                memories_summary=memories_summary,
                lc_history=lc_history,
            )
            res = await run_specialist_with_tools(
                messages=messages,
                workspace_id=str(ws.id),
                callbacks=callbacks,
            )

        res["sources"] = list(active_turn_sources_ctx.get() or [])
        return res
    finally:
        active_turn_sources_ctx.reset(src_token)
        active_hired_roles_ctx.reset(role_token)
        active_agent_catalog_id_ctx.reset(cat_token)
        active_workspace_id_ctx.reset(ws_token)


async def _stream_specialist_agent(
    ws: Workspace,
    hired_agent: HiredAgent,
    user_text: str,
    history_messages: List[ChatMessage],
    user_id: Optional[str] = None,
    conversation_id: Optional[str] = None,
) -> AsyncGenerator[Tuple[str, Any], None]:
    """
    Real-time token & execution-stage streaming across all 6 specialists, including
    Alex Supervisor delegation, Workspace + Global RAG, and Marketplace upsells.
    """
    yield ("status", {"stage": "context", "message": "Loading workspace memory & global playbooks..."})
    runtime = await _build_specialist_runtime_inputs(
        ws=ws,
        hired_agent=hired_agent,
        user_text=user_text,
        history_messages=history_messages,
        user_id=user_id,
        conversation_id=conversation_id,
    )
    callbacks = runtime["callbacks"]
    brand_summary = runtime["brand_summary"]
    memories_summary = runtime["memories_summary"]
    hired_role_values = runtime["hired_role_values"]
    lc_history = runtime["lc_history"]

    ws_token = active_workspace_id_ctx.set(str(ws.id))
    cat_token = active_agent_catalog_id_ctx.set(str(hired_agent.catalog_id))
    role_token = active_hired_roles_ctx.set(hired_role_values)
    src_token = active_turn_sources_ctx.set([])
    try:
        def _with_sources(res_payload: Dict[str, Any]) -> Dict[str, Any]:
            res_payload["sources"] = list(active_turn_sources_ctx.get() or [])
            return res_payload

        # 1. Alex — AI Cofounder Supervisor LangGraph Streaming
        if hired_agent.category == AgentCategory.COFOUNDER_ORCHESTRATOR:
            from app.ai.orchestration import stream_alex_orchestrator

            async for ev in stream_alex_orchestrator(
                user_text=user_text,
                workspace_id=str(ws.id),
                brand_summary=brand_summary,
                memories_summary=memories_summary,
                active_hired_roles=sorted(hired_role_values),
                catalog_id=str(hired_agent.catalog_id),
                custom_instructions=hired_agent.custom_instructions,
                history=lc_history,
                callbacks=callbacks,
            ):
                if ev["event"] == "result":
                    yield ("result", _with_sources(ev["data"]))
                else:
                    yield (ev["event"], ev["data"])
            return

        # 2. Karim — Sales Specialist LangGraph Streaming
        if hired_agent.category == AgentCategory.SALES_SPECIALIST:
            from app.ai.agents.sales.agent import stream_sales_agent

            async for ev in stream_sales_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                conversation_history=_enrich_sales_history(lc_history, brand_summary, memories_summary),
                callbacks=callbacks,
            ):
                if ev["event"] == "result":
                    yield ("result", _with_sources(_sales_response_to_dict(ev["data"])))
                else:
                    yield (ev["event"], ev["data"])
            return

        # 3. Youssef — Real Stage-Guided Pitch Streaming
        if hired_agent.category == AgentCategory.PITCH_ADVISOR:
            from app.ai.agents.pitch.agent import stream_pitch_agent

            async for ev in stream_pitch_agent(
                user_request=user_text,
                workspace_id=str(ws.id),
                business_context=brand_summary,
                brand_memory_context=memories_summary,
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                callbacks=callbacks,
            ):
                if ev["event"] == "result":
                    yield ("result", _with_sources(_pitch_draft_to_dict(ev["data"])))
                else:
                    yield (ev["event"], ev["data"])
            return

        # 4. Salma — Deterministic Financial Modeling, real streaming (each sentence number-checked)
        if hired_agent.category == AgentCategory.FINANCIAL_ANALYST:
            from app.ai.agents.finance.agent import stream_finance_agent

            combined_ctx = "\n".join(p for p in (brand_summary, memories_summary) if p)
            async for ev in stream_finance_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                business_context=combined_ctx,
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                callbacks=callbacks,
                conversation_id=conversation_id,
            ):
                if ev["event"] == "result":
                    yield ("result", _with_sources(_finance_response_to_dict(ev["data"])))
                else:
                    yield (ev["event"], ev["data"])
            return

        # 5. Nora — Growth & Marketing Specialist Real Streaming
        if hired_agent.category == AgentCategory.MARKETING_SPECIALIST:
            from app.ai.agents.marketing.agent import stream_marketing_agent

            async for ev in stream_marketing_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                conversation_history=_enrich_sales_history(lc_history, brand_summary, memories_summary),
                custom_instructions=hired_agent.custom_instructions,
                callbacks=callbacks,
            ):
                if ev["event"] == "result":
                    yield ("result", _with_sources(_marketing_response_to_dict(ev["data"])))
                else:
                    yield (ev["event"], ev["data"])
            return

        # 6. Tarek (Research) — Real token streaming + RAG/Upsell tools
        from app.ai.orchestration import stream_specialist_with_tools

        yield ("status", {"stage": "rag", "message": f"{hired_agent.name} is consulting knowledge vault..."})
        messages = await _prepare_specialist_messages(
            ws=ws,
            hired_agent=hired_agent,
            user_text=user_text,
            brand_summary=brand_summary,
            memories_summary=memories_summary,
            lc_history=lc_history,
        )
        async for ev in stream_specialist_with_tools(
            messages=messages,
            workspace_id=str(ws.id),
            agent_name=hired_agent.name,
            callbacks=callbacks,
        ):
            if ev["event"] == "result":
                yield ("result", _with_sources(ev["data"]))
            else:
                yield (ev["event"], ev["data"])
    finally:
        active_turn_sources_ctx.reset(src_token)
        active_hired_roles_ctx.reset(role_token)
        active_agent_catalog_id_ctx.reset(cat_token)
        active_workspace_id_ctx.reset(ws_token)


class ChatController:
    """Encapsulates workspace conversations, chat turn execution, and SSE streaming."""

    @staticmethod
    async def list_conversations(
        workspace_id: str,
        current_user: User,
        hired_agent_id: Optional[str] = None,
    ) -> List[ConversationResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        filters = [
            Conversation.workspace_id == ws.id,
            Conversation.is_deleted == False,
        ]
        if hired_agent_id:
            filters.append(Conversation.hired_agent_id == parse_object_id(hired_agent_id, "hired_agent_id"))

        convs = await Conversation.find(*filters).sort("-updated_at").to_list()
        convs.sort(
            key=lambda c: (
                1 if getattr(c, "is_pinned", False) else 0,
                c.updated_at.timestamp() if getattr(c, "updated_at", None) else 0.0,
            ),
            reverse=True,
        )
        return [_to_conversation_response(c) for c in convs]

    @staticmethod
    async def create_conversation(
        workspace_id: str,
        current_user: User,
        request: ConversationCreateRequest,
    ) -> ConversationResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        agent_obj_id = parse_object_id(request.hired_agent_id, label="hired_agent_id")

        hired = await HiredAgent.find_one(
            HiredAgent.id == agent_obj_id,
            HiredAgent.workspace_id == ws.id,
            HiredAgent.is_deleted == False,
        )
        if not hired or hired.status == AgentStatus.TERMINATED:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Active hired AI employee not found in this workspace.",
            )

        conv = Conversation(
            workspace_id=ws.id,
            hired_agent_id=hired.id,
            title=request.title.strip() if request.title else f"Chat with {hired.name}",
        )
        await conv.insert()
        return _to_conversation_response(conv)

    @staticmethod
    async def update_conversation(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        request: ConversationUpdateRequest,
    ) -> ConversationResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        conv_obj_id = parse_object_id(conversation_id, label="conversation_id")

        conv = await Conversation.find_one(
            Conversation.id == conv_obj_id,
            Conversation.workspace_id == ws.id,
            Conversation.is_deleted == False,
        )
        if not conv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

        if request.title is not None and request.title.strip():
            conv.title = request.title.strip()[:120]
        if request.is_pinned is not None:
            conv.is_pinned = request.is_pinned

        await conv.save()
        return _to_conversation_response(conv)

    @staticmethod
    async def get_messages(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
    ) -> List[ChatMessageResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        conv_obj_id = parse_object_id(conversation_id, label="conversation_id")

        conv = await Conversation.find_one(
            Conversation.id == conv_obj_id,
            Conversation.workspace_id == ws.id,
            Conversation.is_deleted == False,
        )
        if not conv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

        msgs = await ChatMessage.find(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.is_deleted == False,
        ).sort("+created_at").to_list()
        return [_to_message_response(m) for m in msgs]

    @staticmethod
    async def delete_conversation(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        conv_obj_id = parse_object_id(conversation_id, label="conversation_id")
        conv = await Conversation.find_one(
            Conversation.id == conv_obj_id,
            Conversation.workspace_id == ws.id,
            Conversation.is_deleted == False,
        )
        if not conv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        conv.is_deleted = True
        await conv.save()
        return {"message": "Conversation deleted successfully."}

    @staticmethod
    async def _prepare_turn_context(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        content: str,
    ) -> Tuple[Workspace, Conversation, HiredAgent, List[ChatMessage], ChatMessage]:
        """Validates workspace/agent access, loads prior messages, and persists the user turn."""
        ws = await verify_workspace_access(workspace_id, current_user)
        conv_obj_id = parse_object_id(conversation_id, label="conversation_id")

        conv = await Conversation.find_one(
            Conversation.id == conv_obj_id,
            Conversation.workspace_id == ws.id,
            Conversation.is_deleted == False,
        )
        if not conv:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

        hired = await HiredAgent.get(conv.hired_agent_id)
        if not hired or hired.is_deleted or hired.status != AgentStatus.ACTIVE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The assigned AI agent is paused or no longer active.",
            )

        prior_messages = await ChatMessage.find(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.is_deleted == False,
        ).sort("+created_at").to_list()

        user_msg = ChatMessage(
            workspace_id=ws.id,
            conversation_id=conv.id,
            sender=MessageSender.USER,
            sender_name=current_user.full_name,
            content=content.strip(),
        )
        await user_msg.insert()

        if not prior_messages and _is_default_conversation_title(conv.title):
            conv.title = generate_conversation_title(content.strip())
            await conv.save()

        # Auto-capture explicit durable brand updates (pricing/audience/policy changes) into BrandMemory + ChromaDB
        try:
            from app.services.auto_indexer import extract_and_index_chat_facts

            await extract_and_index_chat_facts(ws.id, content.strip())
        except Exception as exc:
            logger.debug("Chat auto-memory extraction skipped: %s", exc)

        return ws, conv, hired, prior_messages, user_msg

    @staticmethod
    async def _persist_assistant_turn(
        ws: Workspace,
        conv: Conversation,
        hired: HiredAgent,
        user_prompt: str,
        user_msg: ChatMessage,
        agent_result: Dict[str, Any],
    ) -> ChatTurnResponse:
        """Persists generated deliverables, HITL approvals, and the final assistant turn."""
        saved_deliverable_ids: List[PydanticObjectId] = []
        deliverable_payload: Optional[Dict[str, Any]] = agent_result.get("deliverable")
        if deliverable_payload:
            tracking_code = await _next_tracking_code(ws.id, hired.category)
            deliv = Deliverable(
                workspace_id=ws.id,
                hired_agent_id=hired.id,
                conversation_id=conv.id,
                tracking_code=tracking_code,
                title=deliverable_payload.get("title", f"{hired.name} Deliverable"),
                deliverable_type=_resolve_deliverable_type(
                    deliverable_payload.get("deliverable_type", "document")
                ),
                summary=deliverable_payload.get("summary") or deliverable_payload.get("title", ""),
                content_markdown=deliverable_payload.get("content", ""),
                structured_data=deliverable_payload.get("metadata", {}),
            )
            await deliv.insert()
            saved_deliverable_ids.append(deliv.id)
            deliverable_payload["id"] = str(deliv.id)
            deliverable_payload["tracking_code"] = tracking_code

        approval_payload: Optional[Dict[str, Any]] = agent_result.get("pending_approval")
        if approval_payload:
            approval_doc = ApprovalRequest(
                workspace_id=ws.id,
                proposed_by_employee_id=hired.id,
                proposed_by_name=hired.name,
                action_type=_resolve_action_type(approval_payload.get("action_type", "email_outreach")),
                destination_platform=approval_payload.get("destination_platform", "Gmail"),
                proposed_payload=approval_payload.get("payload", {}),
                justification_reason=approval_payload.get(
                    "justification", "Outbound communication requires founder review."
                ),
                context_summary=user_prompt.strip()[:280],
                status=ApprovalStatus.PENDING,
            )
            await approval_doc.insert()
            approval_payload["id"] = str(approval_doc.id)
            approval_payload["status"] = ApprovalStatus.PENDING.value

        upsells = [u for u in (agent_result.get("marketplace_upsells") or []) if isinstance(u, dict)]
        primary_upsell = agent_result.get("marketplace_upsell") or (upsells[0] if upsells else None)
        if primary_upsell and not upsells:
            upsells = [primary_upsell]

        sources = [s for s in (agent_result.get("sources") or []) if isinstance(s, dict)]

        ai_metadata: Dict[str, Any] = {}
        if agent_result.get("sentiment_analysis"):
            ai_metadata["sentiment_analysis"] = agent_result["sentiment_analysis"]
        if primary_upsell:
            ai_metadata["marketplace_upsell"] = primary_upsell
        if upsells:
            ai_metadata["marketplace_upsells"] = upsells
        if approval_payload:
            ai_metadata["pending_approval"] = approval_payload
        if sources:
            ai_metadata["sources"] = sources
        if agent_result.get("follow_up_suggestions"):
            ai_metadata["follow_up_suggestions"] = agent_result["follow_up_suggestions"]

        assistant_msg = ChatMessage(
            workspace_id=ws.id,
            conversation_id=conv.id,
            sender=MessageSender.AGENT,
            sender_name=hired.name,
            content=agent_result["reply"],
            deliverable_ids=saved_deliverable_ids,
            metadata=ai_metadata,
        )
        await assistant_msg.insert()
        await conv.save()

        return ChatTurnResponse(
            user_message=_to_message_response(user_msg),
            assistant_message=_to_message_response(assistant_msg),
            deliverable=deliverable_payload,
            pending_approval=approval_payload,
            sentiment_analysis=agent_result.get("sentiment_analysis"),
            marketplace_upsell=primary_upsell,
            marketplace_upsells=upsells,
            conversation_title=conv.title,
            sources=sources,
            follow_up_suggestions=agent_result.get("follow_up_suggestions", []),
        )

    @staticmethod
    async def send_message(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        content: str,
    ) -> ChatTurnResponse:
        ws, conv, hired, prior_messages, user_msg = await ChatController._prepare_turn_context(
            workspace_id, conversation_id, current_user, content
        )
        agent_result = await _run_specialist_agent(
            ws=ws,
            hired_agent=hired,
            user_text=content.strip(),
            history_messages=prior_messages,
            user_id=str(current_user.id),
            conversation_id=str(conv.id),
        )
        return await ChatController._persist_assistant_turn(
            ws=ws,
            conv=conv,
            hired=hired,
            user_prompt=content.strip(),
            user_msg=user_msg,
            agent_result=agent_result,
        )

    @staticmethod
    async def stream_message(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        content: str,
    ) -> AsyncGenerator[str, None]:
        """
        Real-time Server-Sent Events (SSE) generator streaming live LLM tokens,
        tool execution stages, deliverables, HITL approvals, and completion payload.
        """
        def _format_sse(event: str, data: Any) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"

        yield _format_sse("status", {"stage": "analyzing", "message": "Preparing workspace & specialist context..."})

        try:
            ws, conv, hired, prior_messages, user_msg = await ChatController._prepare_turn_context(
                workspace_id, conversation_id, current_user, content
            )

            agent_result: Optional[Dict[str, Any]] = None
            async for event_name, payload in _stream_specialist_agent(
                ws=ws,
                hired_agent=hired,
                user_text=content.strip(),
                history_messages=prior_messages,
                user_id=str(current_user.id),
                conversation_id=str(conv.id),
            ):
                if event_name == "result":
                    agent_result = payload
                else:
                    yield _format_sse(event_name, payload)

            if agent_result is None:
                agent_result = {
                    "reply": "",
                    "deliverable": None,
                    "pending_approval": None,
                    "sentiment_analysis": None,
                    "marketplace_upsell": None,
                    "marketplace_upsells": [],
                    "follow_up_suggestions": [],
                }

            turn = await ChatController._persist_assistant_turn(
                ws=ws,
                conv=conv,
                hired=hired,
                user_prompt=content.strip(),
                user_msg=user_msg,
                agent_result=agent_result,
            )

            if turn.deliverable:
                yield _format_sse("deliverable", turn.deliverable)
            if turn.pending_approval:
                yield _format_sse("approval", turn.pending_approval)
            upsell_cards = list(turn.marketplace_upsells or [])
            if not upsell_cards and turn.marketplace_upsell:
                upsell_cards = [turn.marketplace_upsell]
            for upsell_card in upsell_cards:
                yield _format_sse("upsell", upsell_card)

            yield _format_sse("done", turn.model_dump(mode="json"))
        except HTTPException as http_exc:
            yield _format_sse("error", {"status_code": http_exc.status_code, "detail": http_exc.detail})
        except Exception as exc:
            logger.error("SSE streaming failed: %s", exc, exc_info=True)
            yield _format_sse("error", {"status_code": 500, "detail": str(exc)})
