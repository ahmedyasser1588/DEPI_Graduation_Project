"""
Orchestration Package
---------------------
Coordinates multi-agent execution workflows:
- routing.py: Canonical 6-agent registry & Marketplace upsell guard (`check_specialist_availability`).
- state.py: OrchestratorState definition.
- supervisor.py: Alex (AI Cofounder) supervisor node & live cross-agent delegation.
- graph.py: Compiled LangGraph StateGraphs (`alex_supervisor_graph`, `specialist_tool_graph`).
"""

from app.ai.orchestration.graph import (
    alex_supervisor_graph,
    run_alex_orchestrator,
    run_specialist_with_tools,
    specialist_tool_graph,
    stream_alex_orchestrator,
    stream_specialist_with_tools,
)
from app.ai.orchestration.routing import (
    OFFICIAL_MARKETPLACE_AGENTS,
    active_hired_roles_ctx,
    check_specialist_availability,
    evaluate_specialist_availability,
)

__all__ = [
    "alex_supervisor_graph",
    "specialist_tool_graph",
    "run_alex_orchestrator",
    "stream_alex_orchestrator",
    "run_specialist_with_tools",
    "stream_specialist_with_tools",
    "OFFICIAL_MARKETPLACE_AGENTS",
    "active_hired_roles_ctx",
    "check_specialist_availability",
    "evaluate_specialist_availability",
]
