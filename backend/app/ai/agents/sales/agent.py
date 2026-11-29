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

import logging
from typing import Annotated, Sequence, TypedDict, Optional, List, Dict, Any, Literal

from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

# Configuration, Prompts, Tools & Schemas
from app.ai.agents.sales.config import sales_config, SalesAgentConfig
from app.ai.agents.sales.prompts import SALES_SYSTEM_PROMPT
from app.ai.agents.sales.schemas import (
    SalesAgentResponse,
    SalesPlaybookDeliverable,
)
from app.ai.agents.sales.tools import SALES_TOOLS, query_workspace_knowledge
from app.ai.tools import ALL_SHARED_TOOLS
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType
from app.ai.llm_factory import get_llm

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
    """Internal StateGraph state schema for Karim."""
    messages: Annotated[Sequence[BaseMessage], add_messages]
    workspace_id: Optional[str]
    deliverable: Optional[DeliverableDraft]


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


async def call_sales_model(state: SalesAgentState) -> Dict[str, Any]:
    """
    Node 1: Executes the LLM with tool binding.
    """
    llm = get_sales_llm()
    llm_with_tools = llm.bind_tools(ACTIVE_SALES_TOOLS)

    response = await llm_with_tools.ainvoke(state["messages"])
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


async def evaluate_deliverable(state: SalesAgentState) -> Dict[str, Any]:
    """
    Node 3: Evaluates whether to package a DeliverableDraft for Notion / MongoDB.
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

    deliverable_draft: Optional[DeliverableDraft] = None
    if _is_playbook_requested(initial_user_prompt):
        deliverable_draft = DeliverableDraft(
            title="B2B Sales Playbook & Conversion Engine",
            deliverable_type=DeliverableType.SALES_PLAYBOOK.value,
            content=final_text,
            summary=f"Official Sales Playbook generated for workspace {state.get('workspace_id') or 'default'}.",
            metadata={"agent": "Karim", "domain": "sales"},
        )

    return {"deliverable": deliverable_draft}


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

async def run_sales_agent(
    user_message: str,
    workspace_id: Optional[str] = None,
    conversation_history: Optional[List[BaseMessage]] = None,
    config: Optional[SalesAgentConfig] = None,
) -> SalesAgentResponse:
    """
    Executes Karim via his compiled LangGraph StateGraph.
    """
    cfg = config or sales_config

    # Step A: Retrieve Brand Context via RAG from ChromaDB
    brand_context = "No specific brand documentation uploaded yet. Use reasonable assumptions."
    if cfg.enable_rag and workspace_id:
        try:
            retrieved = query_workspace_knowledge(
                query=user_message,
                workspace_id=workspace_id,
                limit=cfg.rag_k,
            )
            if retrieved and retrieved.strip():
                brand_context = retrieved
        except Exception as e:
            logger.warning(f"RAG retrieval skipped for sales agent: {e}")

    # Step B: Assemble System & Conversational Messages
    full_system_prompt = (
        f"{SALES_SYSTEM_PROMPT}\n\n"
        f"--- VERIFIED BRAND KNOWLEDGE CONTEXT (FROM CHROMADB) ---\n"
        f"{brand_context}\n"
        f"---------------------------------------------------------"
    )

    initial_messages: List[BaseMessage] = [SystemMessage(content=full_system_prompt)]
    if conversation_history:
        initial_messages.extend(conversation_history)
    initial_messages.append(HumanMessage(content=user_message))

    # Step C: Invoke the Compiled StateGraph
    graph_input: SalesAgentState = {
        "messages": initial_messages,
        "workspace_id": workspace_id,
        "deliverable": None,
    }

    graph_output = await sales_agent_graph.ainvoke(graph_input)

    # Extract final AIMessage content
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
        reply=final_reply_text,
        agent_name="Karim",
        role="Sales Specialist",
        deliverable=graph_output.get("deliverable"),
        follow_up_suggestions=default_follow_ups,
    )


async def sales_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Standard LangGraph node interface for external orchestration.
    """
    raw_messages = state.get("messages", [])
    workspace_id = state.get("workspace_id")

    # Extract last user message
    last_user_message = ""
    for msg in reversed(raw_messages):
        if isinstance(msg, HumanMessage) or (isinstance(msg, dict) and msg.get("role") == "user"):
            last_user_message = msg.content if hasattr(msg, "content") else msg.get("content", "")
            break

    if not last_user_message:
        last_user_message = "أهلاً كريم، ساعدني في تحسين مبيعات شركتي."

    # Convert conversation history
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

    agent_output: SalesAgentResponse = await run_sales_agent(
        user_message=last_user_message,
        workspace_id=workspace_id,
        conversation_history=history,
    )

    new_ai_message = AIMessage(
        content=agent_output.reply,
        name="Karim",
        additional_kwargs={
            "agent_name": "Karim",
            "role": "Sales Specialist",
            "follow_up_suggestions": agent_output.follow_up_suggestions,
        }
    )

    updated_deliverables = list(state.get("deliverables", []))
    if agent_output.deliverable:
        updated_deliverables.append(agent_output.deliverable)

    return {
        "messages": [new_ai_message],
        "active_agent": "sales",
        "deliverables": updated_deliverables,
    }
