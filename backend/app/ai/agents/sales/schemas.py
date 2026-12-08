"""
Sales Schemas
-------------
Pydantic schemas and structured data contracts for Karim (Sales Specialist):
- Objection handling models
- Cold outreach cadence sequences
- BANT / MEDDIC lead qualification models
- Official Sales Playbook deliverable structure
- Standard sales response payload
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from app.ai.schemas.common import DeliverableDraft
from app.enums.deliverable_type import DeliverableType


class ObjectionItem(BaseModel):
    """Structured objection and counter-script."""
    objection: str = Field(..., description="The exact customer objection (e.g., 'Your price is too high')")
    root_cause: str = Field(..., description="Underlying psychological or business fear (e.g., risk aversion, lack of ROI clarity)")
    response_script: str = Field(..., description="Verbatim script the founder should use to answer this objection")
    follow_up_question: str = Field(..., description="Open-ended question to regain control of the conversation")


class EmailCadenceStep(BaseModel):
    """Single step in an automated or manual outreach cadence."""
    step_number: int = Field(..., description="Order of message in the cadence (1, 2, 3...)")
    timing: str = Field(..., description="When to send relative to previous step (e.g., 'Day 1', 'Day 4', 'Day 8')")
    channel: str = Field(default="Email", description="Outreach medium: Email, LinkedIn InMail, or Phone Script")
    subject_line: Optional[str] = Field(None, description="Email subject line crafted for high open rates")
    body: str = Field(..., description="Word-for-word message body with personalized placeholders like {{first_name}}")
    goal: str = Field(..., description="Objective of this touchpoint (e.g., 'Spark curiosity', 'Share case study', 'Break-up')")


class BANTQualification(BaseModel):
    """BANT (Budget, Authority, Need, Timeline) qualification framework questions."""
    budget_questions: List[str] = Field(..., description="Questions to gauge financial readiness and ROI expectations")
    authority_questions: List[str] = Field(..., description="Questions to uncover the decision maker and approval hierarchy")
    need_questions: List[str] = Field(..., description="Questions to uncover core pain points and business impact")
    timeline_questions: List[str] = Field(..., description="Questions to establish urgency and purchase target date")


# ==============================================================================
# Tool Input Schemas
# ==============================================================================

class LeadScoringInput(BaseModel):
    """Input payload for BANT lead qualification tool."""
    has_budget: bool = Field(..., description="Whether the prospect has confirmed or implied budget to afford the product")
    is_decision_maker: bool = Field(..., description="Whether the contact has purchasing authority or requires further approvals")
    pain_urgency: str = Field(..., description="Severity of the pain point: 'high', 'medium', or 'low'")
    timeline_days: int = Field(..., description="Expected purchase or deployment timeline in days (e.g., 14, 30, 90)")


class SalesROIInput(BaseModel):
    """Input payload for sales ROI calculation tool."""
    software_monthly_cost: float = Field(..., description="Monthly subscription or license cost of your product in USD or local currency")
    hours_saved_per_month: float = Field(..., description="Total employee hours saved per month by automating tasks with the software")
    hourly_labor_cost: float = Field(..., description="Average hourly wage/cost of the employees using the software")
    additional_monthly_revenue: float = Field(default=0.0, description="Any estimated new revenue directly generated per month")


class DiscountImpactInput(BaseModel):
    """Input payload for discount and margin protection tool."""
    base_monthly_price: float = Field(..., description="Standard monthly price per account/license")
    requested_discount_pct: float = Field(..., description="Percentage discount requested by the client (e.g., 25 for 25%)")
    target_annual_contract: bool = Field(default=True, description="Whether to propose an annual prepayment in exchange for discount")


class SalesPlaybookDeliverable(BaseModel):
    """
    Comprehensive Sales Playbook deliverable schema.
    Conforms to DeliverableType.SALES_PLAYBOOK.
    """
    title: str = Field(default="B2B Sales Playbook & Conversion Engine", description="Title of the sales playbook")
    target_icp: str = Field(..., description="Ideal Customer Profile summary: industry, company size, key decision maker")
    value_proposition: str = Field(..., description="Crisp one-sentence value proposition and core differentiators")
    qualification_framework: BANTQualification = Field(..., description="Structured qualification criteria and discovery questions")
    outreach_cadence: List[EmailCadenceStep] = Field(..., description="Multi-step cold outreach & follow-up sequence")
    objection_matrix: List[ObjectionItem] = Field(..., description="Top common objections and battle-tested response scripts")
    closing_tactics: List[str] = Field(..., description="Proven tactics to secure signed contracts without being pushy")
    content_markdown: str = Field(..., description="Full formatted Markdown text ready for Notion export and UI display")

    def to_deliverable_draft(self) -> DeliverableDraft:
        """Converts this playbook into a standard DeliverableDraft for database storage."""
        return DeliverableDraft(
            title=self.title,
            deliverable_type=DeliverableType.SALES_PLAYBOOK.value,
            content=self.content_markdown,
            summary=f"Sales Playbook targeting {self.target_icp} with {len(self.outreach_cadence)} outreach steps and {len(self.objection_matrix)} objection scripts.",
            metadata={
                "target_icp": self.target_icp,
                "outreach_steps_count": len(self.outreach_cadence),
                "objection_count": len(self.objection_matrix),
            }
        )


class LeadSentimentAnalysis(BaseModel):
    """Real-time sentiment and buying intent analysis of the prospect."""
    sentiment: str = Field(default="neutral", description="Detected customer sentiment: positive, curious, skeptical, price_resistant, frustrated, or ready_to_buy")
    buying_intent_score: float = Field(default=0.5, description="Buying intent probability between 0.0 (unlikely) and 1.0 (ready to purchase)")
    buying_signals: List[str] = Field(default_factory=list, description="Key detected buying signals or pain indicators")
    recommended_closing_tactic: Optional[str] = Field(None, description="Recommended closing technique based on buying temperature")


class PendingApprovalAction(BaseModel):
    """Structured pending external action requiring human founder sign-off."""
    action_type: str = Field(..., description="Action category (e.g., email_outreach, discount_approval)")
    destination_platform: str = Field(default="Gmail", description="Target channel or tool")
    payload: Dict[str, Any] = Field(..., description="Details of the proposal (recipient, subject, body, discount %)")
    justification: str = Field(..., description="Karim's commercial rationale for why the founder should approve this")
    requires_approval: bool = Field(default=True, description="Strict HITL gate flag")


class SalesAgentResponse(BaseModel):
    """Standard response model returned by Karim's execution node."""
    reply: str = Field(..., description="Conversational explanation or immediate advice for the founder")
    agent_name: str = Field(default="Karim", description="Name of the executing AI specialist")
    role: str = Field(default="Sales Specialist", description="Professional title")
    deliverable: Optional[DeliverableDraft] = Field(
        default=None,
        description="Structured sales deliverable (if a formal playbook or strategy was requested)"
    )
    follow_up_suggestions: List[str] = Field(
        default_factory=list,
        description="2-3 relevant next questions the founder can ask"
    )
    sentiment_analysis: Optional[LeadSentimentAnalysis] = Field(
        default=None,
        description="Real-time prospect sentiment and buying signal tracking"
    )
    pending_approval: Optional[PendingApprovalAction] = Field(
        default=None,
        description="Populated if Karim triggered an action gated by Human-in-the-Loop review"
    )
    marketplace_upsell: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Marketplace upsell card if prospect requested an unhired specialist capability"
    )
    marketplace_upsells: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="All Marketplace upsell cards if prospect requested multiple unhired specialist capabilities"
    )
