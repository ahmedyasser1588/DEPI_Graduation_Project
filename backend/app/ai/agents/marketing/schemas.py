"""
Marketing Schemas
Pydantic schemas for marketing deliverables and structured outputs.
"""
# TODO: Define marketing deliverable output schemas

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

class MarketingBaseSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------
# 1. GTM Strategy Schema
# --------------------------------------------------

class GTMStrategyData(MarketingBaseSchema):
    task_type: Literal["gtm_strategy"] = "gtm_strategy"

    product_name: str
    target_market: str
    target_audience: str
    value_proposition: str
    positioning: str
    marketing_channels: list[str]
    launch_phases: list[str]
    success_metrics: list[str]



# --------------------------------------------------
# 2. Content Calendar Schema
# --------------------------------------------------

class ContentCalendarItem(MarketingBaseSchema):
    day: int = Field(ge=1, le=90)
    platform: str
    content_type: str
    topic: str
    caption: str
    hashtags: list[str] = Field(default_factory=list)
    call_to_action: str


class ContentCalendarData(MarketingBaseSchema):
    task_type: Literal["content_calendar"] = "content_calendar"

    duration_days: int = Field(default=30, ge=1, le=90)
    target_audience: str
    content_items: list[ContentCalendarItem]


# --------------------------------------------------
# 3. Campaign Plan Schema
# --------------------------------------------------

class CampaignPlanData(MarketingBaseSchema):
    task_type: Literal["campaign_plan"] = "campaign_plan"

    campaign_name: str
    campaign_objective: str
    target_audience: str
    key_message: str
    marketing_channels: list[str]
    campaign_phases: list[str]
    call_to_action: str
    success_metrics: list[str]


# --------------------------------------------------
# Marketing Structured Data
# --------------------------------------------------

MarketingStructuredData = Annotated[
    Union[
        GTMStrategyData,
        ContentCalendarData,
        CampaignPlanData,
    ],
    Field(discriminator="task_type"),
]


# --------------------------------------------------
# Final Marketing Deliverable
# --------------------------------------------------

class MarketingDeliverableDraft(MarketingBaseSchema):
    title: str
    deliverable_type: Literal["MARKETING_PLAN"] = "MARKETING_PLAN"
    summary: str
    content_markdown: str
    structured_data: MarketingStructuredData


