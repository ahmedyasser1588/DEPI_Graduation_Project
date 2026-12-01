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
from typing import AsyncGenerator, Dict, Any, List, Optional

from beanie import PydanticObjectId
from fastapi import HTTPException, status
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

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


async def _run_specialist_agent(
    ws: Workspace,
    hired_agent: HiredAgent,
    user_text: str,
    history_messages: List[ChatMessage],
) -> Dict[str, Any]:
    """
    Dispatches execution to the appropriate specialized AI agent engine
    based on `hired_agent.category`, returning a unified response dict.
    """
    brand_summary, memories_summary = await _load_brand_summary(ws)

    # Convert DB chat history into LangChain messages (keep last 12 turns for context efficiency)
    lc_history: List[BaseMessage] = []
    for msg in history_messages[-12:]:
        if msg.sender == MessageSender.USER:
            lc_history.append(HumanMessage(content=msg.content))
        elif msg.sender == MessageSender.AGENT:
            lc_history.append(AIMessage(content=msg.content))

    # 1. Karim — Sales Specialist & Deal Closer
    if hired_agent.category == AgentCategory.SALES_SPECIALIST:
        from app.ai.agents.sales.agent import run_sales_agent
        from app.ai.agents.sales.tools import active_hired_roles_ctx

        # Populate live active hired roles for Marketplace upsell vs handoff guard
        active_hired = await HiredAgent.find(
            HiredAgent.workspace_id == ws.id,
            HiredAgent.status == AgentStatus.ACTIVE,
            HiredAgent.is_deleted == False,
        ).to_list()
        hired_role_values = {a.category.value for a in active_hired}

        context_prefix = ""
        if brand_summary or memories_summary:
            context_prefix = (
                f"Company Profile:\n{brand_summary}\n"
                + (f"\nBrand Memory:\n{memories_summary}" if memories_summary else "")
            )
        enriched_history = list(lc_history)
        if context_prefix:
            enriched_history.insert(0, SystemMessage(content=context_prefix))

        token = active_hired_roles_ctx.set(hired_role_values)
        try:
            sales_res = await run_sales_agent(
                user_message=user_text,
                workspace_id=str(ws.id),
                conversation_history=enriched_history,
            )
        finally:
            active_hired_roles_ctx.reset(token)
        return {
            "reply": sales_res.reply,
            "deliverable": sales_res.deliverable.model_dump() if sales_res.deliverable else None,
            "pending_approval": sales_res.pending_approval.model_dump() if sales_res.pending_approval else None,
            "sentiment_analysis": sales_res.sentiment_analysis.model_dump() if sales_res.sentiment_analysis else None,
            "marketplace_upsell": sales_res.marketplace_upsell,
            "follow_up_suggestions": sales_res.follow_up_suggestions,
        }

    # 2. Youssef — Pitch Advisor
    if hired_agent.category == AgentCategory.PITCH_ADVISOR:
        from app.ai.agents.pitch.agent import run_pitch_agent

        draft = await run_pitch_agent(
            user_request=user_text,
            workspace_id=str(ws.id),
            business_context=brand_summary,
            brand_memory_context=memories_summary,
            custom_instructions=hired_agent.custom_instructions,
        )
        reply_text = f"### {draft.title}\n\n{draft.summary or ''}\n\n{draft.content}".strip()
        return {
            "reply": reply_text,
            "deliverable": draft.model_dump(),
            "pending_approval": None,
            "sentiment_analysis": None,
            "marketplace_upsell": None,
            "follow_up_suggestions": [
                "Would you like me to score and audit a specific slide?",
                "Should we rehearse tough VC Q&A objections next?",
            ],
        }

    # 3. Alex (Cofounder) & Other Specialists (Nora, Tarek, Salma) — RAG-grounded LLM execution
    from app.ai.llm_factory import get_llm
    from app.ai.tools.rag_tool import query_workspace_knowledge

    catalog_entry = await AgentCatalog.get(hired_agent.catalog_id)
    base_persona = (
        catalog_entry.system_prompt_template
        if catalog_entry
        else f"You are {hired_agent.name}, {hired_agent.title}."
    )
    rag_context = query_workspace_knowledge(query=user_text, workspace_id=str(ws.id), limit=4)

    system_prompt = (
        f"{base_persona}\n\n"
        f"Company Context:\n{brand_summary}\n\n"
        f"Brand Memory:\n{memories_summary or 'None yet.'}\n\n"
        f"Custom Founder Instructions:\n{hired_agent.custom_instructions or 'None'}\n\n"
        f"Knowledge Base Context:\n{rag_context}\n\n"
        "Respond directly in the same language as the user (Arabic or English), "
        "be structured, practical, and grounded in the company context."
    )

    llm = get_llm(temperature=ws.settings.temperature if ws.settings else 0.5, with_fallback=True)
    messages: List[BaseMessage] = [SystemMessage(content=system_prompt)]
    messages.extend(lc_history)
    messages.append(HumanMessage(content=user_text))

    response = await llm.ainvoke(messages)
    reply_text = str(response.content) if hasattr(response, "content") else str(response)
    return {
        "reply": reply_text,
        "deliverable": None,
        "pending_approval": None,
        "sentiment_analysis": None,
        "marketplace_upsell": None,
        "follow_up_suggestions": [],
    }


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
            title=(request.title or f"Chat with {hired.name}").strip(),
        )
        await conv.insert()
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
    async def send_message(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        content: str,
    ) -> ChatTurnResponse:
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

        # Fetch existing messages before inserting the current turn
        prior_messages = await ChatMessage.find(
            ChatMessage.conversation_id == conv.id,
            ChatMessage.is_deleted == False,
        ).sort("+created_at").to_list()

        # Persist User Message
        user_msg = ChatMessage(
            workspace_id=ws.id,
            conversation_id=conv.id,
            sender=MessageSender.USER,
            sender_name=current_user.full_name,
            content=content.strip(),
        )
        await user_msg.insert()

        # Run Agent Brain
        agent_result = await _run_specialist_agent(
            ws=ws,
            hired_agent=hired,
            user_text=content.strip(),
            history_messages=prior_messages,
        )

        # Persist Deliverable if generated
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

        # Persist HITL ApprovalRequest if triggered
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
                context_summary=content.strip()[:280],
                status=ApprovalStatus.PENDING,
            )
            await approval_doc.insert()
            approval_payload["id"] = str(approval_doc.id)
            approval_payload["status"] = ApprovalStatus.PENDING.value

        # Persist Assistant Message
        ai_metadata: Dict[str, Any] = {}
        if agent_result.get("sentiment_analysis"):
            ai_metadata["sentiment_analysis"] = agent_result["sentiment_analysis"]
        if agent_result.get("marketplace_upsell"):
            ai_metadata["marketplace_upsell"] = agent_result["marketplace_upsell"]
        if approval_payload:
            ai_metadata["pending_approval"] = approval_payload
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

        # Touch conversation timestamp
        await conv.save()

        return ChatTurnResponse(
            user_message=_to_message_response(user_msg),
            assistant_message=_to_message_response(assistant_msg),
            deliverable=deliverable_payload,
            pending_approval=approval_payload,
            sentiment_analysis=agent_result.get("sentiment_analysis"),
            marketplace_upsell=agent_result.get("marketplace_upsell"),
            follow_up_suggestions=agent_result.get("follow_up_suggestions", []),
        )

    @staticmethod
    async def stream_message(
        workspace_id: str,
        conversation_id: str,
        current_user: User,
        content: str,
    ) -> AsyncGenerator[str, None]:
        """
        Server-Sent Events (SSE) generator streaming agent status, incremental text chunks,
        deliverables, HITL approvals, and completion payload to the frontend.
        """
        def _format_sse(event: str, data: Any) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"

        yield _format_sse("status", {"stage": "analyzing", "message": "Analyzing workspace context & RAG..."})

        turn = await ChatController.send_message(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            current_user=current_user,
            content=content,
        )

        # Stream the assistant text in clean token chunks for smooth UI rendering
        reply_text = turn.assistant_message.content
        words = reply_text.split(" ")
        chunk_size = 6
        for idx in range(0, len(words), chunk_size):
            piece = " ".join(words[idx : idx + chunk_size])
            if idx + chunk_size < len(words):
                piece += " "
            yield _format_sse("token", {"text": piece})
            await asyncio.sleep(0.015)

        if turn.deliverable:
            yield _format_sse("deliverable", turn.deliverable)
        if turn.pending_approval:
            yield _format_sse("approval", turn.pending_approval)
        if turn.marketplace_upsell:
            yield _format_sse("upsell", turn.marketplace_upsell)

        yield _format_sse("done", turn.model_dump(mode="json"))
