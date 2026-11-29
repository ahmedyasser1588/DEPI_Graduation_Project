"""
Pitch Agent Schemas
--------------------
Pydantic output shapes for all deliverables Youssef can produce:

  1. PitchSlide             — A single slide in a deck (title + content + notes)
  2. PitchDeckDeliverable   — A full 10-slide investor deck
  3. VCQnADeliverable       — A VC Q&A simulation session with coaching notes
  4. PitchScoreReport       — A scored critique of an existing pitch

These schemas are used by:
  - agent.py  → to parse and validate LLM-structured output
  - tools.py  → PitchSlide is shared with the slide formatter tool
"""

from __future__ import annotations

from typing import Dict, List, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 1. PitchSlide — Atomic unit of a pitch deck
# ---------------------------------------------------------------------------
class PitchSlide(BaseModel):
    """Represents a single slide inside an investor pitch deck."""

    slide_number: int = Field(
        ...,
        ge=1,
        description="1-based position of this slide in the deck (e.g. 1 = Problem slide).",
    )

    title: str = Field(
        ...,
        description="Slide headline visible on the presentation (e.g. 'The Problem', 'Market Size').",
    )

    content: str = Field(
        ...,
        description=(
            "Body content of the slide formatted in Markdown. "
            "Should be concise — 3 to 5 bullet points max per slide."
        ),
    )

    speaker_notes: Optional[str] = Field(
        default=None,
        description=(
            "Optional extended talking points the founder speaks aloud during the pitch. "
            "Goes deeper than the visible slide content."
        ),
    )

    slide_type: str = Field(
        default="content",
        description=(
            "Slide category tag for rendering. "
            "Values: 'cover', 'problem', 'solution', 'market', 'product', "
            "'traction', 'business_model', 'team', 'competition', 'financials', 'ask', 'content'."
        ),
    )


# ---------------------------------------------------------------------------
# 2. PitchDeckDeliverable — Full 10-slide pitch deck
# ---------------------------------------------------------------------------
class PitchDeckDeliverable(BaseModel):
    """
    A complete investor pitch deck following the standard VC 10-slide structure:
    Problem → Solution → Market → Product → Traction →
    Business Model → Team → Competition → Financials → The Ask
    """

    title: str = Field(
        ...,
        description="Deck title (e.g. 'Series A Pitch Deck — Daz Apparel, Nov 2026').",
    )

    tagline: str = Field(
        ...,
        description=(
            "One-sentence company positioning statement that appears on the cover slide "
            "(e.g. 'The first AI-powered fashion marketplace for Gen Z in MENA')."
        ),
    )

    investor_target_profile: str = Field(
        ...,
        description=(
            "Description of the ideal investor for this deck "
            "(e.g. 'Pre-seed/Seed VC focused on consumer tech in MENA & Africa')."
        ),
    )

    slides: List[PitchSlide] = Field(
        ...,
        min_length=5,
        description=(
            "Ordered list of pitch slides. Must follow the standard VC narrative arc. "
            "Minimum 5 slides; ideal is 10."
        ),
    )

    full_narrative_markdown: str = Field(
        ...,
        description=(
            "Complete pitch deck content as a single Markdown document. "
            "Used for Notion/Google Drive sync and the deliverable card preview."
        ),
    )

    funding_ask: Optional[str] = Field(
        default=None,
        description=(
            "The capital raise amount and intended use of funds "
            "(e.g. '$500K pre-seed to fund 6-month runway and product launch')."
        ),
    )

    stage: Optional[str] = Field(
        default=None,
        description="Funding stage this deck targets (e.g. 'Pre-seed', 'Seed', 'Series A').",
    )


# ---------------------------------------------------------------------------
# 3. VCQnADeliverable — Investor Q&A simulation session
# ---------------------------------------------------------------------------
class QnAPair(BaseModel):
    """A single investor question paired with the coached founder answer."""

    question: str = Field(
        ...,
        description="A realistic tough question a VC partner would ask during a pitch meeting.",
    )

    answer: str = Field(
        ...,
        description=(
            "The coached, investor-ready answer the founder should deliver. "
            "Should be confident, data-grounded, and concise (under 90 seconds when spoken)."
        ),
    )

    difficulty: str = Field(
        default="medium",
        description="Difficulty rating of the question: 'easy', 'medium', or 'hard'.",
    )

    category: str = Field(
        default="general",
        description=(
            "Category of the question. Values: "
            "'traction', 'market', 'team', 'competition', 'financials', 'product', 'general'."
        ),
    )


class VCQnADeliverable(BaseModel):
    """
    A simulated VC Q&A session preparing the founder for a real investor meeting.
    Contains tough questions, coached answers, and session-level coaching notes.
    """

    title: str = Field(
        ...,
        description="Session title (e.g. 'Seed Round VC Q&A Practice — 12 Questions').",
    )

    investor_persona: str = Field(
        ...,
        description=(
            "Profile of the simulated investor Youssef is roleplaying "
            "(e.g. 'Partner at a $200M MENA-focused VC fund, ex-McKinsey, skeptical of unproven markets')."
        ),
    )

    questions_and_answers: List[QnAPair] = Field(
        ...,
        min_length=3,
        description="Ordered list of Q&A pairs from easiest to most challenging.",
    )

    tough_question_count: int = Field(
        ...,
        ge=0,
        description="Count of questions classified as 'hard' difficulty.",
    )

    coaching_notes: str = Field(
        ...,
        description=(
            "Overall session debrief. Highlights patterns the founder struggles with, "
            "body language tips, and 2–3 key messages to sharpen before the real meeting."
        ),
    )

    readiness_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description=(
            "Youssef's subjective readiness rating (0–10) based on "
            "the quality of the founder's context and traction data available."
        ),
    )


# ---------------------------------------------------------------------------
# 4. PitchScoreReport — Critique and scoring of an existing pitch
# ---------------------------------------------------------------------------
class PitchScoreReport(BaseModel):
    """
    A structured critique and VC-rubric score of an existing pitch deck or narrative.
    Used when the founder asks Youssef to review and improve their pitch.
    """

    title: str = Field(
        ...,
        description="Report title (e.g. 'Pitch Review Report — Daz Apparel Seed Deck').",
    )

    overall_score: float = Field(
        ...,
        ge=0.0,
        le=10.0,
        description=(
            "Composite investor-readiness score out of 10. "
            "< 5: Not ready. 5–7: Needs work. 7–9: Strong. 9–10: Fundable."
        ),
    )

    breakdown: Dict[str, float] = Field(
        ...,
        description=(
            "Per-dimension scores (each out of 10) across the standard VC rubric dimensions. "
            "Expected keys: 'clarity', 'traction', 'team', 'market_size', 'ask'."
        ),
    )

    strengths: List[str] = Field(
        ...,
        min_length=1,
        description="List of 2–4 genuine strengths a VC would highlight positively.",
    )

    gaps: List[str] = Field(
        ...,
        min_length=1,
        description="List of 2–5 critical gaps or red flags that would cause a VC to pass.",
    )

    priority_fixes: List[str] = Field(
        default_factory=list,
        description=(
            "Ordered list of the top 3 highest-impact changes the founder should make "
            "before the next investor meeting."
        ),
    )

    revised_narrative: Optional[str] = Field(
        default=None,
        description=(
            "Optional Markdown rewrite of the weakest section of the pitch "
            "as Youssef would want it worded for investors."
        ),
    )

    investor_verdict: str = Field(
        default="pass",
        description=(
            "Simulated VC verdict: 'pass', 'maybe_with_changes', or 'fundable'. "
            "Derived from overall_score: <5=pass, 5-7=maybe_with_changes, >7=fundable."
        ),
    )
