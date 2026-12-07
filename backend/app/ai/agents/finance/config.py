"""
Finance Agent Configuration
---------------------------
Runtime settings for Salma (Financial Analyst).

Two kinds of settings live here:
* LLM settings (provider/model resolved by the shared LLMFactory).
* Modelling defaults (forecast horizon, scenario deltas, runway thresholds).
  Every default the engine applies is also written into the analysis
  `assumptions` list, so the founder always sees it.
"""

from typing import Optional

from pydantic import BaseModel, Field


class ScenarioDeltas(BaseModel):
    """How optimistic / pessimistic cases differ from the expected case."""

    revenue_growth_multiplier: float = Field(..., description="Multiplies the expected monthly revenue growth %")
    expense_multiplier: float = Field(..., description="Multiplies the starting monthly operating spend")


class FinanceAgentConfig(BaseModel):
    """Runtime configuration for Salma's execution."""

    # --- LLM ---------------------------------------------------------------
    provider: str = Field(default="auto", description="'auto', 'groq', 'openai' or 'google'")
    model_name: Optional[str] = Field(default=None, description="None = LLMFactory default for the provider")
    classify_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    extract_temperature: float = Field(default=0.0, ge=0.0, le=1.0, description="Extraction must be literal, not creative")
    explain_temperature: float = Field(default=0.3, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048)
    extract_max_tokens: int = Field(
        default=4096,
        description="Reasoning models (gpt-oss) count their thinking against this; too low and extraction fails",
    )

    # --- Context ------------------------------------------------------------
    enable_rag: bool = Field(default=True, description="Retrieve workspace documents (ChromaDB) before extracting inputs")
    rag_k: int = Field(default=4)
    extract_context_chars: int = Field(default=6000, description="Max characters of workspace documents sent to extraction")

    # --- Modelling defaults -------------------------------------------------
    default_forecast_months: int = Field(default=24, ge=1, le=60)
    default_target_runway_months: float = Field(default=18.0, gt=0)
    runway_critical_months: float = Field(default=3.0)
    runway_warning_months: float = Field(default=6.0)
    optimistic: ScenarioDeltas = Field(
        default_factory=lambda: ScenarioDeltas(revenue_growth_multiplier=1.5, expense_multiplier=0.95)
    )
    pessimistic: ScenarioDeltas = Field(
        default_factory=lambda: ScenarioDeltas(revenue_growth_multiplier=0.5, expense_multiplier=1.10)
    )

    # --- Guardrails ---------------------------------------------------------
    number_check_tolerance: float = Field(
        default=0.01,
        description="Relative tolerance when checking that numbers in the LLM explanation came from the engine",
    )


# Default singleton instance for easy import
finance_config = FinanceAgentConfig()
