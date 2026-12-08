import { Deliverable } from './deliverable.model';
import { ApprovalResponse } from './approval.model';

export type MessageSender = 'user' | 'agent' | 'system';

export interface ConversationUpdateRequest {
  title?: string;
  is_pinned?: boolean;
}

export interface Conversation {
  id: string;
  workspace_id: string;
  hired_agent_id: string;
  title: string;
  is_pinned: boolean;
  created_at?: string;
  updated_at?: string;
  agent_name?: string;
  agent_avatar?: string;
}

export interface ChatSentimentAnalysis {
  sentiment?: string;
  confidence?: number;
  reason?: string;
}

export interface ChatMarketplaceUpsell {
  recommended_agent_id?: string;
  agent_id?: string;
  catalog_id?: string;
  agent_name?: string;
  specialist_role?: string;
  title?: string;
  monthly_price?: number;
  reason?: string;
  already_hired?: boolean;
}

export interface ChatSource {
  title: string;
  url?: string | null;
  kind?: 'web_search' | 'rag_web' | 'rag_file' | 'rag_global' | string;
  document_id?: string | null;
  catalog_id?: string | null;
  snippet?: string;
}

export interface ChatMessageMetadata {
  sentiment_analysis?: ChatSentimentAnalysis;
  pending_approval?: ApprovalResponse | any;
  marketplace_upsell?: ChatMarketplaceUpsell;
  marketplace_upsells?: ChatMarketplaceUpsell[];
  sources?: ChatSource[];
  follow_up_suggestions?: string[];
  [key: string]: any;
}

export interface ChatMessage {
  id?: string;
  workspace_id?: string;
  conversation_id: string;
  sender: MessageSender;
  sender_name: string;
  content: string;
  thought_process?: string;
  deliverable_ids?: string[];
  deliverables?: Deliverable[];
  metadata?: ChatMessageMetadata;
  created_at?: string;
  is_streaming?: boolean;
  live_status?: string;
}

export interface SendMessageRequest {
  content: string;
}

export interface ChatTurnResponse {
  conversation_id?: string;
  conversation_title?: string | null;
  user_message?: ChatMessage;
  assistant_message?: ChatMessage;
  agent_message?: ChatMessage;
  deliverable?: Deliverable | null;
  deliverables?: Deliverable[];
  pending_approval?: ApprovalResponse;
  marketplace_upsell?: ChatMarketplaceUpsell;
  marketplace_upsells?: ChatMarketplaceUpsell[];
  sources?: ChatSource[];
  follow_up_suggestions?: string[];
}
