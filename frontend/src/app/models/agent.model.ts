export type AgentCategory =
  | 'cofounder_orchestrator'
  | 'marketing_specialist'
  | 'sales_specialist'
  | 'market_customer_researcher'
  | 'financial_analyst'
  | 'pitch_advisor';

export type AgentStatus = 'active' | 'paused' | 'terminated';

export interface AgentCatalogItem {
  id: string;
  name: string;
  title: string;
  category: AgentCategory;
  source: string;
  avatar_url: string;
  short_bio: string;
  rating: number;
  reviews_count: number;
  is_star_agent: boolean;
  is_official: boolean;
  is_enabled: boolean;
  built_by: string;
  tags: string[];
  monthly_price: number;
  capabilities: string[];
}

export interface AgentHireRequest {
  catalog_id: string;
  custom_instructions?: string;
}

export interface HiredAgentUpdateRequest {
  status?: AgentStatus;
  custom_instructions?: string;
}

export interface HiredAgent {
  id: string;
  workspace_id: string;
  catalog_id: string;
  name: string;
  title: string;
  category: AgentCategory;
  avatar_url: string;
  status: AgentStatus;
  monthly_price: number;
  custom_instructions?: string;
  created_at?: string;
}
