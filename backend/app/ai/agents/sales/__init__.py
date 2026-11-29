"""
Sales Agent (Karim) - Deal Closer
---------------------------------
Responsible for conversion funnels, outbound sequences, discovery scripts,
lead qualification (BANT), and objection handling playbooks.
"""

from app.ai.agents.sales.agent import run_sales_agent, sales_node
from app.ai.agents.sales.config import sales_config, SalesAgentConfig
from app.ai.agents.sales.prompts import SALES_SYSTEM_PROMPT
from app.ai.agents.sales.tools import SALES_TOOLS
from app.ai.agents.sales.schemas import (
    SalesAgentResponse,
    SalesPlaybookDeliverable,
    LeadScoringInput,
    SalesROIInput,
    DiscountImpactInput,
    ObjectionItem,
    EmailCadenceStep,
    BANTQualification,
)

__all__ = [
    "run_sales_agent",
    "sales_node",
    "sales_config",
    "SalesAgentConfig",
    "SALES_SYSTEM_PROMPT",
    "SALES_TOOLS",
    "SalesAgentResponse",
    "SalesPlaybookDeliverable",
    "LeadScoringInput",
    "SalesROIInput",
    "DiscountImpactInput",
    "ObjectionItem",
    "EmailCadenceStep",
    "BANTQualification",
]
