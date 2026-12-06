"""
Pitch Agent Configuration
--------------------------
Runtime settings for Youssef, the Pitch Advisor agent.

Defaults are tuned for investor-narrative generation:
- Moderate temperature for creative but disciplined storytelling.
- High max_tokens because pitch decks and Q&A sessions are long-form outputs.
"""

from pydantic import BaseModel, Field


class PitchAgentConfig(BaseModel):
    """Runtime configuration for the Pitch Advisor (Youssef) agent."""

    provider: str = Field(
        default="auto",
        description=(
            "LLM provider identifier ('auto', 'groq', 'openai', 'google'). "
            "Defaults to 'auto' so LLMFactory dynamically resolves the active provider."
        ),
    )

    model_name: str | None = Field(
        default= None ,
        description=(
            "LLM model identifier. None = LLMFactory default for the active provider."
        ),
    )

    temperature: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description=(
            "Sampling temperature. 0.5 balances investor-grade precision "
            "with the narrative creativity needed for compelling pitch storytelling."
        ),
    )

    max_tokens: int = Field(
        default=4096,
        ge=512,
        le=8192,
        description=(
            "Maximum tokens in the LLM response. 4096 accommodates a full "
            "10-slide pitch deck or an extended VC Q&A simulation."
        ),
    )

    rag_top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description=(
            "Number of document chunks to retrieve from ChromaDB when building "
            "brand context (product, traction, team, market). "
            "Higher values give richer context at the cost of token usage."
        ),
    )

    streaming: bool = Field(
        default=True,
        description=(
            "Whether to stream tokens back to the client in real time. "
            "Set to False for batch / test environments."
        ),
    )


# ---------------------------------------------------------------------------
# Module-level singleton — import this everywhere instead of constructing anew
# ---------------------------------------------------------------------------
pitch_agent_config = PitchAgentConfig()