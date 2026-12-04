import { Deliverable } from './deliverable.model';

export type MessageSender = 'USER' | 'AGENT' | 'SYSTEM';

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
  created_at?: string;
  is_streaming?: boolean;
}

export interface SendMessageRequest {
  content: string;
}
