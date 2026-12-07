import { User, UserRole } from './user.model';
import { AgentCatalogItem } from './agent.model';

export interface AdminOverview {
  total_users: number;
  active_users: number;
  blocked_users: number;
  total_workspaces: number;
  total_agents_hired: number;
  total_conversations: number;
  total_deliverables: number;
  pending_approvals: number;
  monthly_recurring_revenue: number;
  total_page_views: number;
  unique_visitors: number;
  auth_events_24h: number;
  blocked_logins_24h: number;
  recent_signups?: any[];
  [key: string]: any;
}

export interface AdminAgentCatalogItem extends AgentCatalogItem {
  hired_count?: number;
  rag_docs_count?: number;
  global_rag_count?: number;
  global_rag_files?: AdminAgentRagDoc[];
}

export interface AdminAgentRagDoc {
  id: string;
  catalog_id?: string;
  filename: string;
  file_size_bytes?: number;
  size_bytes?: number;
  mime_type?: string;
  chunks_count?: number;
  created_at?: string;
}

export interface AdminAgentCrawlResponse {
  status: string;
  catalog_id: string;
  agent_name: string;
  url: string;
  pages_crawled: number;
  total_chunks: number;
  created_docs: AdminAgentRagDoc[];
  errors?: string[];
}

export interface AdminUser extends User {
  workspaces_count?: number;
}

export interface AdminCreateUserRequest {
  email: string;
  password: string;
  full_name: string;
  role: UserRole;
}

export type AuthLogEventType =
  | 'SIGN_IN'
  | 'REGISTER'
  | 'GOOGLE_AUTH'
  | 'BLOCKED_LOGIN'
  | 'SIGN_OUT';

export interface AdminAuthLog {
  id: string;
  user_id?: string;
  email: string;
  event_type: AuthLogEventType;
  status: 'SUCCESS' | 'BLOCKED';
  ip_address?: string;
  detail?: string;
  created_at: string;
}

export interface AdminPageTraffic {
  route: string;
  label: string;
  visits_count: number;
  unique_visitors: number;
  last_visited_at: string;
}

export interface AdminAuditLog {
  id: string;
  actor_email?: string;
  action: string;
  target?: string;
  detail?: string;
  created_at: string;
}

export interface AdminLogsResponse {
  auth_logs: AdminAuthLog[];
  page_traffic: AdminPageTraffic[];
  audit_logs: AdminAuditLog[];
}

export interface PlatformControls {
  maintenance_mode: boolean;
  maintenance_message: string;
  allow_public_signup: boolean;
  allow_agent_hiring: boolean;
  strict_hitl_enforcement: boolean;
  default_seat_price_usd: number;
  max_vault_storage_mb: number;
  announcement_enabled: boolean;
  announcement_message: string;
}

export interface PlatformSettings {
  llm_provider?: string;
  default_model_name?: string;
  embedding_model?: string;
  temperature?: number;
  master_api_key_masked?: string;
  rotated_at?: string;
  [key: string]: any;
}

export interface RotateKeyResponse {
  master_api_key: string;
  master_api_key_masked: string;
  rotated_at: string;
}
