"""
Orchestration Graph Builder & Runner
------------------------------------
Compiles:
1. `alex_supervisor_graph`: Alex (AI Cofounder & Team Supervisor) LangGraph workflow
   supporting multi-agent delegation, Marketplace upsells, and real-time SSE streaming.
2. `run_alex_orchestrator` & `stream_alex_orchestrator`: Unified execution interfaces
   for ChatController.
"""

import logging
import re
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.ai.llm_factory import coerce_message_text, get_llm, trim_context_block, trim_history_messages
from app.ai.orchestration.state import OrchestratorState
from app.ai.orchestration.supervisor import (
    ALEX_SUPERVISOR_TOOLS,
    SPECIALIST_SHARED_TOOLS,
    SUPERVISOR_SYSTEM_PROMPT,
    active_orchestrator_ctx,
    call_supervisor_model,
    extract_tool_artifacts,
    orchestrator_aggregator,
)
from app.ai.tools.rag_tool import query_workspace_knowledge

logger = logging.getLogger(__name__)


def _should_continue_orchestration(
    state: OrchestratorState,
) -> Literal["tools", "aggregator"]:
    messages = state.get("messages", [])
    if messages and getattr(messages[-1], "tool_calls", None):
        return "tools"
    return "aggregator"


def create_alex_supervisor_graph() -> Any:
    """Constructs and compiles Alex's Supervisor LangGraph StateGraph."""
    workflow = StateGraph(OrchestratorState)
    workflow.add_node("supervisor", call_supervisor_model)
    workflow.add_node("tools", ToolNode(ALEX_SUPERVISOR_TOOLS))
    workflow.add_node("aggregator", orchestrator_aggregator)

    workflow.add_edge(START, "supervisor")
    workflow.add_conditional_edges(
        "supervisor",
        _should_continue_orchestration,
        {
            "tools": "tools",
            "aggregator": "aggregator",
        },
    )
    workflow.add_edge("tools", "supervisor")
    workflow.add_edge("aggregator", END)

    return workflow.compile()


alex_supervisor_graph = create_alex_supervisor_graph()


def _build_orchestrator_input(
    user_text: str,
    workspace_id: str,
    brand_summary: str,
    memories_summary: str,
    active_hired_roles: Sequence[str],
    catalog_id: Optional[str] = None,
    custom_instructions: Optional[str] = None,
    history: Optional[List[BaseMessage]] = None,
) -> OrchestratorState:
    rag_ctx = trim_context_block(
        query_workspace_knowledge(
            query=user_text,
            workspace_id=workspace_id,
            catalog_id=catalog_id,
        ),
        max_chars=3500,
    )
    hired_label = ", ".join(sorted(active_hired_roles)) if active_hired_roles else "cofounder_orchestrator only"
    system_prompt = (
        f"{SUPERVISOR_SYSTEM_PROMPT}\n\n"
        f"Active Hired Roles in This Workspace: {hired_label}\n\n"
        f"Company Context:\n{brand_summary}\n\n"
        f"Brand Memory:\n{memories_summary or 'None yet.'}\n\n"
        f"Custom Founder Instructions:\n{custom_instructions or 'None'}\n\n"
        f"Initial Knowledge Base Context:\n{rag_ctx}"
    )

    messages: List[BaseMessage] = [SystemMessage(content=system_prompt)]
    if history:
        messages.extend(trim_history_messages(history, max_messages=10, max_total_chars=5500))
    messages.append(HumanMessage(content=user_text))

    return {
        "messages": messages,
        "workspace_id": workspace_id,
        "brand_context": brand_summary,
        "memories_context": memories_summary,
        "active_hired_roles": list(active_hired_roles),
        "deliverable": None,
        "pending_approval": None,
        "marketplace_upsell": None,
        "marketplace_upsells": [],
        "delegated_agents": [],
    }


_RAW_UPSELL_HTML_RE = re.compile(
    r"(?:^|\n)(?:#{1,4}\s*)?(?:🛒[^\n]*\n+)?\s*<div\b[^>]*>.*?</div>",
    re.IGNORECASE | re.DOTALL,
)


def _extract_orchestrator_result(
    graph_output: Dict[str, Any],
    fallback_reply: str = "",
) -> Dict[str, Any]:
    final_messages = graph_output.get("messages", [])
    reply_text = ""
    for msg in reversed(final_messages):
        if isinstance(msg, AIMessage):
            candidate = coerce_message_text(msg.content)
            if candidate.strip():
                reply_text = _RAW_UPSELL_HTML_RE.sub("", candidate).strip()
                break

    upsells = list(graph_output.get("marketplace_upsells") or [])
    primary_upsell = graph_output.get("marketplace_upsell") or (upsells[0] if upsells else None)

    return {
        "reply": reply_text or fallback_reply,
        "deliverable": graph_output.get("deliverable"),
        "pending_approval": graph_output.get("pending_approval"),
        "sentiment_analysis": None,
        "marketplace_upsell": primary_upsell,
        "marketplace_upsells": upsells,
        "follow_up_suggestions": [
            "Would you like me to coordinate another department on this milestone?",
            "Should I store key decisions from this session into Brand Memory?",
        ],
    }


async def run_alex_orchestrator(
    user_text: str,
    workspace_id: str,
    brand_summary: str,
    memories_summary: str,
    active_hired_roles: Sequence[str],
    catalog_id: Optional[str] = None,
    custom_instructions: Optional[str] = None,
    history: Optional[List[BaseMessage]] = None,
    callbacks: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Runs Alex Supervisor Graph synchronously for `/send` turns."""
    graph_input = _build_orchestrator_input(
        user_text=user_text,
        workspace_id=workspace_id,
        brand_summary=brand_summary,
        memories_summary=memories_summary,
        active_hired_roles=active_hired_roles,
        catalog_id=catalog_id,
        custom_instructions=custom_instructions,
        history=history,
    )
    run_cfg = {"callbacks": callbacks} if callbacks else None

    ctx_token = active_orchestrator_ctx.set(
        {
            "workspace_id": workspace_id,
            "brand_summary": brand_summary,
            "memories_summary": memories_summary,
            "history": list(history or []),
            "callbacks": callbacks,
        }
    )
    try:
        graph_output = (
            await alex_supervisor_graph.ainvoke(graph_input, config=run_cfg)
            if run_cfg
            else await alex_supervisor_graph.ainvoke(graph_input)
        )
    finally:
        active_orchestrator_ctx.reset(ctx_token)

    return _extract_orchestrator_result(graph_output)


async def stream_alex_orchestrator(
    user_text: str,
    workspace_id: str,
    brand_summary: str,
    memories_summary: str,
    active_hired_roles: Sequence[str],
    catalog_id: Optional[str] = None,
    custom_instructions: Optional[str] = None,
    history: Optional[List[BaseMessage]] = None,
    callbacks: Optional[List[Any]] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """Streams Alex Supervisor tool/delegation stages and live tokens via LangGraph astream_events(v2)."""
    yield {
        "event": "status",
        "data": {"stage": "orchestrating", "message": "Alex is reviewing company roster & brand memory..."},
    }
    graph_input = _build_orchestrator_input(
        user_text=user_text,
        workspace_id=workspace_id,
        brand_summary=brand_summary,
        memories_summary=memories_summary,
        active_hired_roles=active_hired_roles,
        catalog_id=catalog_id,
        custom_instructions=custom_instructions,
        history=history,
    )
    run_cfg = {"callbacks": callbacks} if callbacks else None

    streamed_chunks: List[str] = []
    final_output: Dict[str, Any] = {}
    suppress_html = False

    ctx_token = active_orchestrator_ctx.set(
        {
            "workspace_id": workspace_id,
            "brand_summary": brand_summary,
            "memories_summary": memories_summary,
            "history": list(history or []),
            "callbacks": callbacks,
        }
    )
    try:
        async for ev in alex_supervisor_graph.astream_events(
            graph_input,
            config=run_cfg,
            version="v2",
        ):
            kind = ev.get("event")
            if kind == "on_tool_start":
                tool_name = ev.get("name", "tool")
                msg = (
                    "Alex is delegating subtask to hired specialist..."
                    if tool_name == "delegate_to_specialist"
                    else f"Alex is running {tool_name}..."
                )
                yield {"event": "status", "data": {"stage": "tool", "tool": tool_name, "message": msg}}
            elif kind == "on_chat_model_stream":
                # Only stream Alex's top-level supervisor tokens (ignore inner delegated calls)
                node_name = ev.get("metadata", {}).get("langgraph_node")
                if node_name and node_name != "supervisor":
                    continue
                chunk = ev.get("data", {}).get("chunk")
                chunk_text = coerce_message_text(getattr(chunk, "content", "")) if chunk else ""
                has_tool_chunks = bool(getattr(chunk, "tool_call_chunks", None))
                if chunk_text and not has_tool_chunks and not suppress_html:
                    div_idx = chunk_text.lower().find("<div")
                    if div_idx != -1:
                        clean_prefix = chunk_text[:div_idx]
                        if clean_prefix:
                            streamed_chunks.append(clean_prefix)
                            yield {"event": "token", "data": {"text": clean_prefix}}
                        suppress_html = True
                    else:
                        streamed_chunks.append(chunk_text)
                        yield {"event": "token", "data": {"text": chunk_text}}
            elif kind == "on_chain_end" and ev.get("name") == "LangGraph":
                candidate = ev.get("data", {}).get("output")
                if isinstance(candidate, dict):
                    final_output = candidate
    finally:
        active_orchestrator_ctx.reset(ctx_token)

    result = _extract_orchestrator_result(final_output, fallback_reply="".join(streamed_chunks))
    if not streamed_chunks and result["reply"]:
        yield {"event": "token", "data": {"text": result["reply"]}}

    yield {"event": "result", "data": result}


# ---------------------------------------------------------------------------
# Lightweight Tool-Capable Graph for Nora (Marketing), Tarek (Research), Salma (Finance)
# ---------------------------------------------------------------------------

def _specialist_should_continue(state: OrchestratorState) -> Literal["tools", "__end__"]:
    messages = state.get("messages", [])
    if messages and getattr(messages[-1], "tool_calls", None):
        return "tools"
    return END


async def _call_domain_specialist_model(
    state: OrchestratorState,
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    llm = get_llm(temperature=0.5, with_fallback=True).bind_tools(SPECIALIST_SHARED_TOOLS)
    response = await llm.ainvoke(state["messages"], config=config)
    return {"messages": [response]}


def _create_specialist_tool_graph() -> Any:
    wf = StateGraph(OrchestratorState)
    wf.add_node("specialist", _call_domain_specialist_model)
    wf.add_node("tools", ToolNode(SPECIALIST_SHARED_TOOLS))
    wf.add_edge(START, "specialist")
    wf.add_conditional_edges(
        "specialist",
        _specialist_should_continue,
        {"tools": "tools", END: END},
    )
    wf.add_edge("tools", "specialist")
    return wf.compile()


specialist_tool_graph = _create_specialist_tool_graph()


def _specialist_output_to_dict(messages: Sequence[BaseMessage], fallback_reply: str = "") -> Dict[str, Any]:
    reply_text = ""
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            candidate = coerce_message_text(msg.content)
            if candidate.strip():
                reply_text = candidate
                break
    artifacts = extract_tool_artifacts(messages)
    return {
        "reply": reply_text or fallback_reply,
        "deliverable": artifacts["deliverable"],
        "pending_approval": artifacts["pending_approval"],
        "sentiment_analysis": None,
        "marketplace_upsell": artifacts["marketplace_upsell"],
        "marketplace_upsells": artifacts["marketplace_upsells"],
        "follow_up_suggestions": [],
    }


async def run_specialist_with_tools(
    messages: List[BaseMessage],
    workspace_id: str,
    callbacks: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Executes Nora, Tarek, or Salma with RAG + Marketplace Upsell tools."""
    graph_input: OrchestratorState = {
        "messages": messages,
        "workspace_id": workspace_id,
        "brand_context": "",
        "memories_context": "",
        "active_hired_roles": [],
        "deliverable": None,
        "pending_approval": None,
        "marketplace_upsell": None,
        "marketplace_upsells": [],
        "delegated_agents": [],
    }
    run_cfg = {"callbacks": callbacks} if callbacks else None
    out = (
        await specialist_tool_graph.ainvoke(graph_input, config=run_cfg)
        if run_cfg
        else await specialist_tool_graph.ainvoke(graph_input)
    )
    return _specialist_output_to_dict(out.get("messages", []))


async def stream_specialist_with_tools(
    messages: List[BaseMessage],
    workspace_id: str,
    agent_name: str,
    callbacks: Optional[List[Any]] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """Streams live tokens & tool events for Nora, Tarek, and Salma."""
    llm = get_llm(temperature=0.5, with_fallback=True)
    run_cfg = {"callbacks": callbacks} if callbacks else None

    if not callable(getattr(llm, "bind_tools", None)):
        # Lightweight stream fallback for minimal/test LLM stubs without tool binding
        streamed: List[str] = []
        stream_iter = llm.astream(messages, config=run_cfg) if run_cfg else llm.astream(messages)
        async for chunk in stream_iter:
            piece = chunk.content if hasattr(chunk, "content") else str(chunk)
            if isinstance(piece, str) and piece:
                streamed.append(piece)
                yield {"event": "token", "data": {"text": piece}}
        yield {
            "event": "result",
            "data": {
                "reply": "".join(streamed),
                "deliverable": None,
                "pending_approval": None,
                "sentiment_analysis": None,
                "marketplace_upsell": None,
                "marketplace_upsells": [],
                "follow_up_suggestions": [],
            },
        }
        return

    graph_input: OrchestratorState = {
        "messages": messages,
        "workspace_id": workspace_id,
        "brand_context": "",
        "memories_context": "",
        "active_hired_roles": [],
        "deliverable": None,
        "pending_approval": None,
        "marketplace_upsell": None,
        "marketplace_upsells": [],
        "delegated_agents": [],
    }
    streamed_chunks: List[str] = []
    final_messages: Sequence[BaseMessage] = []

    async for ev in specialist_tool_graph.astream_events(
        graph_input,
        config=run_cfg,
        version="v2",
    ):
        kind = ev.get("event")
        if kind == "on_tool_start":
            tool_name = ev.get("name", "tool")
            yield {
                "event": "status",
                "data": {"stage": "tool", "tool": tool_name, "message": f"{agent_name} is running {tool_name}..."},
            }
        elif kind == "on_chat_model_stream":
            chunk = ev.get("data", {}).get("chunk")
            chunk_text = coerce_message_text(getattr(chunk, "content", "")) if chunk else ""
            has_tool_chunks = bool(getattr(chunk, "tool_call_chunks", None))
            if chunk_text and not has_tool_chunks:
                streamed_chunks.append(chunk_text)
                yield {"event": "token", "data": {"text": chunk_text}}
        elif kind == "on_chain_end" and ev.get("name") == "LangGraph":
            out = ev.get("data", {}).get("output")
            if isinstance(out, dict):
                final_messages = out.get("messages", [])

    result = _specialist_output_to_dict(final_messages, fallback_reply="".join(streamed_chunks))
    if not streamed_chunks and result["reply"]:
        yield {"event": "token", "data": {"text": result["reply"]}}
    yield {"event": "result", "data": result}
