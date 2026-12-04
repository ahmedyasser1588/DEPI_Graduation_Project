import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { AuthService } from '../../core/services/auth.service';
import { ChatService } from '../../core/services/chat.service';
import { DeliverableService } from '../../core/services/deliverable.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { HiredAgent } from '../../models/agent.model';
import { Deliverable } from '../../models/deliverable.model';
import { DeliverableCardComponent } from '../../shared/components/deliverable-card/deliverable-card.component';
import { copyTextToClipboard } from '../../shared/helper/helper';

export interface ReActStep {
  phase: 'THOUGHT' | 'ACTION' | 'OBSERVATION';
  text: string;
  codeSnippet?: string;
}

@Component({
  selector: 'app-chat-studio',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, DeliverableCardComponent],
  templateUrl: './chat-studio.component.html',
  styleUrl: './chat-studio.component.css'
})
export class ChatStudioComponent implements OnInit {
  readonly authService = inject(AuthService);
  readonly agentService = inject(AgentService);
  readonly chatService = inject(ChatService);
  readonly deliverableService = inject(DeliverableService);
  readonly knowledgeService = inject(KnowledgeService);
  readonly workspaceService = inject(WorkspaceService);
  private readonly notificationService = inject(NotificationService);
  private readonly route = inject(ActivatedRoute);

  draftMessage = '';
  revisionNotes = '';
  isSending = signal(false);
  showRevisionBox = signal(false);
  reactExpanded = signal(true);
  showAttachmentPicker = signal(false);
  selectedAttachmentName = signal<string>('');
  canvasMode = signal<'document' | 'card'>('document');
  selectedDeliverableId = signal<string>('');
  actionFeedback = signal<string>('');

  readonly workforce = this.agentService.myWorkforce;
  readonly conversations = this.chatService.conversations;
  readonly activeMessages = this.chatService.activeMessages;
  readonly documents = this.knowledgeService.documents;
  readonly deliverables = this.deliverableService.deliverables;

  readonly userDisplayName = computed(
    () => this.authService.currentUser()?.full_name || 'Workspace Founder'
  );
  readonly userInitials = this.authService.userInitials;

  readonly workspaceRagNamespace = computed(() => {
    const raw = this.workspaceService.activeWorkspace()?.name || 'Acme_Corp';
    return 'ChromaDB:' + raw.replace(/[^a-zA-Z0-9]+/g, '_');
  });

  readonly activeConversation = computed(() => {
    const id = this.chatService.activeConversationId();
    return this.conversations().find((c) => c.id === id) || this.conversations()[0] || null;
  });

  readonly activeAgent = computed<HiredAgent>(() => {
    const conv = this.activeConversation();
    const list = this.workforce();
    if (conv) {
      const byId = list.find((a) => a.id === conv.hired_agent_id);
      if (byId) return byId;
    }
    return list[0];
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
    return ['Audit Roster Deliverables', 'Synthesize Q2 Executive Brief', 'Flag Approval Bottlenecks'];
  });

  readonly defaultReactSteps = computed<ReActStep[]>(() => {
    const agent = this.activeAgent();
    const docName = this.selectedAttachmentName() || this.documents()[0]?.filename || 'Company_Pricing_2025.pdf';
    return [
      {
        phase: 'THOUGHT',
        text: `Analyzing grounded workspace artifact ${docName} via ChromaDB vector retrieval. Parsing strategic constraints and target unit economics.`
      },
      {
        phase: 'ACTION',
        text: 'execute ',
        codeSnippet: `synthesize_domain_playbook(agent="${agent?.name || 'Alex'}", grounding="chroma_v4", strict_citation=true)`
      },
      {
        phase: 'OBSERVATION',
        text: 'Verified high-confidence context chunks (cosine > 0.89). Structured deliverable staged for executive review and approval.'
      }
    ];
  });

  readonly primaryGroundedDoc = computed(
    () => this.selectedAttachmentName() || this.documents()[0]?.filename || 'Acme_Enterprise_Pricing_2025.pdf'
  );

  ngOnInit(): void {
    const convParam = this.route.snapshot.paramMap.get('conversationId');
    const agentQuery = this.route.snapshot.queryParamMap.get('agentId');
    const deliverableQuery = this.route.snapshot.queryParamMap.get('deliverableId');

    if (deliverableQuery) {
      this.selectedDeliverableId.set(deliverableQuery);
    }

    if (convParam) {
      this.chatService.selectConversation(convParam);
    } else if (agentQuery) {
      const target = this.workforce().find((a) => a.id === agentQuery);
      if (target) {
        const conv = this.chatService.getOrCreateConversationForAgent(target);
        this.chatService.selectConversation(conv.id);
      }
    }
  }

  switchAgent(agent: HiredAgent): void {
    const conv = this.chatService.getOrCreateConversationForAgent(agent);
    this.chatService.selectConversation(conv.id);
    const matchingDeliv = this.deliverables().find((d) => d.hired_agent_id === agent.id);
    if (matchingDeliv) {
      this.selectedDeliverableId.set(matchingDeliv.id);
    }
  }

  applyDirective(directive: string): void {
    const agentName = this.activeAgent()?.name || 'Alex';
    this.draftMessage = `${agentName}, ${directive.toLowerCase()} using our grounded workspace documents and structure the output for approval.`;
  }

  toggleAttachment(filename: string): void {
    if (this.selectedAttachmentName() === filename) {
      this.selectedAttachmentName.set('');
    } else {
      this.selectedAttachmentName.set(filename);
    }
    this.showAttachmentPicker.set(false);
  }

  sendPrompt(): void {
    const trimmed = this.draftMessage.trim();
    if (!trimmed || this.isSending()) return;

    this.isSending.set(true);
    this.draftMessage = '';
    const agent = this.activeAgent();

    this.chatService.sendMessage(trimmed, agent).subscribe({
      next: () => {
        this.isSending.set(false);
        this.notify('Autonomous response grounded in ChromaDB.');
      },
      error: () => {
        this.isSending.set(false);
        this.notificationService.showError('Message Dispatch Failed', 'Unable to reach agent runtime. Please retry.');
      }
    });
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
  }

  approveCurrentDeliverable(deliverableId?: string): void {
    const targetId = deliverableId || this.activeDeliverable()?.id;
    if (!targetId) return;
    this.deliverableService.updateDeliverableStatus(targetId, 'APPROVED').subscribe(() => {
      this.showRevisionBox.set(false);
      this.notify('Deliverable approved and signed off.');
    });
  }

  submitRevision(deliverableId?: string, presetNotes?: string): void {
    const targetId = deliverableId || this.activeDeliverable()?.id;
    const notes = (presetNotes ?? this.revisionNotes).trim();
    if (!targetId) return;
    if (!notes) {
      this.notificationService.showError('Revision Notes Required', 'Please specify what edits you want before submitting a revision.');
      return;
    }
    this.deliverableService.updateDeliverableStatus(targetId, 'NEEDS_WORK', notes).subscribe(() => {
      this.revisionNotes = '';
      this.showRevisionBox.set(false);
      this.notify('Revision directive queued for agent.');
    });
  }

  syncCurrentDeliverable(): void {
    const target = this.activeDeliverable();
    if (!target) return;
    this.deliverableService.syncToNotion(target.id).subscribe(() => {
      this.notify('Synced structured asset to Notion workspace.');
    });
  }

  exportDeliverableSummary(): void {
    const target = this.activeDeliverable();
    if (!target) return;
    copyTextToClipboard(`${target.title}\n\n${target.content_markdown}`);
    this.notify('Deliverable Markdown copied for PDF/Docs export.');
  }

  getStatusBadgeClass(status: string): string {
    switch (status) {
      case 'APPROVED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'SYNCED_TO_INTEGRATION':
        return 'bg-indigo-50 text-indigo-700 border-indigo-200';
      case 'NEEDS_WORK':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-amber-50 text-amber-700 border-amber-200';
    }
  }

  getStatusLabel(status: string): string {
    switch (status) {
      case 'APPROVED':
        return 'Approved';
      case 'SYNCED_TO_INTEGRATION':
        return 'Synced to Notion';
      case 'NEEDS_WORK':
        return 'Needs Revision';
      default:
        return 'Draft';
    }
  }

  formatTimestamp(iso?: string): string {
    if (!iso) return 'Just now';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return '10:42 AM';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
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
