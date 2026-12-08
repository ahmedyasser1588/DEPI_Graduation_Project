"""
Marketing Configuration
Agent runtime settings (temperature, model name, max tokens).
"""
# TODO: Define marketing agent 
# libraries
from typing import List
from pydantic import BaseModel, Field

# ==========================================
# 1. LLM CONFIGURATION
# ==========================================


class LLMConfig(BaseModel):
    primary_provider: str = Field("google")
    primary_model: str = "gemini-flash-lite-latest"

    feedback_provider: str = Field("groq")
    feedback_model: str = "openai/gpt-oss-120b"

    temperature: float = Field(0.4, ge=0, le=1)

    max_tokens: int = Field(
        default=4096,
        ge=512,
        le=8192
    )

    request_timeout: int = 60

# ==========================================
# 2. RAG CONFIGURATION
# ==========================================


class RAGConfig(BaseModel):
    top_k: int = Field(default=4, ge=1, le=20)
    search_strategy: str = Field(default="hybrid")

    enable_reranking: bool = True

    score_threshold: float = Field(
        default=0.65,
        ge=0.0,
        le=1.0
    )
    fallback_context: str = Field(
        default=(
            """
                RAG CONTEXT FALLBACK INSTRUCTIONS

    The knowledge base did not provide sufficient relevant information
    to answer the client's request accurately.

    Follow these instructions ONLY for information that is missing
    or cannot be verified from the retrieved context.

    1. DO NOT FABRICATE INFORMATION
    - Never invent company-specific facts, brand details, products,
    services, prices, target audiences, competitors, or business data.
    - Do not present assumptions as verified information.
    - Do not fill knowledge gaps with fictional details.

    2. IDENTIFY WHAT IS MISSING
    - Determine exactly which information is unavailable.
    - Distinguish between information that was found, information
    that was partially found, and information that is completely missing.
    - Do not ask the client for information that is already available
    in the retrieved context or conversation.

    3. ASK THE CLIENT FOR THE MISSING INFORMATION
    - If the missing information is essential to fulfill the request,
    ask the client specific and clear questions.
    - Ask only for the information needed for the current task.
    - Avoid overwhelming the client with unnecessary questions.
    - Briefly explain why the missing information is important when useful.
    - Do not proceed with a company-specific recommendation that depends
    on unverified information.

    4. PROVIDE PARTIAL VALUE WHEN POSSIBLE
    - If some parts of the request can be answered using available context,
    answer those parts without waiting unnecessarily.
    - If the request can be addressed using general marketing knowledge,
    provide useful general guidance while clearly identifying it as
    general advice, not verified information about the client's business.
    - If reasonable assumptions are necessary, explicitly label them
    and ask the client to confirm them before relying on them.

    5. HANDLE PARTIAL RETRIEVAL
    - Do not treat partially missing information as a complete absence
    of context.
    - Use all relevant retrieved information.
    - Ask only about the specific gaps that prevent an accurate answer.

    IMPORTANT:
    Your priority in this situation is to resolve missing information
    through clarification rather than guessing.

    Do not repeatedly ask questions that the client has already answered.
    Once the client provides the missing information, use it to continue
    fulfilling the original request
            """
        )
    )

# ===============================
# 3. MARKETING CAMPAIGN CONFIGURATION
# ==========================================

class MarketingCampaignPresets(BaseModel):

    default_sprint_days: int = Field(
        default=30,
        ge=1,
        le=90
    )

    supported_platforms: List[str] = Field(
        default_factory=lambda: [
            "LinkedIn",
            "X",
            "Instagram",
            "Facebook",
            "TikTok"
        ]
    )
    copywriting_frameworks: List[str] = Field(
        default_factory=lambda: [
            "AIDA",
            "PAS",
            "BAB"
        ]
    )
    max_hashtags_per_post: int = Field(
        default=4,
        ge=0,
        le=15
    )

# ==========================================
# 4. DELIVERABLE CONFIGURATION
# ==========================================

class DeliverableConfig(BaseModel):

    tracking_code_prefix: str = "MKTG"

    default_status: str = "draft"

    auto_detect_deliverables: bool = True

    trigger_keywords: List[str] = Field(
    default_factory=lambda: [
        # Strategy
        "خطة تسويقية",
        "استراتيجية تسويقية",
        "marketing strategy",
        "marketing plan",
        "go-to-market",
        "GTM",

        # Content Calendar
        "جدول محتوى",
        "تقويم محتوى",
        "خطة محتوى",
        "content calendar",
        "content plan",

        # Campaign
        "حملة تسويقية",
        "حملة إعلانية",
        "marketing campaign",
        "ad campaign",

        # Copywriting
        "اكتب إعلان",
        "اكتب بوست",
        "كتابة محتوى",
        "ad copy",
        "social media post",
        "copywriting"
    ]
)

# ==========================================
# 5. MAIN AGENT CONFIGURATION
# ==========================================

class MarketingAgentConfig(BaseModel):

    agent_name: str = "Nora"

    agent_title: str = "Growth Marketing Specialist"

    agent_category: str = "marketing_specialist"

    agent_version: str = "1.0.0"

    llm: LLMConfig = Field(
        default_factory=LLMConfig
    )

    rag: RAGConfig = Field(
        default_factory=RAGConfig
    )

    campaigns: MarketingCampaignPresets = Field(
        default_factory=MarketingCampaignPresets
    )

    deliverables: DeliverableConfig = Field(
        default_factory=DeliverableConfig
    )

    enable_web_search: bool = True

    enable_strict_brand_grounding: bool = True


# ==========================================
# 6. CONFIG INSTANCE
# ==========================================

marketing_config = MarketingAgentConfig()




