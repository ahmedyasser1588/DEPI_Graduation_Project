import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, of, delay, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { Conversation, ChatMessage, Deliverable, HiredAgent } from '../../models';
import { DeliverableService } from './deliverable.service';
import { AdminService } from './admin.service';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class ChatService {
  private readonly baseUrl = `${environment.apiBaseUrl}/chats`;

  private conversationsSignal = signal<Conversation[]>([
    {
      id: 'conv_alex_general',
      workspace_id: '67493a1f9e2b1a001c234567',
      hired_agent_id: 'hired_alex_core',
      title: 'Company Strategy & Mission Roadmap',
      is_pinned: true,
      agent_name: 'Alex',
      agent_avatar: 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150&auto=format&fit=crop&q=80',
      created_at: new Date().toISOString()
    }
  ]);

  private activeConversationIdSignal = signal<string>('conv_alex_general');

  private messagesSignal = signal<Record<string, ChatMessage[]>>({
    conv_alex_general: [
      {
        id: 'msg_1',
        conversation_id: 'conv_alex_general',
        sender: 'AGENT',
        sender_name: 'Alex',
        content:
          "Welcome to Mowuzzuf.ai! I'm Alex, your AI Cofounder. I maintain your brand memory, coordinate our team, and help guide strategic decisions. What milestone should we tackle today?",
        thought_process: 'Loaded workspace brand guidelines from ChromaDB collection: workspace_67493a1f9e2b1a001c234567.',
        created_at: new Date(Date.now() - 3600000).toISOString()
      }
    ]
  });

  readonly conversations = computed(() => this.conversationsSignal());
  readonly activeConversationId = computed(() => this.activeConversationIdSignal());
  readonly activeMessages = computed(() => {
    const id = this.activeConversationIdSignal();
    return this.messagesSignal()[id] || [];
  });

  constructor(
    private http: HttpClient,
    private deliverableService: DeliverableService
  ) {}

  selectConversation(conversationId: string): void {
    this.activeConversationIdSignal.set(conversationId);
  }

  getOrCreateConversationForAgent(agent: HiredAgent): Conversation {
    const existing = this.conversationsSignal().find(c => c.hired_agent_id === agent.id);
    if (existing) {
      this.activeConversationIdSignal.set(existing.id);
      return existing;
    }

    const newConv: Conversation = {
      id: `conv_${agent.id}_${Date.now()}`,
      workspace_id: agent.workspace_id,
      hired_agent_id: agent.id,
      title: `Workspace Channel (#dm-${agent.name.toLowerCase()})`,
      is_pinned: false,
      agent_name: agent.name,
      agent_avatar: agent.avatar_url,
      created_at: new Date().toISOString()
    };

    this.conversationsSignal.update(list => [newConv, ...list]);
    this.activeConversationIdSignal.set(newConv.id);

    const welcomeMsg: ChatMessage = {
      id: `msg_welcome_${Date.now()}`,
      conversation_id: newConv.id,
      sender: 'AGENT',
      sender_name: agent.name,
      content: `Hello! I'm ${agent.name}, your ${agent.title}. I've synchronized with your brand context. How can I assist you right now?`,
      thought_process: `Initializing dedicated workspace channel #dm-${agent.name.toLowerCase()}. Scoping RAG retriever to brand memory.`,
      created_at: new Date().toISOString()
    };

    this.messagesSignal.update(map => ({
      ...map,
      [newConv.id]: [welcomeMsg]
    }));

    return newConv;
  }

  private readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);

  sendMessage(content: string, hiredAgent?: HiredAgent): Observable<ChatMessage> {
    const convId = this.activeConversationIdSignal();
    const senderName = this.authService.currentUser()?.full_name || 'Founder';
    const userEmail = this.authService.currentUser()?.email || '';

    if (hiredAgent && userEmail) {
      this.adminService.recordAgentUsage(hiredAgent.catalog_id, userEmail, 'CHAT');
    }

    const userMsg: ChatMessage = {
      id: `usr_${Date.now()}`,
      conversation_id: convId,
      sender: 'USER',
      sender_name: senderName,
      content,
      created_at: new Date().toISOString()
    };

    this.messagesSignal.update(map => ({
      ...map,
      [convId]: [...(map[convId] || []), userMsg]
    }));

    const agentName = hiredAgent ? hiredAgent.name : 'AI Employee';
    const ragCount = hiredAgent ? this.adminService.getRagFilesForAgent(hiredAgent.catalog_id).length : 0;
    const responsePayload = this.generateAgentTurn(content, agentName, hiredAgent?.category, convId, ragCount);

    return of(responsePayload).pipe(
      delay(1200),
      tap(agentReply => {
        this.messagesSignal.update(map => ({
          ...map,
          [convId]: [...(map[convId] || []), agentReply]
        }));
      })
    );
  }

  private generateAgentTurn(
    prompt: string,
    agentName: string,
    category?: string,
    convId: string = '',
    ragCount: number = 0
  ): ChatMessage {
    const ragNote = ragCount > 0 ? ` (${ragCount} Admin RAG document(s) active)` : '';
    const lowerPrompt = prompt.toLowerCase();
    let replyText = `I have analyzed your request regarding "${prompt}". Here is my comprehensive assessment based on your brand positioning.`;
    let thoughtProcess = `Retrieved top-4 context chunks from ChromaDB${ragNote}. Reranked with Cross-Encoder. Applying custom instructions.`;
    let createdDeliverable: Deliverable | undefined;

    if (
      lowerPrompt.includes('plan') ||
      lowerPrompt.includes('sprint') ||
      lowerPrompt.includes('model') ||
      lowerPrompt.includes('script') ||
      lowerPrompt.includes('deck') ||
      lowerPrompt.includes('growth') ||
      lowerPrompt.includes('strategy')
    ) {
      createdDeliverable = this.deliverableService.createMockDeliverable(agentName, category, convId, prompt);
      replyText = `I have synthesized the strategic details and generated deliverable **[${createdDeliverable.tracking_code}]**: **${createdDeliverable.title}**.\n\nPlease review the structured plan in the interactive deliverable card below. You can directly request modifications, approve it, or sync it directly to Notion!`;
    }

    return {
      id: `agent_${Date.now()}`,
      conversation_id: convId,
      sender: 'AGENT',
      sender_name: agentName,
      content: replyText,
      thought_process: thoughtProcess,
      deliverable_ids: createdDeliverable ? [createdDeliverable.id] : [],
      deliverables: createdDeliverable ? [createdDeliverable] : [],
      created_at: new Date().toISOString()
    };
  }
}
