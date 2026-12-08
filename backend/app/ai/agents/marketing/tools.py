"""
Marketing Tools
Tools specific to Nora Marketing Agent.

These tools validate and format marketing deliverables.
They do not generate marketing content using another LLM.
"""

import json
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, Field
from langchain_core.tools import tool


from app.ai.agents.marketing.prompts import (
        CONTENT_GENERATION_PROMPT,
        CONTENT_REVIEW_PROMPT,
        CALENDAR_OPTIMIZATION_PROMPT,
    )



# =========================================================
# OUTPUT SCHEMAS
# =========================================================

class BrandContextOutput(BaseModel):
    """Consolidated brand information retrieved from the workspace."""

    brand_context: str = Field(
        description="Relevant brand information retrieved from workspace documents."
    )
    available_information: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)


class GeneratedContentOutput(BaseModel):
    """Structured output for generated marketing content."""

    platform: str
    content_type: str
    objective: str
    hook: str = ""
    headline: str = ""
    script: str = ""
    scenes: list[str] = Field(default_factory=list)
    caption: str = ""
    primary_text: str = ""
    description: str = ""
    hashtags: list[str] = Field(default_factory=list)
    call_to_action: str
    creative_direction: str = ""


class ContentReviewOutput(BaseModel):
    """Structured quality assessment of marketing content."""

    brand_alignment: int = Field(ge=1, le=10)
    audience_relevance: int = Field(ge=1, le=10)
    objective_alignment: int = Field(ge=1, le=10)
    hook_effectiveness: int = Field(ge=1, le=10)
    message_clarity: int = Field(ge=1, le=10)
    cta_effectiveness: int = Field(ge=1, le=10)
    platform_suitability: int = Field(ge=1, le=10)
    factual_accuracy: int = Field(ge=1, le=10)

    overall_score: float = Field(ge=1, le=10)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    improvement_suggestions: list[str] = Field(default_factory=list)

    review_decision: Literal["APPROVED", "NEEDS_REVISION"]


class CalendarPost(BaseModel):
    """A single post in a marketing content calendar."""

    day: int = Field(ge=1, le=90)
    platform: str
    content_type: str
    topic: str
    caption: str
    objective: str
    call_to_action: str


class CalendarOptimizationOutput(BaseModel):
    """Analysis and optimization result for a content calendar."""

    optimized_calendar: list[CalendarPost]
    content_distribution: dict[str, int]
    detected_issues: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    optimization_summary: str


# =========================================================
# INPUT SCHEMAS
# =========================================================

class ContentCalendarItemInput(BaseModel):
    """Input structure for a single content calendar item."""

    day: int = Field(ge=1, le=90)
    platform: str = Field(min_length=1)
    content_type: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    caption: str = Field(min_length=1)
    hashtags: list[str] = Field(default_factory=list)
    call_to_action: str = Field(min_length=1)


class ContentCalendarInput(BaseModel):
    """Input structure for a complete content calendar."""

    duration_days: int = Field(ge=1, le=90)
    target_audience: str = Field(min_length=1)
    content_items: list[ContentCalendarItemInput] = Field(min_length=1)


class AdCopyVariant(BaseModel):
    """Structure of one advertising copy variant."""

    platform: str = Field(min_length=1)
    headline: str = Field(min_length=1)
    primary_text: str = Field(min_length=1)
    description: Optional[str] = None
    call_to_action: str = Field(min_length=1)


class AdCopyFormatterInput(BaseModel):
    """Input structure for formatting advertising copies."""

    campaign_name: str = Field(min_length=1)
    variants: list[AdCopyVariant] = Field(min_length=1)


class CampaignBriefInput(BaseModel):
    """Input structure for a marketing campaign brief."""

    campaign_name: str = Field(min_length=1)
    campaign_objective: str = Field(min_length=1)
    target_audience: str = Field(min_length=1)
    key_message: str = Field(min_length=1)

    marketing_channels: list[str] = Field(min_length=1)
    campaign_phases: list[str] = Field(min_length=1)

    call_to_action: str = Field(min_length=1)
    success_metrics: list[str] = Field(min_length=1)


class BrandIntelligenceInput(BaseModel):
    query: str = Field(
        min_length=3,
        description="The brand information or marketing context needed by the agent.",
    )


class ContentGenerationInput(BaseModel):
    platform: str = Field(
        description="Target platform, such as Instagram, LinkedIn, or TikTok."
    )

    content_type: Literal[
        "social_post",
        "reel",
        "tiktok_script",
        "linkedin_post",
        "ad_copy",
        "content_ideas",
    ]

    marketing_objective: str
    target_audience: str
    product_details: str

    brand_context: str = Field(
        description="Verified brand information retrieved from the workspace."
    )

    tone_of_voice: str = Field(
        default="Follow the brand voice provided in the brand context."
    )

    additional_instructions: str = ""


class ContentQualityReviewInput(BaseModel):
    content: str = Field(min_length=1)
    platform: str
    content_type: str
    marketing_objective: str
    target_audience: str
    brand_context: str


class ContentCalendarOptimizerInput(BaseModel):
    duration_days: int = Field(ge=1, le=90)
    marketing_objective: str
    target_audience: str
    brand_context: str
    content_items: list[CalendarPost] = Field(min_length=1)


# ==================================================
# 1. CONTENT CALENDAR TOOL
# ==================================================

@tool(args_schema=ContentCalendarInput)
def content_calendar_tool(
    duration_days: int,
    target_audience: str,
    content_items: list[ContentCalendarItemInput],
) -> dict:
    """
    Validate and structure a marketing content calendar
    created by the Marketing Agent.

    Use this tool when you have already generated a content
    calendar and need to verify its structure and scheduling
    before presenting it to the user.

    The tool checks that:
    - Every content item contains the required information.
    - Each scheduled day falls within the specified calendar duration.
    - The content items follow the expected data structure.

    Args:
        duration_days: Total duration of the content calendar
            in days, between 1 and 90.
        target_audience: Description of the audience targeted
            by the content strategy.
        content_items: List of prepared content posts, including
            their scheduled day, platform, content type, topic,
            caption, hashtags, and call to action.

    Returns:
        A dictionary containing the validation status,
        calendar duration, target audience, total number
        of posts, and validated content items.

    Note:
        This tool does not generate content ideas or captions.
        The Marketing Agent is responsible for creating the
        content before calling this tool.
    """

    validated_items = []

    for item in content_items:
        if item.day > duration_days:
            return {
                "success": False,
                "error": (
                    f"Day {item.day} exceeds "
                    f"the calendar duration of {duration_days} days."
                ),
            }

        validated_items.append(item.model_dump())

    return {
        "success": True,
        "duration_days": duration_days,
        "target_audience": target_audience.strip(),
        "total_posts": len(validated_items),
        "content_items": validated_items,
    }


# ==================================================
# 2. AD COPY FORMATTER TOOL
# ==================================================

@tool(args_schema=AdCopyFormatterInput)
def ad_copy_formatter_tool(
    campaign_name: str,
    variants: list[AdCopyVariant],
) -> dict:
    """
    Validate and organize advertising copy variants
    prepared by the Marketing Agent.

    Use this tool when multiple advertising copy variations
    have been created and need to be structured into a
    consistent format for review and comparison.

    The tool organizes each advertising variation by:
    - Target advertising platform.
    - Headline.
    - Primary advertising text.
    - Optional description.
    - Call to action.

    Args:
        campaign_name: Name of the marketing campaign
            associated with the advertising copies.
        variants: List of advertising copy variations.
            Each variant must include its platform, headline,
            primary text, and call to action.

    Returns:
        A dictionary containing the campaign name,
        total number of advertising variations, and
        the formatted advertising copies.

    Note:
        This tool does not write, rewrite, or optimize
        advertising copy. The Marketing Agent generates
        the actual copy before passing it to this tool.
    """

    formatted_variants = []

    for variant in variants:
        formatted_variants.append({
            "platform": variant.platform.strip(),
            "headline": variant.headline.strip(),
            "primary_text": variant.primary_text.strip(),
            "description": (
                variant.description.strip()
                if variant.description
                else None
            ),
            "call_to_action": variant.call_to_action.strip(),
        })

    return {
        "success": True,
        "campaign_name": campaign_name.strip(),
        "total_variants": len(formatted_variants),
        "variants": formatted_variants,
    }


# ==================================================
# 3. CAMPAIGN BRIEF TOOL
# ==================================================

@tool(args_schema=CampaignBriefInput)
def campaign_brief_tool(
    campaign_name: str,
    campaign_objective: str,
    target_audience: str,
    key_message: str,
    marketing_channels: list[str],
    campaign_phases: list[str],
    call_to_action: str,
    success_metrics: list[str],
) -> dict:
    """
    Validate and structure a marketing campaign brief
    prepared by the Marketing Agent.

    Use this tool when a campaign strategy has been developed
    and its essential planning information needs to be
    organized into a standardized campaign brief.

    The tool structures the campaign information into:
    - Campaign name and objective.
    - Target audience.
    - Core campaign message.
    - Selected marketing channels.
    - Campaign execution phases.
    - Primary call to action.
    - Success metrics and performance indicators.

    Args:
        campaign_name: Name identifying the campaign.
        campaign_objective: The primary business or marketing
            goal the campaign aims to achieve.
        target_audience: Description of the intended audience.
        key_message: Main message the campaign communicates.
        marketing_channels: Marketing platforms and channels
            selected for the campaign.
        campaign_phases: Ordered stages of the campaign plan.
        call_to_action: The main action expected from the audience.
        success_metrics: Metrics used to evaluate campaign success.

    Returns:
        A structured dictionary containing the complete
        campaign brief and its validation status.

    Note:
        This tool does not independently create campaign
        strategies or execute advertising campaigns.
        The Marketing Agent prepares the strategy before
        calling this tool.
    """

    return {
        "success": True,
        "campaign_name": campaign_name.strip(),
        "campaign_objective": campaign_objective.strip(),
        "target_audience": target_audience.strip(),
        "key_message": key_message.strip(),
        "marketing_channels": [
            channel.strip() for channel in marketing_channels
        ],
        "campaign_phases": [
            phase.strip() for phase in campaign_phases
        ],
        "call_to_action": call_to_action.strip(),
        "success_metrics": [
            metric.strip() for metric in success_metrics
        ],
    }


# =========================================================
# TOOL FACTORY
# =========================================================

def create_marketing_tools(
    llm: Any,
    brand_context_retriever: Callable[[str], Any],
):
    """
    Create the Hybrid Marketing Agent tools.

    Args:
        llm:
            Configured LangChain chat model supporting
            with_structured_output().

        brand_context_retriever:
            A callable connected to the shared workspace RAG.
            It receives a query and returns relevant brand context.

            The callable must already be scoped to the active
            workspace. Do not let the LLM choose workspace IDs.

    Returns:
        A list of LangChain tools for the Marketing Agent.
    """

    # =====================================================
    # TOOL : BRAND INTELLIGENCE
    # =====================================================

    @tool(args_schema=BrandIntelligenceInput)
    def brand_intelligence_tool(query: str) -> dict:
        """
        Retrieve relevant brand intelligence from the active
        company's shared workspace knowledge base.

        Use this tool before generating marketing strategies,
        social media content, advertising copy, or campaigns
        whenever company-specific information is required.

        It retrieves relevant information about brand identity,
        products, services, target audiences, brand voice,
        positioning, unique value propositions, and brand guidelines.

        Do not invent missing company information.
        Identify information gaps when the retrieved context
        does not contain enough evidence.

        Returns:
            Relevant brand context and available source information.

        This tool retrieves existing workspace knowledge.
        It does not create or modify brand guidelines.
        """
        try:
            result = brand_context_retriever(query)
        except Exception as e:
            return {
                "success": False,
                "error": f"Failed to retrieve brand context: {e}",
                "brand_context": "",
                "sources": [],
            }

        if result is None:
            context = ""
            sources = []
        elif isinstance(result, dict):
            raw_context = result.get("context", result.get("answer", ""))
            context = "" if raw_context is None else str(raw_context).strip()
            sources = result.get("sources", []) or []
        else:
            context = str(result).strip()
            sources = []

        if not context:
            return {
                "success": False,
                "error": "No relevant brand information was retrieved.",
                "brand_context": "",
                "sources": sources,
            }

        return {
            "success": True,
            "brand_context": context,
            "sources": sources,
        }

    # =====================================================
    # TOOL : CONTENT GENERATION
    # =====================================================

    @tool(args_schema=ContentGenerationInput)
    def content_generation_tool(
        platform: str,
        content_type: str,
        marketing_objective: str,
        target_audience: str,
        product_details: str,
        brand_context: str,
        tone_of_voice: str = "Follow the brand voice provided in the brand context.",
        additional_instructions: str = "",
    ) -> dict:
        """
        Generate specialized, platform-specific marketing content
        using an LLM and dedicated content generation instructions.

        Use this tool when the user requests actual marketing
        content such as social media posts, Reels scripts,
        TikTok scripts, LinkedIn posts, advertising copy,
        or content ideas.

        The tool adapts the generated content to the platform,
        content format, marketing objective, target audience,
        product details, and brand voice.

        It applies specialized writing principles including
        compelling hooks, clear messaging, relevant calls to action,
        and platform-appropriate content structure.

        Never invent product features or unsupported company claims.

        Returns:
            Structured marketing content with its relevant components.

        This tool creates content; it does not publish it
        to external social media platforms.
        """

        prompt = CONTENT_GENERATION_PROMPT.format(
            brand_context=brand_context,
            platform=platform,
            content_type=content_type,
            marketing_objective=marketing_objective,
            target_audience=target_audience,
            product_details=product_details,
            tone_of_voice=tone_of_voice,
            additional_instructions=additional_instructions,
        )

        try:
            structured_llm = llm.with_structured_output(
                GeneratedContentOutput
            )
            result = structured_llm.invoke(prompt)
            if result is None:
                return {
                    "success": False,
                    "error": "Structured content generation returned no output.",
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"Content generation failed: {e}",
            }

        return {
            "success": True,
            "content": result.model_dump() if isinstance(result, BaseModel) else result,
        }

    # =====================================================
    # TOOL : CONTENT QUALITY REVIEWER
    # =====================================================

    @tool(args_schema=ContentQualityReviewInput)
    def content_quality_reviewer_tool(
        content: str,
        platform: str,
        content_type: str,
        marketing_objective: str,
        target_audience: str,
        brand_context: str,
    ) -> dict:
        """
        Evaluate marketing content using a specialized
        quality assessment framework.

        Use this tool after content generation and before
        presenting important marketing deliverables.

        It evaluates brand consistency, audience relevance,
        objective alignment, hook effectiveness, clarity,
        CTA quality, platform suitability, and factual accuracy.

        The reviewer identifies specific weaknesses,
        unsupported claims, and actionable improvements.

        Returns:
            Criterion-level scores, an overall editorial score,
            detected issues, recommendations, and a review decision.

        Scores are editorial assessments, not guaranteed
        predictions of marketing performance.
        """

        prompt = CONTENT_REVIEW_PROMPT.format(
            brand_context=brand_context,
            content=content,
            platform=platform,
            content_type=content_type,
            marketing_objective=marketing_objective,
            target_audience=target_audience,
        )

        try:
            structured_llm = llm.with_structured_output(
                ContentReviewOutput
            )
            result = structured_llm.invoke(prompt)
            if result is None:
                return {
                    "success": False,
                    "error": "Content quality review returned no output.",
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"Content quality review failed: {e}",
            }

        return {
            "success": True,
            "review": result.model_dump() if isinstance(result, BaseModel) else result,
        }

    # =====================================================
    # TOOL : CONTENT CALENDAR OPTIMIZER
    # =====================================================

    @tool(args_schema=ContentCalendarOptimizerInput)
    def content_calendar_optimizer_tool(
        duration_days: int,
        marketing_objective: str,
        target_audience: str,
        brand_context: str,
        content_items: list[CalendarPost],
    ) -> dict:
        """
        Analyze and optimize a marketing content calendar.

        Use this tool after generating a content calendar
        when the user requests a complete publishing plan.

        It evaluates content diversity, topic repetition,
        content distribution, scheduling consistency,
        audience relevance, and alignment with marketing objectives.

        The tool can suggest improvements and return an
        optimized version of the submitted calendar.

        It must preserve the requested duration and ensure
        that scheduled days remain within the calendar period.

        Returns:
            An optimized calendar, distribution analysis,
            detected issues, and improvement recommendations.

        This tool does not use real publishing performance
        data and cannot guarantee engagement or sales results.
        """

        items_data = [
            item.model_dump()
            if isinstance(item, BaseModel)
            else item
            for item in content_items
        ]

        prompt = CALENDAR_OPTIMIZATION_PROMPT.format(
            brand_context=brand_context,
            duration_days=duration_days,
            marketing_objective=marketing_objective,
            target_audience=target_audience,
            content_items=json.dumps(items_data, ensure_ascii=False, indent=2),
        )

        try:
            structured_llm = llm.with_structured_output(
                CalendarOptimizationOutput
            )
            result = structured_llm.invoke(prompt)
            if result is None:
                return {
                    "success": False,
                    "error": "Calendar optimization returned no output.",
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"Calendar optimization failed: {e}",
            }

        # Validate that the returned calendar respects the duration.
        for post in result.optimized_calendar:
            if post.day > duration_days:
                return {
                    "success": False,
                    "error": (
                        f"Optimized calendar contains day {post.day}, "
                        f"which exceeds the duration of {duration_days} days."
                    ),
                }

        return {
            "success": True,
            "optimization": result.model_dump() if isinstance(result, BaseModel) else result,
        }

    # =====================================================
    # REGISTER NEW HYBRID MARKETING TOOLS
    # =====================================================

    return [
        brand_intelligence_tool,
        content_generation_tool,
        content_quality_reviewer_tool,
        content_calendar_optimizer_tool,
    ]


# ==================================================
# REGISTER MARKETING TOOLS
# ==================================================

marketing_tools = [
    content_calendar_tool,
    ad_copy_formatter_tool,
    campaign_brief_tool,
]
