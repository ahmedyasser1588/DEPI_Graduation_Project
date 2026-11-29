"""
Pitch Agent Tools
------------------
Two custom LangChain tools specific to Youssef, the Pitch Advisor:

  1. slide_outline_formatter   — Converts raw bullet notes into a clean Markdown slide structure.
  2. pitch_score_rubric        — Scores a pitch text across 5 VC dimensions using keyword heuristics.

Both tools are deterministic (no LLM calls inside) — fast, testable, and always consistent.
They are registered as LangChain @tool decorators so agent.py can bind them to the LLM.

Shared tools from app/ai/tools/ that Youssef also uses:
  - rag_tool.py     → retrieve brand context from ChromaDB
  - web_search.py   → look up market sizes, competitor funding rounds
  - database.py     → fetch previous pitch deliverables from MongoDB
"""

import re
import logging
from typing import Optional, List

from pydantic import BaseModel, Field
from langchain_core.tools import tool

from app.ai.agents.pitch.schemas import PitchSlide

logger = logging.getLogger(__name__)


# ===========================================================================
# TOOL 1: slide_outline_formatter
# ===========================================================================

# Standard VC slide order used as a reference map
_VC_SLIDE_ORDER: List[str] = [
    "problem",
    "solution",
    "market",
    "product",
    "traction",
    "business_model",
    "team",
    "competition",
    "financials",
    "ask",
]

_SLIDE_TYPE_KEYWORDS: dict = {
    "problem":        ["problem", "pain", "challenge", "issue", "gap"],
    "solution":       ["solution", "how it works", "approach", "our fix"],
    "market":         ["market", "tam", "sam", "som", "size", "opportunity"],
    "product":        ["product", "demo", "features", "platform", "technology"],
    "traction":       ["traction", "users", "revenue", "mrr", "customers", "growth"],
    "business_model": ["business model", "monetize", "revenue model", "pricing", "how we make money"],
    "team":           ["team", "founder", "ceo", "cto", "experience", "background"],
    "competition":    ["competition", "competitor", "landscape", "versus", "differentiation"],
    "financials":     ["financials", "runway", "burn", "projection", "forecast", "p&l"],
    "ask":            ["ask", "raise", "funding", "investment", "use of funds", "seeking"],
}


def _detect_slide_type(title: str) -> str:
    """Infers the slide category from its title using keyword matching."""
    title_lower = title.lower()
    for slide_type, keywords in _SLIDE_TYPE_KEYWORDS.items():
        if any(kw in title_lower for kw in keywords):
            return slide_type
    return "content"


def _parse_raw_notes_to_slides(raw_notes: str) -> List[PitchSlide]:
    """
    Splits raw bullet-point notes into PitchSlide objects.

    Expected input format:
        ## Slide Title
        - Bullet point 1
        - Bullet point 2
        > Speaker note (optional — lines starting with '>')

    Each ## heading starts a new slide.
    """
    slides: List[PitchSlide] = []
    # Split on markdown h2 headings
    sections = re.split(r"\n##\s+", "\n" + raw_notes.strip())
    sections = [s.strip() for s in sections if s.strip()]

    for idx, section in enumerate(sections, start=1):
        lines = section.split("\n")
        title = lines[0].strip().lstrip("#").strip() if lines else f"Slide {idx}"

        content_lines = []
        speaker_lines = []

        for line in lines[1:]:
            stripped = line.strip()
            if stripped.startswith(">"):
                speaker_lines.append(stripped.lstrip(">").strip())
            elif stripped:
                content_lines.append(stripped)

        content_md = "\n".join(content_lines) if content_lines else "_No content provided._"
        speaker_notes = " ".join(speaker_lines) if speaker_lines else None
        slide_type = _detect_slide_type(title)

        slides.append(
            PitchSlide(
                slide_number=idx,
                title=title,
                content=content_md,
                speaker_notes=speaker_notes,
                slide_type=slide_type,
            )
        )

    return slides


def _slides_to_markdown(slides: List[PitchSlide]) -> str:
    """Renders a list of PitchSlide objects into clean Markdown output."""
    output_blocks = []
    for slide in slides:
        block = [
            f"## Slide {slide.slide_number}: {slide.title}",
            f"**Type:** `{slide.slide_type}`\n",
            slide.content,
        ]
        if slide.speaker_notes:
            block.append(f"\n> 🎤 **Speaker Notes:** {slide.speaker_notes}")
        output_blocks.append("\n".join(block))

    return "\n\n---\n\n".join(output_blocks)


def format_slide_outline(raw_notes: str) -> str:
    """
    Converts raw bullet-point pitch notes into a structured Markdown slide outline.

    Args:
        raw_notes: Unstructured notes with ## headings per slide,
                   bullet points as content, and > lines as speaker notes.

    Returns:
        Clean Markdown string of formatted slides with type labels and speaker notes.
    """
    if not raw_notes or not raw_notes.strip():
        return "Error: No slide notes provided. Please supply content with ## headings per slide."

    try:
        slides = _parse_raw_notes_to_slides(raw_notes)
        if not slides:
            return "Error: Could not parse any slides. Ensure each slide starts with a ## heading."

        formatted = _slides_to_markdown(slides)
        summary = (
            f"✅ Formatted {len(slides)} slides.\n\n"
            f"**Slide Types Detected:** "
            f"{', '.join(s.slide_type for s in slides)}\n\n"
            "---\n\n"
        )
        return summary + formatted

    except Exception as e:
        logger.error(f"slide_outline_formatter failed: {e}", exc_info=True)
        return f"Error formatting slides: {str(e)}"


class SlideFormatterInput(BaseModel):
    raw_notes: str = Field(
        ...,
        description=(
            "Raw pitch notes to format into slides. "
            "Use ## headings to separate each slide, bullet points (-) for content, "
            "and > lines for speaker notes."
        ),
    )


@tool("slide_outline_formatter", args_schema=SlideFormatterInput)
def slide_outline_formatter_tool(raw_notes: str) -> str:
    """
    Format raw pitch notes into a clean, structured Markdown slide outline.
    Use this tool when the founder provides unstructured bullet points or notes
    and wants them organized into a proper investor deck slide structure.
    Each slide is labeled by type (problem, solution, market, traction, etc.)
    and speaker notes are extracted automatically.
    """
    return format_slide_outline(raw_notes)


# ===========================================================================
# TOOL 2: pitch_score_rubric
# ===========================================================================

# Scoring keywords per VC dimension
_RUBRIC_KEYWORDS: dict = {
    "clarity": {
        "positive": ["clear", "concise", "simple", "focused", "straightforward", "compelling"],
        "negative": ["confusing", "vague", "unclear", "jargon", "complex", "scattered"],
    },
    "traction": {
        "positive": ["revenue", "mrr", "arr", "users", "growth", "customers", "retention",
                     "paying", "traction", "pilot", "signed"],
        "negative": ["no revenue", "pre-revenue", "no customers", "zero users", "no traction"],
    },
    "team": {
        "positive": ["founder", "experience", "background", "domain expert", "cto", "ceo",
                     "previously", "built", "exited", "phd", "harvard", "stanford", "15 years"],
        "negative": ["no team", "first time", "no experience", "solo", "unproven"],
    },
    "market_size": {
        "positive": ["billion", "trillion", "tam", "sam", "som", "growing", "large market",
                     "massive", "underserved", "$b", "$t"],
        "negative": ["small market", "niche only", "limited market", "no data"],
    },
    "ask": {
        "positive": ["raise", "seeking", "pre-seed", "seed", "series", "use of funds",
                     "runway", "12 months", "18 months", "milestone"],
        "negative": ["unclear ask", "no ask", "how much", "unknown amount"],
    },
}


def _score_dimension(text_lower: str, dimension: str) -> float:
    """
    Scores a single VC rubric dimension out of 10 using keyword presence heuristics.

    Scoring logic:
      - Each positive keyword hit adds +1.5 points (capped at 8.5)
      - Each negative keyword hit subtracts 1.5 points (floored at 1.0)
      - Base score is 5.0 (neutral — assumed average pitch)
    """
    keywords = _RUBRIC_KEYWORDS.get(dimension, {"positive": [], "negative": []})
    base = 5.0

    positive_hits = sum(1 for kw in keywords["positive"] if kw in text_lower)
    negative_hits = sum(1 for kw in keywords["negative"] if kw in text_lower)

    score = base + (positive_hits * 1.5) - (negative_hits * 1.5)
    return round(max(1.0, min(10.0, score)), 1)


def score_pitch_text(pitch_text: str) -> str:
    """
    Scores a pitch text across 5 VC rubric dimensions using keyword heuristics.

    Args:
        pitch_text: The raw pitch deck content, narrative, or slide text to evaluate.

    Returns:
        Formatted Markdown rubric report with per-dimension scores and an overall score.
    """
    if not pitch_text or not pitch_text.strip():
        return "Error: No pitch text provided to score."

    try:
        text_lower = pitch_text.lower()
        dimensions = ["clarity", "traction", "team", "market_size", "ask"]

        scores: dict = {}
        for dim in dimensions:
            scores[dim] = _score_dimension(text_lower, dim)

        overall = round(sum(scores.values()) / len(scores), 1)

        # Verdict
        if overall < 5.0:
            verdict = "❌ **Not Investor Ready** — Major gaps need to be addressed first."
        elif overall < 7.0:
            verdict = "⚠️ **Needs Work** — Strong potential but several key areas need strengthening."
        elif overall < 9.0:
            verdict = "✅ **Strong Pitch** — Ready for investor conversations with minor refinements."
        else:
            verdict = "🚀 **Fundable** — Excellent pitch. Proceed with investor outreach."

        # Build report
        lines = [
            f"## 📊 Pitch Score Report\n",
            f"**Overall Score:** `{overall}/10`",
            f"**Verdict:** {verdict}\n",
            "### Dimension Breakdown:\n",
        ]

        dimension_labels = {
            "clarity":     "🗣️  Clarity & Narrative",
            "traction":    "📈  Traction & Proof",
            "team":        "👥  Team Strength",
            "market_size": "🌍  Market Size",
            "ask":         "💰  The Ask",
        }

        for dim in dimensions:
            score = scores[dim]
            bar_filled = int(score)
            bar = "█" * bar_filled + "░" * (10 - bar_filled)
            label = dimension_labels.get(dim, dim)
            lines.append(f"- **{label}:** `{score}/10`  `{bar}`")

        lines.append(
            "\n> ⚡ _Note: This is a heuristic keyword-based score. "
            "Youssef's full AI critique will provide deeper qualitative feedback._"
        )

        return "\n".join(lines)

    except Exception as e:
        logger.error(f"pitch_score_rubric failed: {e}", exc_info=True)
        return f"Error scoring pitch: {str(e)}"


class PitchRubricInput(BaseModel):
    pitch_text: str = Field(
        ...,
        description=(
            "The pitch deck content, narrative, or slide text to evaluate. "
            "Can be raw bullet points, Markdown, or plain prose. "
            "Should include at minimum the problem, solution, market, and ask."
        ),
    )


@tool("pitch_score_rubric", args_schema=PitchRubricInput)
def pitch_score_rubric_tool(pitch_text: str) -> str:
    """
    Score a pitch deck or narrative across 5 VC rubric dimensions:
    Clarity, Traction, Team, Market Size, and The Ask.
    Returns a Markdown report with per-dimension scores (0–10), an overall score,
    and an investor verdict (Not Ready / Needs Work / Strong / Fundable).
    Use this tool before giving qualitative feedback to ground your critique in data.
    """
    return score_pitch_text(pitch_text)


# ---------------------------------------------------------------------------
# Convenience aliases for direct imports in agent.py
# ---------------------------------------------------------------------------
slide_outline_formatter = slide_outline_formatter_tool
pitch_score_rubric = pitch_score_rubric_tool

# Full list of Youssef's custom tools — bind these in agent.py
PITCH_TOOLS = [
    slide_outline_formatter_tool,
    pitch_score_rubric_tool,
]
