"""
Marketing Agent Node (Nora - Growth Marketing Specialist)
---------------------------------------------------------
Implements Nora's LangGraph StateGraph execution logic:
- Uses `marketing_config` from Config/config.py
- Uses `get_marketing_prompt()` from prompts.py
- Binds `marketing_tools` + `create_marketing_tools(llm, scoped_rag)` from tools.py
- Exposes `run_marketing_agent()` and `marketing_node()` for orchestration
"""

import json
import logging
import os
from pathlib import Path
from typing import Annotated, Any, Callable, Dict, List, Literal, Optional, Sequence, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, Field

from app.ai.agents.marketing.Config.config import MarketingAgentConfig, marketing_config
from app.ai.agents.marketing.prompts import get_marketing_prompt
from app.ai.agents.marketing.tools import create_marketing_tools, marketing_tools
from app.ai.llm_factory import get_llm
from app.ai.schemas.common import DeliverableDraft
from app.core.config import settings
from app.enums.deliverable_type import DeliverableType

logger = logging.getLogger(__name__)

try:
    from app.ai.tools import ALL_SHARED_TOOLS, query_workspace_knowledge, rag_tool, web_search_tool
except ImportError as exc:
    logger.warning("Shared platform tools unavailable in this environment (%s); running with marketing tools only.", exc)
    ALL_SHARED_TOOLS = []
    rag_tool = None
    web_search_tool = None

    def query_workspace_knowledge(*args: Any, **kwargs: Any) -> str:
        return "No documents have been uploaded for this brand workspace yet."


# ==============================================================================
# 1. Agent Response & LangGraph State
# ==============================================================================

class MarketingAgentResponse(BaseModel):
    """Standard response returned by Nora's execution pipeline."""
    reply: str = Field(..., description="Nora's final response for the founder")
    agent_name: str = Field(default="Nora", description="Executing AI agent name")
    role: str = Field(default="Growth Marketing Specialist", description="Professional title")
    deliverable: Optional[DeliverableDraft] = Field(
        default=None,
        description="Packaged deliverable when a plan, strategy, or calendar is requested",
    )
    follow_up_suggestions: List[str] = Field(
        default_factory=list,
        description="Suggested next actions for the founder",
    )


class MarketingAgentState(TypedDict):
    """Internal LangGraph StateGraph schema for Nora."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    workspace_id: Optional[str]
    deliverable: Optional[DeliverableDraft]


# ==============================================================================
# 2. LLM Resolver (Uses marketing_config.llm + Config/.env fallback)
# ==============================================================================

def _sync_local_env_fallback() -> None:
    """Loads marketing/Config/.env if global backend settings have empty LLM keys."""
    local_env = Path(__file__).resolve().parent / "Config" / ".env"
    if local_env.exists():
        try:
            from dotenv import load_dotenv
            load_dotenv(local_env, override=False)
        except Exception:
            pass

    if not settings.GROQ_API_KEY and os.getenv("GROQ_API_KEY"):
        settings.GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    if not settings.GOOGLE_API_KEY:
        google_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
        if google_key:
            settings.GOOGLE_API_KEY = google_key
    if not settings.OPENAI_API_KEY and os.getenv("OPENAI_API_KEY"):
        settings.OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")


def _provider_has_credentials(provider: str) -> bool:
    p = provider.strip().lower()
    if p == "google":
        has_key = bool(
            (settings.GOOGLE_API_KEY or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
        )
        if not has_key:
            return False
        # llm_factory supports Google Gemini via either langchain_google_genai or openai-compatible adapter
        for mod_name in ("langchain_google_genai", "openai"):
            try:
                __import__(mod_name)
                return True
            except ImportError:
                continue
        return False
    if p == "groq":
        return bool((settings.GROQ_API_KEY or os.getenv("GROQ_API_KEY") or "").strip())
    if p == "openai":
        return bool((settings.OPENAI_API_KEY or os.getenv("OPENAI_API_KEY") or "").strip())
    return False


def get_marketing_llm(config: Optional[MarketingAgentConfig] = None) -> BaseChatModel:
    """
    Retrieves Nora's resilient LLM using marketing_config.llm.
    Uses primary_provider/primary_model if available; otherwise falls back to
    feedback_provider/feedback_model (e.g., Groq) or auto-detection.
    """
    _sync_local_env_fallback()
    cfg = config or marketing_config
    llm_cfg = cfg.llm

    if _provider_has_credentials(llm_cfg.primary_provider):
        provider = llm_cfg.primary_provider
        model_name = llm_cfg.primary_model
    elif _provider_has_credentials(llm_cfg.feedback_provider):
        provider = llm_cfg.feedback_provider
        model_name = llm_cfg.feedback_model
    else:
        provider = "auto"
        model_name = None

    return get_llm(
        provider=provider,
        model_name=model_name,
        temperature=llm_cfg.temperature,
        max_tokens=llm_cfg.max_tokens,
        with_fallback=True,
    )


# ==============================================================================
# 3. Scoped RAG Retriever & Active Tools Assembly
# ==============================================================================

def _build_scoped_brand_retriever(
    workspace_id: Optional[str],
    cfg: MarketingAgentConfig,
) -> Callable[[str], Dict[str, Any]]:
    """
    Creates a workspace-scoped retriever callable for `brand_intelligence_tool`
    so the LLM never chooses or overrides workspace IDs.
    """
    def _retrieve(query: str) -> Dict[str, Any]:
        if not workspace_id:
            return {"context": "", "sources": []}
        try:
            text = query_workspace_knowledge(
                query=query,
                workspace_id=workspace_id,
                limit=cfg.rag.top_k,
                strategy=cfg.rag.search_strategy,
            )
            if (
                not text
                or text.startswith("No documents have been uploaded")
                or text.startswith("Error retrieving")
            ):
                return {"context": "", "sources": []}
            return {"context": text, "sources": [f"workspace:{workspace_id}"]}
        except Exception as e:
            logger.warning(f"Brand RAG retrieval failed for workspace {workspace_id}: {e}")
            return {"context": "", "sources": []}

    return _retrieve


def get_active_marketing_tools(
    llm: Optional[BaseChatModel] = None,
    workspace_id: Optional[str] = None,
    config: Optional[MarketingAgentConfig] = None,
) -> List[Any]:
    """
    Combines:
    1) Static formatting/validation tools (`marketing_tools`)
    2) Hybrid LLM + workspace-scoped RAG tools (`create_marketing_tools`)
    3) Shared platform tools (excluding raw `rag_tool` in favor of scoped `brand_intelligence_tool`,
       and excluding `web_search_tool` if disabled in config)
    """
    cfg = config or marketing_config
    active_llm = llm or get_marketing_llm(cfg)
    scoped_retriever = _build_scoped_brand_retriever(workspace_id, cfg)

    hybrid_tools = create_marketing_tools(
        llm=active_llm,
        brand_context_retriever=scoped_retriever,
    )

    shared_tools = [t for t in ALL_SHARED_TOOLS if t is not rag_tool]
    if not cfg.enable_web_search and web_search_tool is not None:
        shared_tools = [t for t in shared_tools if t is not web_search_tool]

    return list(marketing_tools) + hybrid_tools + shared_tools


# ==============================================================================
# 4. Deliverable Detection & Packaging Helpers
# ==============================================================================

_CONTENT_CALENDAR_HINTS = [
    "جدول محتوى",
    "تقويم محتوى",
    "خطة محتوى",
    "content calendar",
    "content plan",
    "اكتب بوست",
    "social media post",
]


def _is_deliverable_requested(
    message: str,
    config: Optional[MarketingAgentConfig] = None,
) -> bool:
    cfg = config or marketing_config
    if not cfg.deliverables.auto_detect_deliverables:
        return False
    msg_lower = message.lower()
    return any(kw.lower() in msg_lower for kw in cfg.deliverables.trigger_keywords)


def _infer_deliverable_type_and_title(message: str) -> tuple[str, str]:
    msg_lower = message.lower()
    if any(hint in msg_lower for hint in _CONTENT_CALENDAR_HINTS):
        return DeliverableType.SOCIAL_POSTS.value, "Marketing Content Calendar & Social Copy"
    if "gtm" in msg_lower or "go-to-market" in msg_lower:
        return DeliverableType.MARKETING_PLAN.value, "Go-To-Market (GTM) Strategy"
    if "campaign" in msg_lower or "حملة" in msg_lower:
        return DeliverableType.MARKETING_PLAN.value, "Marketing Campaign Plan"
    return DeliverableType.MARKETING_PLAN.value, "Marketing Strategy & Action Plan"


def _extract_structured_tool_outputs(messages: Sequence[BaseMessage]) -> List[Dict[str, Any]]:
    """Collects validated JSON payloads produced by marketing tools during the run."""
    outputs: List[Dict[str, Any]] = []
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.content:
            try:
                parsed = json.loads(str(msg.content))
                if isinstance(parsed, dict) and parsed.get("success") is True:
                    outputs.append(parsed)
            except Exception:
                continue
    return outputs


# ==============================================================================
# 5. StateGraph Builder
# ==============================================================================

def create_marketing_graph(
    llm: Optional[BaseChatModel] = None,
    tools: Optional[List[Any]] = None,
    config: Optional[MarketingAgentConfig] = None,
) -> Any:
    """
    Constructs and compiles Nora's LangGraph StateGraph:
    START -> agent -> (tools <-> agent) -> deliverable_evaluator -> END
    """
    cfg = config or marketing_config
    resolved_llm = llm or get_marketing_llm(cfg)
    resolved_tools = tools if tools is not None else get_active_marketing_tools(
        llm=resolved_llm,
        workspace_id=None,
        config=cfg,
    )
    llm_with_tools = resolved_llm.bind_tools(resolved_tools)

    async def call_marketing_model(state: MarketingAgentState) -> Dict[str, Any]:
        response = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [response]}

    def should_continue(state: MarketingAgentState) -> Literal["tools", "deliverable_evaluator"]:
        last_message = state["messages"][-1]
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return "tools"
        return "deliverable_evaluator"

    async def evaluate_deliverable(state: MarketingAgentState) -> Dict[str, Any]:
        messages = state["messages"]
        last_message = messages[-1]
        final_text = last_message.content if hasattr(last_message, "content") else str(last_message)

        current_user_prompt = ""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                current_user_prompt = str(msg.content)
                break

        deliverable_draft: Optional[DeliverableDraft] = None
        if _is_deliverable_requested(current_user_prompt, cfg):
            deliverable_type, title = _infer_deliverable_type_and_title(current_user_prompt)
            tool_outputs = _extract_structured_tool_outputs(messages)
            deliverable_draft = DeliverableDraft(
                title=title,
                deliverable_type=deliverable_type,
                content=final_text,
                summary=f"{title} generated by {cfg.agent_name} for workspace {state.get('workspace_id') or 'default'}.",
                metadata={
                    "agent": cfg.agent_name,
                    "domain": "marketing",
                    "tracking_prefix": cfg.deliverables.tracking_code_prefix,
                    "status": cfg.deliverables.default_status,
                    "structured_tool_outputs": tool_outputs,
                },
            )

        return {"deliverable": deliverable_draft}

    workflow = StateGraph(MarketingAgentState)
    workflow.add_node("agent", call_marketing_model)
    workflow.add_node("tools", ToolNode(resolved_tools))
    workflow.add_node("deliverable_evaluator", evaluate_deliverable)

    workflow.add_edge(START, "agent")
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "deliverable_evaluator": "deliverable_evaluator",
        },
    )
    workflow.add_edge("tools", "agent")
    workflow.add_edge("deliverable_evaluator", END)

    return workflow.compile()


# ==============================================================================
# 6. High-Level Execution Interfaces
# ==============================================================================

async def run_marketing_agent(
    user_message: str,
    workspace_id: Optional[str] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[MarketingAgentConfig] = None,
) -> MarketingAgentResponse:
    """Executes Nora via her compiled LangGraph StateGraph."""
    cfg = config or marketing_config
    llm = get_marketing_llm(cfg)

    # Step A: Retrieve initial brand context (with fallback instructions when missing)
    scoped_retriever = _build_scoped_brand_retriever(workspace_id, cfg)
    rag_result = scoped_retriever(user_message)
    brand_context = rag_result.get("context", "").strip()
    if not brand_context:
        brand_context = (
            cfg.rag.fallback_context
            if cfg.enable_strict_brand_grounding
            else "No specific brand documentation uploaded yet. Explicitly label any assumptions."
        )

    # Step B: Format messages using Nora's prompt template from prompts.py
    prompt_messages = get_marketing_prompt().format_messages(
        context=brand_context,
        input=user_message,
    )
    initial_messages: List[BaseMessage] = [prompt_messages[0]]  # SystemMessage
    if conversation_history:
        initial_messages.extend(conversation_history)
    initial_messages.append(prompt_messages[-1])  # HumanMessage with {context} & {input}

    # Step C: Build workspace-scoped tools & run StateGraph
    active_tools = get_active_marketing_tools(
        llm=llm,
        workspace_id=workspace_id,
        config=cfg,
    )
    graph = create_marketing_graph(llm=llm, tools=active_tools, config=cfg)

    graph_input: MarketingAgentState = {
        "messages": initial_messages,
        "workspace_id": workspace_id,
        "deliverable": None,
    }
    graph_output = await graph.ainvoke(graph_input)

    # Step D: Extract final assistant reply
    final_messages = graph_output.get("messages", [])
    final_reply_text = ""
    for msg in reversed(final_messages):
        if isinstance(msg, AIMessage) and msg.content:
            final_reply_text = str(msg.content)
            break

    default_follow_ups = [
        "تحب نحول الاستراتيجية دي لجدول محتوى 30 يوم على منصاتك؟",
        "هل تحب نجهز نسخ إعلانية (Ad Copy) ونراجعها بجودة تحريرية؟",
        "تحب نحسن جدول المحتوى الحالي ونوزعه على أهداف الحملة؟",
    ]

    return MarketingAgentResponse(
        reply=final_reply_text,
        agent_name=cfg.agent_name,
        role=cfg.agent_title,
        deliverable=graph_output.get("deliverable"),
        follow_up_suggestions=default_follow_ups,
    )


async def marketing_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """Standard LangGraph node interface for external multi-agent orchestration."""
    raw_messages = state.get("messages", [])
    workspace_id = state.get("workspace_id")

    last_user_message = ""
    for msg in reversed(raw_messages):
        if isinstance(msg, HumanMessage) or (isinstance(msg, dict) and msg.get("role") == "user"):
            last_user_message = msg.content if hasattr(msg, "content") else msg.get("content", "")
            break

    if not last_user_message:
        last_user_message = "أهلاً نورا، ساعديني في بناء خطة تسويقية لشركتي."

    history: List[BaseMessage] = []
    for m in raw_messages[:-1]:
        if isinstance(m, BaseMessage):
            history.append(m)
        elif isinstance(m, dict):
            role = m.get("role")
            content = m.get("content", "")
            if role == "user":
                history.append(HumanMessage(content=content))
            elif role == "assistant":
                history.append(AIMessage(content=content))

    agent_output: MarketingAgentResponse = await run_marketing_agent(
        user_message=last_user_message,
        workspace_id=workspace_id,
        conversation_history=history,
    )

    new_ai_message = AIMessage(
        content=agent_output.reply,
        name=agent_output.agent_name,
        additional_kwargs={
            "agent_name": agent_output.agent_name,
            "role": agent_output.role,
            "follow_up_suggestions": agent_output.follow_up_suggestions,
        },
    )

    updated_deliverables = list(state.get("deliverables", []))
    if agent_output.deliverable:
        updated_deliverables.append(agent_output.deliverable)

    return {
        "messages": [new_ai_message],
        "active_agent": "marketing",
        "deliverables": updated_deliverables,
    }