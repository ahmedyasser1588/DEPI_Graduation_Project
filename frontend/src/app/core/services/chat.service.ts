import { Injectable, inject, signal, computed, effect } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, of, tap, switchMap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  Conversation,
  ChatMessage,
  ChatTurnResponse,
  Deliverable,
  HiredAgent,
  ApprovalResponse,
  ChatMarketplaceUpsell
} from '../../models';
import { DeliverableService } from './deliverable.service';
import { ApprovalService } from './approval.service';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class ChatService {
  // Backend uses singular /chat prefix
  private readonly baseUrl = `${environment.apiBaseUrl}/chat`;

  private conversationsSignal = signal<Conversation[]>([]);
  private activeConversationIdSignal = signal<string>('');
  private messagesSignal = signal<Record<string, ChatMessage[]>>({});

  readonly conversations = computed(() => this.conversationsSignal());
  readonly activeConversationId = computed(() => this.activeConversationIdSignal());
  readonly activeMessages = computed(() => {
    const id = this.activeConversationIdSignal();
    return id ? (this.messagesSignal()[id] || []) : [];
  });

  private readonly authService = inject(AuthService);
  private readonly approvalService = inject(ApprovalService);

  constructor(
    private http: HttpClient,
    private deliverableService: DeliverableService
  ) {
    if (typeof window !== 'undefined') {
      effect(
        () => {
          const authed = this.authService.isAuthenticated();
          const wsId = this.authService.currentUser()?.current_active_workspace_id;
          if (authed && wsId && typeof this.http?.get === 'function') {
            this.loadConversations(wsId).subscribe({ error: () => {} });
          } else if (!authed) {
            this.conversationsSignal.set([]);
            this.activeConversationIdSignal.set('');
            this.messagesSignal.set({});
          }
        },
        { allowSignalWrites: true }
      );
    }
  }

  selectConversation(workspaceId: string, conversationId: string): void {
    this.activeConversationIdSignal.set(conversationId);
    if (workspaceId && conversationId) {
      this.loadMessages(workspaceId, conversationId).subscribe({ error: () => {} });
    }
  }

  loadConversations(workspaceId: string, hiredAgentId?: string): Observable<Conversation[]> {
    let params = new HttpParams();
    if (hiredAgentId) params = params.set('hired_agent_id', hiredAgentId);

    return this.http
      .get<Conversation[]>(`${this.baseUrl}/${workspaceId}/conversations`, { params })
      .pipe(
        tap(list => {
          const safeList = Array.isArray(list) ? list : [];
          this.conversationsSignal.set(safeList);
          const activeId = this.activeConversationIdSignal();
          if (safeList.length > 0 && (!activeId || !safeList.some(c => c.id === activeId))) {
            const firstId = safeList[0].id;
            this.activeConversationIdSignal.set(firstId);
            this.loadMessages(workspaceId, firstId).subscribe({ error: () => {} });
          }
        })
      );
  }

  createConversation(
    workspaceId: string,
    payload: { hired_agent_id: string; title?: string }
  ): Observable<Conversation> {
    return this.http
      .post<Conversation>(`${this.baseUrl}/${workspaceId}/conversations`, payload)
      .pipe(
        tap(conv => {
          this.conversationsSignal.update(list => [conv, ...list.filter(c => c.id !== conv.id)]);
          this.activeConversationIdSignal.set(conv.id);
        })
      );
  }

  loadMessages(workspaceId: string, conversationId: string): Observable<ChatMessage[]> {
    return this.http
      .get<ChatMessage[]>(
        `${this.baseUrl}/${workspaceId}/conversations/${conversationId}/messages`
      )
      .pipe(
        tap(msgs => {
          const safeMsgs = Array.isArray(msgs) ? msgs : [];
          this.messagesSignal.update(map => ({
            ...map,
            [conversationId]: safeMsgs
          }));
        })
      );
  }

  deleteConversation(workspaceId: string, conversationId: string): Observable<{ message?: string }> {
    return this.http
      .delete<{ message?: string }>(`${this.baseUrl}/${workspaceId}/conversations/${conversationId}`)
      .pipe(
        tap(() => {
          this.conversationsSignal.update(list => list.filter(c => c.id !== conversationId));
          this.messagesSignal.update(map => {
            const copy = { ...map };
            delete copy[conversationId];
            return copy;
          });
          if (this.activeConversationIdSignal() === conversationId) {
            const next = this.conversationsSignal()[0];
            this.activeConversationIdSignal.set(next?.id || '');
            if (next) {
              this.loadMessages(workspaceId, next.id).subscribe({ error: () => {} });
            }
          }
        })
      );
  }

  openChatWithAgent(agent: HiredAgent): Observable<Conversation> {
    const existing = this.conversationsSignal().find(c => c.hired_agent_id === agent.id);
    if (existing) {
      this.selectConversation(agent.workspace_id, existing.id);
      return of(existing);
    }

    return this.createConversation(agent.workspace_id, {
      hired_agent_id: agent.id,
      title: `Chat with ${agent.name}`
    }).pipe(
      switchMap(conv =>
        this.loadMessages(agent.workspace_id, conv.id).pipe(
          switchMap(() => of(conv))
        )
      )
    );
  }

  sendMessageSync(
    workspaceId: string,
    conversationId: string,
    content: string
  ): Observable<ChatTurnResponse> {
    const senderName = this.authService.currentUser()?.full_name || 'Founder';
    const optimisticUser: ChatMessage = {
      id: `usr_tmp_${Date.now()}`,
      conversation_id: conversationId,
      sender: 'user',
      sender_name: senderName,
      content,
      created_at: new Date().toISOString()
    };

    this.appendMessage(conversationId, optimisticUser);

    return this.http
      .post<ChatTurnResponse>(
        `${this.baseUrl}/${workspaceId}/conversations/${conversationId}/send`,
        { content }
      )
      .pipe(
        tap(res => {
          if (res.deliverables?.length) {
            res.deliverables.forEach(d => this.deliverableService.upsertLocalDeliverable(d));
          }
          if (res.pending_approval) {
            this.approvalService.prependApproval(res.pending_approval);
          }
          const upsells =
            res.marketplace_upsells?.length
              ? res.marketplace_upsells
              : res.agent_message.metadata?.marketplace_upsells?.length
                ? res.agent_message.metadata.marketplace_upsells
                : res.marketplace_upsell
                  ? [res.marketplace_upsell]
                  : res.agent_message.metadata?.marketplace_upsell
                    ? [res.agent_message.metadata.marketplace_upsell]
                    : undefined;
          const agentMsg: ChatMessage = {
            ...res.agent_message,
            deliverables: res.deliverables || res.agent_message.deliverables,
            metadata: {
              ...(res.agent_message.metadata || {}),
              pending_approval: res.pending_approval || res.agent_message.metadata?.pending_approval,
              marketplace_upsell:
                res.marketplace_upsell || res.agent_message.metadata?.marketplace_upsell || upsells?.[0],
              ...(upsells ? { marketplace_upsells: upsells } : {}),
              follow_up_suggestions:
                res.follow_up_suggestions || res.agent_message.metadata?.follow_up_suggestions
            }
          };
          this.appendMessage(conversationId, agentMsg);
        })
      );
  }

  async streamMessage(
    workspaceId: string,
    conversationId: string,
    content: string,
    agentName: string
  ): Promise<void> {
    const senderName = this.authService.currentUser()?.full_name || 'Founder';
    const userMsgId = `usr_${Date.now()}`;
    const agentMsgId = `agent_stream_${Date.now()}`;

    const userMsg: ChatMessage = {
      id: userMsgId,
      conversation_id: conversationId,
      sender: 'user',
      sender_name: senderName,
      content,
      created_at: new Date().toISOString()
    };

    const streamingMsg: ChatMessage = {
      id: agentMsgId,
      conversation_id: conversationId,
      sender: 'agent',
      sender_name: agentName,
      content: '',
      deliverables: [],
      metadata: {},
      created_at: new Date().toISOString(),
      is_streaming: true,
      live_status: 'Connecting to agent kernel...'
    };

    this.messagesSignal.update(map => ({
      ...map,
      [conversationId]: [...(map[conversationId] || []), userMsg, streamingMsg]
    }));

    const token = this.authService.token();
    const response = await fetch(
      `${this.baseUrl}/${workspaceId}/conversations/${conversationId}/stream`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {})
        },
        body: JSON.stringify({ content })
      }
    );

    if (!response.ok || !response.body) {
      this.patchMessage(conversationId, agentMsgId, msg => ({
        ...msg,
        is_streaming: false,
        live_status: undefined,
        content: msg.content || `Error (${response.status}): Could not stream response from server.`
      }));
      throw new Error(`Stream failed with HTTP ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() || '';

      for (const block of blocks) {
        if (!block.trim()) continue;
        this.processSseBlock(workspaceId, conversationId, agentMsgId, block);
      }
    }

    if (buffer.trim()) {
      this.processSseBlock(workspaceId, conversationId, agentMsgId, buffer);
    }

    // Ensure streaming flag cleared when stream ends
    this.patchMessage(conversationId, agentMsgId, msg => ({
      ...msg,
      is_streaming: false,
      live_status: undefined
    }));
  }

  private processSseBlock(
    _workspaceId: string,
    conversationId: string,
    agentMsgId: string,
    rawBlock: string
  ): void {
    const lines = rawBlock.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }

    const rawData = dataLines.join('\n');
    if (!rawData) return;

    let payload: any;
    try {
      payload = JSON.parse(rawData);
    } catch {
      payload = { text: rawData };
    }

    if (eventName === 'status') {
      const statusText = payload.message || payload.status || payload.text || 'Thinking...';
      this.patchMessage(conversationId, agentMsgId, msg => ({
        ...msg,
        live_status: statusText
      }));
    } else if (eventName === 'token') {
      const chunk = payload.token ?? payload.delta ?? payload.text ?? payload.content ?? '';
      if (chunk) {
        this.patchMessage(conversationId, agentMsgId, msg => ({
          ...msg,
          content: (msg.content || '') + chunk
        }));
      }
    } else if (eventName === 'deliverable') {
      const deliv = (payload.deliverable || payload) as Deliverable;
      if (deliv?.id) {
        this.deliverableService.upsertLocalDeliverable(deliv);
        this.patchMessage(conversationId, agentMsgId, msg => ({
          ...msg,
          deliverables: [...(msg.deliverables || []).filter(d => d.id !== deliv.id), deliv]
        }));
      }
    } else if (eventName === 'approval') {
      const approval = (payload.approval || payload) as ApprovalResponse;
      if (approval?.id) {
        this.approvalService.prependApproval(approval);
        this.patchMessage(conversationId, agentMsgId, msg => ({
          ...msg,
          metadata: { ...(msg.metadata || {}), pending_approval: approval }
        }));
      }
    } else if (eventName === 'upsell') {
      const upsell = (payload.upsell || payload) as ChatMarketplaceUpsell;
      this.patchMessage(conversationId, agentMsgId, msg => {
        const existing = [...(msg.metadata?.marketplace_upsells || [])];
        if (!existing.length && msg.metadata?.marketplace_upsell) {
          existing.push(msg.metadata.marketplace_upsell);
        }
        const key = (
          upsell.specialist_role ||
          upsell.agent_name ||
          upsell.recommended_agent_id ||
          upsell.agent_id ||
          ''
        )
          .toString()
          .toLowerCase();
        const alreadyPresent = existing.some(
          item =>
            (
              item.specialist_role ||
              item.agent_name ||
              item.recommended_agent_id ||
              item.agent_id ||
              ''
            )
              .toString()
              .toLowerCase() === key && key !== ''
        );
        if (!alreadyPresent) {
          existing.push(upsell);
        }
        return {
          ...msg,
          metadata: {
            ...(msg.metadata || {}),
            marketplace_upsell: msg.metadata?.marketplace_upsell || upsell,
            marketplace_upsells: existing
          }
        };
      });
    } else if (eventName === 'done') {
      const doneMeta = payload.metadata || payload.assistant_message?.metadata || {};
      const doneUpsells: ChatMarketplaceUpsell[] | undefined =
        payload.marketplace_upsells?.length
          ? payload.marketplace_upsells
          : doneMeta.marketplace_upsells?.length
            ? doneMeta.marketplace_upsells
            : undefined;
      this.patchMessage(conversationId, agentMsgId, msg => ({
        ...msg,
        id: payload.message_id || payload.id || payload.assistant_message?.id || msg.id,
        thought_process: payload.thought_process || msg.thought_process,
        content: payload.content || payload.assistant_message?.content || msg.content,
        is_streaming: false,
        live_status: undefined,
        metadata: {
          ...(msg.metadata || {}),
          ...doneMeta,
          ...(doneUpsells ? { marketplace_upsells: doneUpsells } : {}),
          ...(payload.marketplace_upsell && !msg.metadata?.marketplace_upsell
            ? { marketplace_upsell: payload.marketplace_upsell }
            : {}),
          follow_up_suggestions:
            payload.follow_up_suggestions ||
            doneMeta.follow_up_suggestions ||
            msg.metadata?.follow_up_suggestions
        }
      }));
    } else if (eventName === 'error') {
      this.patchMessage(conversationId, agentMsgId, msg => ({
        ...msg,
        is_streaming: false,
        live_status: undefined,
        content: (msg.content ? msg.content + '\n\n' : '') + (payload.detail || payload.message || 'Streaming error occurred.')
      }));
    }
  }

  private appendMessage(conversationId: string, message: ChatMessage): void {
    this.messagesSignal.update(map => ({
      ...map,
      [conversationId]: [...(map[conversationId] || []), message]
    }));
  }

  private patchMessage(
    conversationId: string,
    messageId: string,
    updater: (msg: ChatMessage) => ChatMessage
  ): void {
    this.messagesSignal.update(map => ({
      ...map,
      [conversationId]: (map[conversationId] || []).map(m =>
        m.id === messageId ? updater(m) : m
      )
    }));
  }
}
