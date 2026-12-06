"""
Pitch Advisor Agent Package (Youssef)
-------------------------------------
Exports Youssef's configuration, prompt templates, Pydantic deliverable schemas,
pitch evaluation tools, and execution interfaces (`run_pitch_agent`,
`stream_pitch_agent`, and `pitch_node`).
"""

from app.ai.agents.pitch.agent import (
    pitch_node,
    run_pitch_agent,
    stream_pitch_agent,
)
from app.ai.agents.pitch.config import (
    PitchAgentConfig,
    pitch_agent_config,
)
from app.ai.agents.pitch.prompts import (
    PITCH_SYSTEM_PROMPT,
    PitchTask,
    get_pitch_task_prompt,
)
from app.ai.agents.pitch.schemas import (
    PitchDeckDeliverable,
    PitchScoreReport,
    PitchSlide,
    QnAPair,
    VCQnADeliverable,
)
from app.ai.agents.pitch.tools import (
    pitch_score_rubric_tool,
    score_pitch_text,
    slide_outline_formatter_tool,
)

__all__ = [
    # Agent Runners & LangGraph Node
    "run_pitch_agent",
    "stream_pitch_agent",
    "pitch_node",
    # Config
    "PitchAgentConfig",
    "pitch_agent_config",
    # Prompts
    "PitchTask",
    "PITCH_SYSTEM_PROMPT",
    "get_pitch_task_prompt",
    # Schemas
    "PitchDeckDeliverable",
    "PitchScoreReport",
    "PitchSlide",
    "QnAPair",
    "VCQnADeliverable",
    # Tools
    "score_pitch_text",
    "pitch_score_rubric_tool",
    "slide_outline_formatter_tool",
]