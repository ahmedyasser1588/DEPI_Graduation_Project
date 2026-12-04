export type DeliverableType =
  | 'MARKETING_PLAN'
  | 'SALES_SCRIPT'
  | 'FINANCIAL_MODEL'
  | 'PITCH_DECK'
  | 'MARKET_RESEARCH'
  | 'GENERAL_DOCUMENT';

export type DeliverableStatus =
  | 'DRAFT'
  | 'NEEDS_WORK'
  | 'APPROVED'
  | 'SYNCED_TO_INTEGRATION';

export interface Deliverable {
  id: string;
  workspace_id: string;
  hired_agent_id: string;
  conversation_id: string;
  tracking_code: string;
  title: string;
  deliverable_type: DeliverableType;
  summary: string;
  content_markdown: string;
  structured_data?: Record<string, any>;
  status: DeliverableStatus;
  user_feedback?: string;
  synced_integration?: string;
  synced_external_url?: string;
  created_at?: string;
  updated_at?: string;
}
