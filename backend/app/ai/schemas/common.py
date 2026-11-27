"""
Common Schemas
--------------
Shared data structures across the AI layer:
- AgentResponse: Standard structured agent reply.
- DeliverableDraft: Structure for newly created documents/plans.
- SupervisorDecision: Routing decision object from Alex.
"""
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class DeliverableDraft(BaseModel):
    title: str = Field(..., description="Title of the deliverable")
    deliverable_type: str = Field(..., description="Category/Type of deliverable")
    content: str = Field(..., description="Markdown or structured content")
    summary: Optional[str] = Field(None, description="Executive summary")
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SupervisorDecision(BaseModel):
    next_agent: str = Field(..., description="Name of next agent to execute or 'FINISH'")
    task_instructions: str = Field(..., description="Specific instructions for the delegated agent")
    reasoning: Optional[str] = Field(None, description="Supervisor chain of thought reasoning")
