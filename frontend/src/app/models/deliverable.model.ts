export type DeliverableType =
  | 'marketing_plan'
  | 'social_posts'
  | 'pitch_deck'
  | 'competitor_research'
  | 'financial_model'
  | 'sales_playbook'
  | 'document';

export type DeliverableStatus =
  | 'draft'
  | 'needs_work'
  | 'approved'
  | 'synced_to_integration';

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
  content?: string;
  structured_data?: Record<string, any>;
  status: DeliverableStatus;
  user_feedback?: string;
  synced_integration?: string;
  synced_external_url?: string;
  created_at?: string;
  updated_at?: string;
}

export interface DeliverableUpdateRequest {
  status?: DeliverableStatus;
  user_feedback?: string;
  title?: string;
  content_markdown?: string;
}

export interface DeliverableSyncNotionResponse {
  synced: boolean;
  mode?: string;
  credential_source?: string;
  page_id?: string;
  url?: string;
  requires_integration_setup?: boolean;
  note?: string;
}
