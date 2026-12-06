import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { ApprovalService } from '../../core/services/approval.service';
import { AuthService } from '../../core/services/auth.service';
import { ChatService } from '../../core/services/chat.service';
import { DeliverableService } from '../../core/services/deliverable.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { formatLocalTime } from '../../shared/helper/date-utils';
import { HiredAgent } from '../../models/agent.model';
import { ApprovalResponse } from '../../models/approval.model';
import { ChatMarketplaceUpsell, ChatMessage } from '../../models/chat.model';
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
  private readonly notificationService = inject(NotificationService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  draftMessage = '';
  revisionNotes = '';
  isSending = signal(false);
  showRevisionBox = signal(false);
  reactExpanded = signal(true);
  showAttachmentPicker = signal(false);
  selectedAttachmentName = signal<string>('');
  canvasMode = signal<'document' | 'card'>('document');
  mobilePane = signal<'chat' | 'canvas'>('chat');
  selectedDeliverableId = signal<string>('');
  actionFeedback = signal<string>('');

  readonly workforce = this.agentService.myWorkforce;
  readonly conversations = this.chatService.conversations;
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

  applyDirective(directive: string): void {
    const agentName = this.activeAgent()?.name || 'Alex';
    this.draftMessage = `${agentName}, ${directive.toLowerCase()} using our workspace context and deliverables.`;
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
    this.mobilePane.set('canvas');
  }

  getMarketplaceUpsells(msg: ChatMessage): ChatMarketplaceUpsell[] {
    const list = msg.metadata?.marketplace_upsells;
    if (Array.isArray(list) && list.length > 0) {
      return list;
    }
    return msg.metadata?.marketplace_upsell ? [msg.metadata.marketplace_upsell] : [];
  }

  hireUpsellAgent(upsell: ChatMarketplaceUpsell): void {
    const catalogId = upsell.recommended_agent_id || upsell.catalog_id || upsell.agent_id;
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
