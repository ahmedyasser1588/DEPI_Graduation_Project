"""Structured research contracts; observed evidence and hypotheses remain separate."""
from typing import Literal
from pydantic import BaseModel, Field, model_validator

Topic = Literal['market', 'competitors', 'customers', 'pain_points', 'opportunities', 'market_sizing']

class ResearchPlan(BaseModel):
    mode: Literal['research', 'clarify', 'chat'] = 'research'
    title: str = Field(min_length=1, max_length=180)
    queries: list[str] = Field(default_factory=list, max_length=8)
    clarification: str = ''

class EvidenceSource(BaseModel):
    id: str
    title: str
    url: str | None = None
    excerpt: str
    domain: str
    captured_at: str
    origin: Literal['web_snippet', 'workspace_rag']

class EvidenceLink(BaseModel):
    source_id: str
    quote: str = Field(min_length=10, max_length=240)

class ResearchFinding(BaseModel):
    id: str = ''
    topic: Topic
    claim: str = Field(min_length=1, max_length=1000)
    kind: Literal['observation', 'estimate', 'hypothesis']
    evidence: list[EvidenceLink] = Field(default_factory=list, max_length=4)
    method: str = ''

class ValidationExperiment(BaseModel):
    hypothesis: str
    method: str
    success_criterion: str
    sample: str

class ResearchDraft(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    findings: list[ResearchFinding] = Field(default_factory=list, max_length=20)
    experiments: list[ValidationExperiment] = Field(default_factory=list, max_length=6)
    unknowns: list[str] = Field(default_factory=list, max_length=12)

class ReviewItem(BaseModel):
    finding_id: str
    supported: bool
    reason: str = ''

class ReviewResult(BaseModel):
    assessments: list[ReviewItem] = Field(default_factory=list)

class ReviewedFinding(ResearchFinding):
    status: Literal['source_supported', 'estimate', 'hypothesis', 'unverified']
    review_note: str = ''

class MarketAssumptions(BaseModel):
    total_eligible_customers: int = Field(ge=0)
    annual_revenue_per_customer: float = Field(ge=0, allow_inf_nan=False)
    serviceable_share: float = Field(ge=0, le=1)
    obtainable_share_of_sam: float = Field(ge=0, le=1)
    currency: str = Field(min_length=3, max_length=3, pattern=r'^[A-Z]{3}$')
    basis: Literal['user_provided', 'illustrative']
    rationale: str = Field(min_length=1)

class MarketSizing(BaseModel):
    tam: float
    sam: float
    som: float
    assumptions: MarketAssumptions

class ResearchReport(BaseModel):
    title: str
    status: Literal['researched', 'limited_evidence']
    findings: list[ReviewedFinding] = Field(default_factory=list)
    sources: list[EvidenceSource] = Field(default_factory=list)
    experiments: list[ValidationExperiment] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    market_sizing: MarketSizing | None = None
