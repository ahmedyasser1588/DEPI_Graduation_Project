"""
Agent State
-----------
Defines the shared state passed between all nodes in the LangGraph workflow:
- messages: Conversational history
- workspace_id: Multi-tenant brand context
- active_agent: Currently executing specialist
- deliverables: Artifacts produced during the execution
- requires_approval: Human-in-the-loop flag for sensitive actions
"""
# TODO: Define AgentState using typing.TypedDict or Pydantic
