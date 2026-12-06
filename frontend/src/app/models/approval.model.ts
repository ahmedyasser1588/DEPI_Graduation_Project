export type ApprovalStatus =
  | 'pending'
  | 'approved'
  | 'edited_and_approved'
  | 'rejected'
  | 'executed'
  | 'failed';

export type ExternalActionType =
  | 'social_media_post'
  | 'email_outreach'
  | 'whatsapp_message'
  | 'sales_call'
  | 'discount_approval'
  | 'campaign_update'
  | 'third_party_integration';

export type ApprovalDecision = 'approve' | 'edit_and_approve' | 'reject';

export interface ApprovalResponse {
  id: string;
  workspace_id: string;
  proposed_by_employee_id: string;
  proposed_by_name: string;
  action_type: ExternalActionType;
  destination_platform: string;
  proposed_payload: Record<string, any>;
  justification_reason?: string;
  context_summary?: string;
  status: ApprovalStatus;
  founder_modified_payload?: Record<string, any> | null;
  founder_feedback?: string | null;
  reviewed_at?: string | null;
  executed_at?: string | null;
  execution_result?: Record<string, any> | null;
  created_at: string;
}

export interface ApprovalReviewRequest {
  decision: ApprovalDecision;
  modified_payload?: Record<string, any>;
  feedback?: string;
}
