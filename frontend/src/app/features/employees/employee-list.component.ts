import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { BillingService } from '../../core/services/billing.service';
import { DeliverableService } from '../../core/services/deliverable.service';
import { ChatService } from '../../core/services/chat.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { AgentCatalogItem, HiredAgent } from '../../models';

type RosterTab = 'active' | 'on_hold' | 'marketplace';

interface RosterMeta {
  code: string;
  model: string;
  m1Label: string;
  m1Value: string;
  m2Label: string;
  m2Value: string;
  m3Label: string;
  m3Value: string;
  statusTag: string;
  statusTime: string;
  statusNote: string;
}

const AGENT_META_MAP: Record<string, RosterMeta> = {
  Alex: {
    code: 'SUPERVISOR',
    model: 'Meta-Controller v4',
    m1Label: 'REVIEWS RUN',
    m1Value: '28 Items',
    m2Label: 'DAILY STANDUPS',
    m2Value: 'Daily 09:00',
    m3Label: 'AGENT COHESION',
    m3Value: '99.4% Synced',
    statusTag: 'CONTINUOUS AUDIT PROTOCOL',
    statusTime: 'Running',
    statusNote: 'Monitoring outbound copy against Mowuzzuf.ai Grounding Vector KB. Zero hallucinations.'
  },
  Karim: {
    code: 'SLS-401',
    model: 'GPT-4o + ChromaDB',
    m1Label: 'PLAYBOOKS',
    m1Value: '12 Deployed',
    m2Label: 'OBJECTIONS',
    m2Value: '48 Scripts',
    m3Label: 'GROUNDING',
    m3Value: '100% Verified',
    statusTag: 'AWAITING HUMAN-IN-THE-LOOP INPUT',
    statusTime: '18m ago',
    statusNote: 'Waiting for input on Lead Scoring Matrix (ICP threshold definition for enterprise SaaS).'
  },
  Nora: {
    code: 'MKT-204',
    model: 'Claude 3.5 Sonnet',
    m1Label: 'FUNNELS',
    m1Value: '8 Blueprints',
    m2Label: 'COPY DELIVERED',
    m2Value: '24 Sets',
    m3Label: 'CTR PROJECTION',
    m3Value: '3.8% Benchmark',
    statusTag: 'AUTONOMOUS EXECUTION IN PROGRESS',
    statusTime: 'Step 3/5',
    statusNote: 'Generating Q2 LinkedIn outbound cadence & automated sequence for FinTech personas.'
  },
  Salma: {
    code: 'FIN-901',
    model: 'DeepSeek R1 + CodeEnv',
    m1Label: 'FORECASTS',
    m1Value: '5 Models',
    m2Label: 'CAP TABLES',
    m2Value: '1 Fully Built',
    m3Label: 'VARIANCE ERR',
    m3Value: '0.00% Zero-Defect',
    statusTag: 'STANDBY / ROUTINE COMPLETE',
    statusTime: '2h ago',
    statusNote: 'Runway simulation idle. Last output: Seed round burn scenario delivered to Hub.'
  },
  Tarek: {
    code: 'RES-105',
    model: 'GPT-4o + Search',
    m1Label: 'COMPETITORS',
    m1Value: '14 Tracked',
    m2Label: 'TAM/SAM/SOM',
    m2Value: '3 Models',
    m3Label: 'CITATIONS',
    m3Value: '42+ Sources',
    statusTag: 'READY FOR ASSIGNMENT',
    statusTime: 'Online',
    statusNote: 'Monitoring competitor pricing tiers and public filing updates in real time.'
  },
  Youssef: {
    code: 'PITCH-012',
    model: 'Claude 3.5 Sonnet',
    m1Label: 'DECK SLIDES',
    m1Value: '12 Blueprints',
    m2Label: 'VC Q&A',
    m2Value: '36 Briefs',
    m3Label: 'PASS SCORE',
    m3Value: '91.8% Ready',
    statusTag: 'READY FOR ASSIGNMENT',
    statusTime: 'Online',
    statusNote: 'Standing by to audit investor narrative decks and data room appendices.'
  }
};

@Component({
  selector: 'app-employee-list',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './employee-list.component.html',
  styleUrl: './employee-list.component.css'
})
export class EmployeeListComponent {
  private agentService = inject(AgentService);
  private billingService = inject(BillingService);
  private deliverableService = inject(DeliverableService);
  private chatService = inject(ChatService);
  private workspaceService = inject(WorkspaceService);
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);
  private router = inject(Router);

  readonly activeTab = signal<RosterTab>('active');
  readonly searchFilter = signal<string>('');
  readonly showFilterInput = signal<boolean>(false);
  readonly editingAgent = signal<HiredAgent | null>(null);
  readonly isHitlApproved = signal<boolean>(false);
  readonly actionToast = signal<string | null>(null);
  customInstructionsDraft = '';

  readonly workforce = this.agentService.myWorkforce;
  readonly catalog = this.agentService.catalog;
  readonly deliverables = this.deliverableService.deliverables;
  readonly monthlySpend = this.billingService.calculatedBurn;
  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly currentUser = this.authService.currentUser;

  readonly paidSpecialistsCount = computed(() =>
    this.workforce().filter(a => a.category !== 'orchestrator').length
  );

  readonly availableToHire = computed(() => {
    const hiredNames = new Set(this.workforce().map(w => w.name.toLowerCase()));
    return this.catalog().filter(c => !hiredNames.has(c.name.toLowerCase()));
  });

  readonly filteredWorkforce = computed(() => {
    const query = this.searchFilter().trim().toLowerCase();
    return this.workforce().filter(a => {
      if (this.activeTab() === 'on_hold') return a.status === 'PAUSED';
      if (!query) return true;
      return `${a.name} ${a.title} ${a.category}`.toLowerCase().includes(query);
    });
  });

  readonly approvedDeliverablesCount = computed(() =>
    this.deliverables().filter(d => d.status === 'APPROVED' || d.status === 'SYNCED_TO_INTEGRATION').length
  );

  getMeta(agentName: string): RosterMeta {
    return AGENT_META_MAP[agentName] || AGENT_META_MAP['Karim'];
  }

  toggleFilter(): void {
    this.showFilterInput.update(v => !v);
    if (!this.showFilterInput()) this.searchFilter.set('');
  }

  openChat(agent: HiredAgent): void {
    const conv = this.chatService.getOrCreateConversationForAgent(agent);
    this.router.navigate(['/chat', conv.id]);
  }

  openConfigureModal(agent: HiredAgent): void {
    this.editingAgent.set(agent);
    this.customInstructionsDraft = agent.custom_instructions || '';
  }

  closeConfigureModal(): void {
    this.editingAgent.set(null);
  }

  saveModelConfig(): void {
    const target = this.editingAgent();
    if (!target) return;
    this.agentService.updateCustomInstructions(target.id, this.customInstructionsDraft.trim());
    this.editingAgent.set(null);
    this.showToast(`Updated operating instructions for ${target.name}.`);
    this.notificationService.showSuccess(
      'Model Configuration Updated',
      `Operating instructions saved for ${target.name}.`,
      'DIRECTIVE ACTIVE'
    );
  }

  hireFromExpansion(item: AgentCatalogItem): void {
    if (!this.authService.isAuthenticated()) {
      this.notificationService.showWarning(
        'Sign In Required',
        `Please sign in before hiring ${item.name} into your workspace.`
      );
      this.router.navigate(['/auth/login'], {
        queryParams: { returnUrl: '/employees' }
      });
      return;
    }

    const wsId = this.activeWorkspace().id;
    this.agentService.hireAgent(wsId, {
      catalog_id: item.id,
      custom_instructions: `Operate as ${item.title} for ${this.activeWorkspace().name}.`
    }).subscribe({
      next: () => {
        this.activeTab.set('active');
        this.showToast(`${item.name} has been hired and added to your active roster.`);
        this.notificationService.showSuccess(
          `${item.name} Hired`,
          `${item.name} is now provisioned and active in ${this.activeWorkspace().name}.`,
          'RUNTIME • $5/mo'
        );
      },
      error: () => {
        this.notificationService.showError('Hire Failed', `Could not provision ${item.name}. Please retry.`);
      }
    });
  }

  approveHitlRun(): void {
    this.isHitlApproved.set(true);
    this.showToast('Pending executive deliverable signed off and synced.');
    this.notificationService.showSuccess(
      'Deliverable Signed Off',
      'Pending executive deliverable approved and synced to Deliverables Hub.',
      'HITL APPROVED'
    );
  }

  private showToast(msg: string): void {
    this.actionToast.set(msg);
    setTimeout(() => {
      if (this.actionToast() === msg) this.actionToast.set(null);
    }, 3000);
  }
}
