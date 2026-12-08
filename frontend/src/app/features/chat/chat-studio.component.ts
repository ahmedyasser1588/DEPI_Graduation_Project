import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { ApprovalService } from '../../core/services/approval.service';
import { AuthService } from '../../core/services/auth.service';
import { ChatService } from '../../core/services/chat.service';
import { DeliverableService } from '../../core/services/deliverable.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { LayoutService } from '../../core/services/layout.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { formatLocalDateTime, formatLocalTime, parseUtcDate } from '../../shared/helper/date-utils';
import { HiredAgent } from '../../models/agent.model';
import { ApprovalResponse } from '../../models/approval.model';
import { ChatMarketplaceUpsell, ChatMessage, ChatSource, Conversation } from '../../models/chat.model';
import { environment } from '../../../environments/environment';
import { Deliverable } from '../../models/deliverable.model';
import { DeliverableCardComponent } from '../../shared/components/deliverable-card/deliverable-card.component';
import { copyTextToClipboard } from '../../shared/helper/helper';
import { MarkdownPipe } from '../../shared/pipes/markdown.pipe';

@Component({
  selector: 'app-chat-studio',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, DeliverableCardComponent, MarkdownPipe],
  templateUrl: './chat-studio.component.html',
  styleUrl: './chat-studio.component.css'
})
export class ChatStudioComponent implements OnInit {
  readonly authService = inject(AuthService);
  readonly agentService = inject(AgentService);
  readonly chatService = inject(ChatService);
  readonly approvalService = inject(ApprovalService);
  readonly deliverableService = inject(DeliverableService);
  readonly knowledgeService = inject(KnowledgeService);
  readonly workspaceService = inject(WorkspaceService);
  readonly layout = inject(LayoutService);
  private readonly notificationService = inject(NotificationService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly http = inject(HttpClient);

  draftMessage = '';
  revisionNotes = '';
  isSending = signal(false);
  showRevisionBox = signal(false);
  showDirectivesMenu = signal(false);
  reactExpanded = signal(true);
  showAttachmentPicker = signal(false);
  selectedAttachmentName = signal<string>('');
  canvasMode = signal<'document' | 'card'>('document');
  mobilePane = signal<'chat' | 'canvas'>('chat');
  mobileHistoryOpen = signal(false);
  historyScope = signal<'all' | 'agent'>('all');
  renamingConvId = signal<string | null>(null);
  renameTitleDraft = '';
  selectedDeliverableId = signal<string>('');
  actionFeedback = signal<string>('');
  previewSource = signal<{ title: string; content: string; url?: string | null; kind?: string } | null>(null);
  loadingSourcePreview = signal<boolean>(false);

  readonly workforce = this.agentService.myWorkforce;
  readonly conversations = this.chatService.conversations;
  readonly activeConversationId = this.chatService.activeConversationId;
  readonly activeMessages = this.chatService.activeMessages;
  readonly documents = this.knowledgeService.documents;
  readonly deliverables = this.deliverableService.deliverables;

  private get wsId(): string {
    return (
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id ||
      ''
    );
  }

  readonly userDisplayName = computed(
    () => this.authService.currentUser()?.full_name || 'Workspace Founder'
  );
  readonly userInitials = this.authService.userInitials;

  readonly workspaceRagNamespace = computed(() => {
    const raw = this.workspaceService.activeWorkspace()?.name || 'Workspace';
    return 'ChromaDB:' + raw.replace(/[^a-zA-Z0-9]+/g, '_');
  });

  readonly activeConversation = computed(() => {
    const id = this.chatService.activeConversationId();
    return this.conversations().find((c) => c.id === id) || this.conversations()[0] || null;
  });

  readonly activeAgent = computed<HiredAgent | null>(() => {
    const conv = this.activeConversation();
    const list = this.workforce();
    if (conv) {
      const byId = list.find((a) => a.id === conv.hired_agent_id);
      if (byId) return byId;
    }
    return list[0] || null;
  });

  readonly activeDeliverable = computed<Deliverable | null>(() => {
    const list = this.deliverables();
    const chosenId = this.selectedDeliverableId();
    if (chosenId) {
      const found = list.find((d) => d.id === chosenId);
      if (found) return found;
    }
    const agent = this.activeAgent();
    if (agent) {
      const byAgent = list.find((d) => d.hired_agent_id === agent.id);
      if (byAgent) return byAgent;
    }
    return list[0] || null;
  });

  readonly activeDirectives = computed<string[]>(() => {
    const agent = this.activeAgent();
    const role = (agent?.title || '').toLowerCase();
    if (role.includes('sales')) {
      return ['Grade Lead with BANT', 'Handle Price Objection', 'Draft Sales Playbook'];
    }
    if (role.includes('growth') || role.includes('marketing')) {
      return ['Design Q2 Outbound Funnel', 'Audit Landing Copy CTR', 'Build LinkedIn Cadence'];
    }
    if (role.includes('financial')) {
      return ['Stress-Test Runway 18mo', 'Calculate Net Burn Delta', 'Update Cap Table Scenario'];
    }
    if (role.includes('research')) {
      return ['Analyze Top 3 Competitors', 'Size TAM SAM SOM Market', 'Build ICP Matrix'];
    }
    if (role.includes('pitch')) {
      return ['Outline 12-Slide Pitch Deck', 'Simulate VC Diligence Q&A', 'Refine Executive Storyline'];
    }
    return ['Audit Roster Deliverables', 'Synthesize Q2 Executive Brief', 'Coordinate Next Sprint'];
  });

  readonly primaryGroundedDoc = computed(
    () => this.selectedAttachmentName() || this.documents()[0]?.filename || 'Workspace Brand Context'
  );

  readonly scopedConversations = computed<Conversation[]>(() => {
    const scope = this.historyScope();
    const activeAgId = this.activeAgent()?.id;
    const list = this.conversations().filter(
      c => scope === 'all' || !activeAgId || c.hired_agent_id === activeAgId
    );
    return [...list].sort((a, b) => {
      if (!!a.is_pinned !== !!b.is_pinned) return a.is_pinned ? -1 : 1;
      const tA = parseUtcDate(a.updated_at || a.created_at)?.getTime() ?? 0;
      const tB = parseUtcDate(b.updated_at || b.created_at)?.getTime() ?? 0;
      return tB - tA;
    });
  });

  readonly historySections = computed<Array<{ key: string; label: string; items: Conversation[] }>>(() => {
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const startOfYesterday = startOfToday - 24 * 60 * 60 * 1000;

    const pinned: Conversation[] = [];
    const today: Conversation[] = [];
    const yesterday: Conversation[] = [];
    const earlier: Conversation[] = [];

    for (const conv of this.scopedConversations()) {
      if (conv.is_pinned) {
        pinned.push(conv);
        continue;
      }
      const ts = parseUtcDate(conv.updated_at || conv.created_at)?.getTime() ?? 0;
      if (ts >= startOfToday) {
        today.push(conv);
      } else if (ts >= startOfYesterday) {
        yesterday.push(conv);
      } else {
        earlier.push(conv);
      }
    }

    return [
      { key: 'pinned', label: 'Pinned', items: pinned },
      { key: 'today', label: 'Today', items: today },
      { key: 'yesterday', label: 'Yesterday', items: yesterday },
      { key: 'earlier', label: 'Earlier', items: earlier }
    ].filter(sec => sec.items.length > 0);
  });

  constructor() {
    effect(() => {
      const wsId = this.wsId;
      if (wsId && this.authService.isAuthenticated()) {
        this.knowledgeService.getDocuments(wsId).subscribe({ error: () => {} });
        this.deliverableService.getDeliverables(wsId).subscribe({ error: () => {} });
        this.chatService.loadConversations(wsId).subscribe({ error: () => {} });
      }
    });
  }

  ngOnInit(): void {
    const convParam = this.route.snapshot.paramMap.get('conversationId');
    const agentQuery = this.route.snapshot.queryParamMap.get('agentId');
    const deliverableQuery = this.route.snapshot.queryParamMap.get('deliverableId');

    if (deliverableQuery) {
      this.selectedDeliverableId.set(deliverableQuery);
    }

    if (convParam && this.wsId) {
      this.chatService.selectConversation(this.wsId, convParam);
    } else if (agentQuery) {
      const target = this.workforce().find((a) => a.id === agentQuery);
      if (target) {
        this.switchAgent(target);
      }
    }
  }

  switchAgent(agent: HiredAgent): void {
    this.chatService.openChatWithAgent(agent).subscribe({
      next: () => {
        this.mobileHistoryOpen.set(false);
        this.mobilePane.set('chat');
        const matchingDeliv = this.deliverables().find((d) => d.hired_agent_id === agent.id);
        if (matchingDeliv) {
          this.selectedDeliverableId.set(matchingDeliv.id);
        }
      },
      error: (err) => {
        this.notificationService.showError(
          'Conversation Error',
          err?.error?.detail || `Could not open conversation with ${agent.name}.`
        );
      }
    });
  }

  startNewChat(): void {
    const agent = this.activeAgent() || this.workforce()[0];
    if (!agent) return;

    this.chatService.startNewConversation(agent).subscribe({
      next: () => {
        this.mobileHistoryOpen.set(false);
        this.mobilePane.set('chat');
        this.notify(`Started a new thread with ${agent.name}.`);
      },
      error: (err) => {
        this.notificationService.showError(
          'New Chat Failed',
          err?.error?.detail || 'Could not start a new conversation thread.'
        );
      }
    });
  }

  selectHistoryConversation(conv: Conversation): void {
    const wsId = this.wsId || conv.workspace_id;
    if (!wsId) return;
    this.renamingConvId.set(null);
    this.chatService.selectConversation(wsId, conv.id);
    this.mobileHistoryOpen.set(false);
    this.mobilePane.set('chat');
  }

  togglePinConversation(conv: Conversation, event: Event): void {
    event.stopPropagation();
    const wsId = this.wsId || conv.workspace_id;
    if (!wsId) return;
    this.chatService
      .updateConversation(wsId, conv.id, { is_pinned: !conv.is_pinned })
      .subscribe({
        next: () => {
          this.notify(conv.is_pinned ? 'Conversation unpinned.' : 'Conversation pinned to top.');
        },
        error: (err) => {
          this.notificationService.showError('Update Failed', err?.error?.detail || 'Could not update pin state.');
        }
      });
  }

  startRenameConversation(conv: Conversation, event: Event): void {
    event.stopPropagation();
    this.renamingConvId.set(conv.id);
    this.renameTitleDraft = conv.title || '';
  }

  cancelRenameConversation(event?: Event): void {
    event?.stopPropagation();
    this.renamingConvId.set(null);
    this.renameTitleDraft = '';
  }

  saveRenameConversation(conv: Conversation, event?: Event): void {
    event?.stopPropagation();
    const trimmed = this.renameTitleDraft.trim();
    const wsId = this.wsId || conv.workspace_id;
    if (!trimmed || !wsId) {
      this.cancelRenameConversation();
      return;
    }
    this.chatService
      .updateConversation(wsId, conv.id, { title: trimmed })
      .subscribe({
        next: () => {
          this.renamingConvId.set(null);
          this.notify('Conversation title updated.');
        },
        error: (err) => {
          this.notificationService.showError('Rename Failed', err?.error?.detail || 'Could not rename conversation.');
        }
      });
  }

  removeConversation(conv: Conversation, event: Event): void {
    event.stopPropagation();
    const wsId = this.wsId || conv.workspace_id;
    if (!wsId) return;
    this.chatService.deleteConversation(wsId, conv.id).subscribe({
      next: () => {
        if (this.renamingConvId() === conv.id) {
          this.renamingConvId.set(null);
        }
        this.notify('Conversation deleted.');
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not delete conversation.');
      }
    });
  }

  getAgentForConversation(conv: Conversation): HiredAgent | undefined {
    return this.workforce().find(a => a.id === conv.hired_agent_id);
  }

  formatHistoryTime(iso?: string): string {
    return formatLocalDateTime(iso, 'Just now');
  }

  applyDirective(directive: string): void {
    const agentName = this.activeAgent()?.name || 'Alex';
    this.draftMessage = `${agentName}, ${directive.toLowerCase()} using our workspace context and deliverables.`;
    this.showDirectivesMenu.set(false);
  }

  useSuggestion(suggestion: string): void {
    this.draftMessage = suggestion;
    this.sendPrompt();
  }

  toggleAttachment(filename: string): void {
    this.selectedAttachmentName.set(this.selectedAttachmentName() === filename ? '' : filename);
    this.showAttachmentPicker.set(false);
  }

  async sendPrompt(): Promise<void> {
    const trimmed = this.draftMessage.trim();
    const wsId = this.wsId;
    const agent = this.activeAgent();
    if (!trimmed || this.isSending() || !wsId || !agent) return;

    this.isSending.set(true);
    this.draftMessage = '';

    try {
      let conv = this.activeConversation();
      if (!conv || conv.hired_agent_id !== agent.id) {
        conv = await new Promise((resolve, reject) => {
          this.chatService.openChatWithAgent(agent).subscribe({ next: resolve, error: reject });
        });
      }

      const convId = conv!.id;
      try {
        await this.chatService.streamMessage(wsId, convId, trimmed, agent.name);
        this.notify('Response streamed from Mowuzzuf.ai kernel.');
      } catch {
        // Fallback to non-streaming /send if stream transport fails
        await new Promise<void>((resolve, reject) => {
          this.chatService.sendMessageSync(wsId, convId, trimmed).subscribe({
            next: () => resolve(),
            error: reject
          });
        });
        this.notify('Response received.');
      }
    } catch {
      this.notificationService.showError(
        'Message Dispatch Failed',
        'Unable to reach agent runtime. Please retry.'
      );
    } finally {
      this.isSending.set(false);
    }
  }

  onComposerKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendPrompt();
    }
  }

  toggleReactTrace(): void {
    this.reactExpanded.update((v) => !v);
  }

  copyMessageContent(content: string): void {
    copyTextToClipboard(content);
    this.notify('Copied response to clipboard.');
  }

  selectDeliverable(id: string): void {
    this.selectedDeliverableId.set(id);
    this.layout.isChatCanvasCollapsed.set(false);
    this.mobilePane.set('canvas');
  }

  getMarketplaceUpsells(msg: ChatMessage): ChatMarketplaceUpsell[] {
    const list = msg.metadata?.marketplace_upsells;
    if (Array.isArray(list) && list.length > 0) {
      return list;
    }
    return msg.metadata?.marketplace_upsell ? [msg.metadata.marketplace_upsell] : [];
  }

  getMessageSources(msg: ChatMessage): ChatSource[] {
    const list = msg.metadata?.sources;
    return Array.isArray(list) ? list : [];
  }

  openChatSource(src: ChatSource): void {
    if (src.url && /^https?:\/\//i.test(src.url)) {
      window.open(src.url, '_blank', 'noopener,noreferrer');
      return;
    }

    const wsId = this.wsId;
    if (src.kind === 'rag_file' && src.document_id && wsId) {
      this.loadingSourcePreview.set(true);
      this.previewSource.set({ title: src.title, content: 'Loading document content...', kind: src.kind });
      this.http
        .get<{ filename?: string; content?: string }>(
          `${environment.apiBaseUrl}/data/documents/${wsId}/${src.document_id}/content`
        )
        .subscribe({
          next: (res) => {
            this.loadingSourcePreview.set(false);
            this.previewSource.set({
              title: res.filename || src.title,
              content: res.content || src.snippet || 'No preview available.',
              kind: src.kind
            });
          },
          error: () => {
            this.loadingSourcePreview.set(false);
            this.previewSource.set({
              title: src.title,
              content: src.snippet || 'Could not load full document preview.',
              kind: src.kind
            });
          }
        });
      return;
    }

    this.previewSource.set({
      title: src.title,
      content: src.snippet || 'Grounded Knowledge Base source.',
      url: src.url,
      kind: src.kind
    });
  }

  isUpsellHired(upsell: ChatMarketplaceUpsell): boolean {
    if (upsell.already_hired) {
      return true;
    }
    const catalogId = upsell.recommended_agent_id || upsell.catalog_id || upsell.agent_id;
    return !!this.agentService.findHiredAgent(catalogId, upsell.agent_name);
  }

  hireUpsellAgent(upsell: ChatMarketplaceUpsell): void {
    const catalogId = upsell.recommended_agent_id || upsell.catalog_id || upsell.agent_id;
    const existing = this.agentService.findHiredAgent(catalogId, upsell.agent_name);
    if (existing) {
      this.switchAgent(existing);
      return;
    }

    const wsId = this.wsId;
    if (!catalogId || !wsId) {
      this.router.navigate(['/marketplace']);
      return;
    }

    this.agentService.hireAgent(wsId, { catalog_id: catalogId }).subscribe({
      next: (hired) => {
        this.notify(`Hired ${hired.name} into workspace!`);
        this.switchAgent(hired);
      },
      error: (err) => {
        this.notificationService.showError('Hire Failed', err?.error?.detail || 'Could not hire recommended specialist.');
      }
    });
  }

  reviewInlineApproval(approval: ApprovalResponse, decision: 'approve' | 'reject'): void {
    const wsId = this.wsId;
    if (!wsId || !approval?.id) return;

    this.approvalService.reviewApproval(wsId, approval.id, { decision }).subscribe({
      next: (updated) => {
        approval.status = updated.status;
        this.notify(
          decision === 'approve'
            ? `Approved ${approval.action_type.replaceAll('_', ' ')}.`
            : `Rejected ${approval.action_type.replaceAll('_', ' ')}.`
        );
      },
      error: (err) => {
        this.notificationService.showError('Approval Error', err?.error?.detail || 'Could not submit review.');
      }
    });
  }

  approveCurrentDeliverable(deliverableId?: string): void {
    const targetId = deliverableId || this.activeDeliverable()?.id;
    const wsId = this.wsId;
    if (!targetId || !wsId) return;

    this.deliverableService.updateDeliverable(wsId, targetId, { status: 'approved' }).subscribe({
      next: () => {
        this.showRevisionBox.set(false);
        this.notify('Deliverable approved and signed off.');
      },
      error: (err) => {
        this.notificationService.showError('Approval Failed', err?.error?.detail || 'Could not approve deliverable.');
      }
    });
  }

  submitRevision(deliverableId?: string, presetNotes?: string): void {
    const targetId = deliverableId || this.activeDeliverable()?.id;
    const notes = (presetNotes ?? this.revisionNotes).trim();
    const wsId = this.wsId;
    if (!targetId || !wsId) return;
    if (!notes) {
      this.notificationService.showError('Revision Notes Required', 'Please specify what edits you want before submitting a revision.');
      return;
    }
    this.deliverableService
      .updateDeliverable(wsId, targetId, { status: 'needs_work', user_feedback: notes })
      .subscribe({
        next: () => {
          this.revisionNotes = '';
          this.showRevisionBox.set(false);
          this.notify('Revision directive saved for agent.');
        },
        error: (err) => {
          this.notificationService.showError('Revision Failed', err?.error?.detail || 'Could not submit revision.');
        }
      });
  }

  syncCurrentDeliverable(): void {
    const target = this.activeDeliverable();
    const wsId = this.wsId;
    if (!target || !wsId) return;
    this.deliverableService.syncToNotion(wsId, target.id).subscribe({
      next: (res) => {
        if (res.requires_integration_setup) {
          this.notificationService.showWarning(
            'Notion Not Connected',
            res.note || 'Connect Notion in Integrations Hub first.'
          );
          return;
        }
        this.notify(res.note || 'Synced structured asset to Notion workspace.');
      },
      error: (err) => {
        this.notificationService.showError('Notion Sync Failed', err?.error?.detail || 'Could not sync to Notion.');
      }
    });
  }

  exportDeliverableSummary(): void {
    const target = this.activeDeliverable();
    const wsId = this.wsId;
    if (!target || !wsId) return;

    this.deliverableService.exportDeliverable(wsId, target.id).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = `${target.tracking_code || target.id}.md`;
        anchor.click();
        URL.revokeObjectURL(url);
        this.notify('Deliverable file exported.');
      },
      error: () => {
        copyTextToClipboard(`${target.title}\n\n${target.content_markdown || target.content || ''}`);
        this.notify('Deliverable Markdown copied to clipboard.');
      }
    });
  }

  getStatusBadgeClass(status: string): string {
    switch (status) {
      case 'approved':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'synced_to_integration':
        return 'bg-indigo-50 text-indigo-700 border-indigo-200';
      case 'needs_work':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-amber-50 text-amber-700 border-amber-200';
    }
  }

  getStatusLabel(status: string): string {
    switch (status) {
      case 'approved':
        return 'Approved';
      case 'synced_to_integration':
        return 'Synced to Notion';
      case 'needs_work':
        return 'Needs Revision';
      default:
        return 'Draft';
    }
  }

  formatTimestamp(iso?: string): string {
    return formatLocalTime(iso, 'Just now');
  }

  notify(msg: string): void {
    this.actionFeedback.set(msg);
    this.notificationService.showSuccess('Action Confirmed', msg);
    setTimeout(() => {
      if (this.actionFeedback() === msg) {
        this.actionFeedback.set('');
      }
    }, 3200);
  }
}
