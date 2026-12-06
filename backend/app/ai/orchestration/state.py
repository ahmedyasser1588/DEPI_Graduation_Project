"""
Orchestration Shared State
--------------------------
TypedDict state schema shared across Alex (Supervisor Orchestrator) and
sub-specialist delegation nodes.
"""

from typing import Annotated, Any, Dict, List, Optional, Sequence, TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class OrchestratorState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    workspace_id: Optional[str]
    brand_context: str
    memories_context: str
    active_hired_roles: List[str]
    deliverable: Optional[Dict[str, Any]]
    pending_approval: Optional[Dict[str, Any]]
    marketplace_upsell: Optional[Dict[str, Any]]
    marketplace_upsells: List[Dict[str, Any]]
    delegated_agents: List[str]
