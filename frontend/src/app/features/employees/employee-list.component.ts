import { Component, computed, effect, inject, signal } from '@angular/core';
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
import { formatLocalDate } from '../../shared/helper/date-utils';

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
  readonly isSavingConfig = signal<boolean>(false);
  readonly actionToast = signal<string | null>(null);
  customInstructionsDraft = '';

  readonly workforce = this.agentService.myWorkforce;
  readonly catalog = this.agentService.catalog;
  readonly deliverables = this.deliverableService.deliverables;
  readonly monthlySpend = this.billingService.calculatedBurn;
  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly currentUser = this.authService.currentUser;

  constructor() {
    effect(() => {
      const wsId =
        this.activeWorkspace()?.id ||
        this.currentUser()?.current_active_workspace_id;
      if (wsId && this.authService.isAuthenticated()) {
        this.agentService.getMyWorkforce(wsId).subscribe({ error: () => {} });
        this.deliverableService.getDeliverables(wsId).subscribe({ error: () => {} });
        this.billingService.getBilling(wsId).subscribe({ error: () => {} });
      }
    });
  }

  readonly paidSpecialistsCount = computed(() =>
    this.workforce().filter(a => a.category !== 'cofounder_orchestrator' && a.status !== 'terminated').length
  );

  readonly pausedCount = computed(() =>
    this.workforce().filter(a => a.status === 'paused').length
  );

  readonly activeRosterCount = computed(() =>
    this.workforce().filter(a => a.status === 'active').length
  );

  readonly availableToHire = computed(() => {
    const hiredCatalogIds = new Set(this.workforce().map(w => w.catalog_id));
    return this.catalog().filter(c => !hiredCatalogIds.has(c.id) && c.is_enabled !== false);
  });

  readonly filteredWorkforce = computed(() => {
    const query = this.searchFilter().trim().toLowerCase();
    return this.workforce().filter(a => {
      if (this.activeTab() === 'on_hold' && a.status !== 'paused') return false;
      if (this.activeTab() === 'active' && a.status === 'paused') return false;
      if (!query) return true;
      return `${a.name} ${a.title} ${a.category}`.toLowerCase().includes(query);
    });
  });

  readonly approvedDeliverablesCount = computed(() =>
    this.deliverables().filter(d => d.status === 'approved' || d.status === 'synced_to_integration').length
  );

  readonly pendingDeliverablesCount = computed(() =>
    this.deliverables().filter(d => d.status === 'draft' || d.status === 'needs_work').length
  );

  getMeta(agent: HiredAgent): RosterMeta {
    const agentDelivs = this.deliverables().filter(d => d.hired_agent_id === agent.id);
    const approved = agentDelivs.filter(
      d => d.status === 'approved' || d.status === 'synced_to_integration'
    ).length;

    return {
      code: agent.category.replace(/_/g, ' ').toUpperCase(),
      model: agent.category === 'cofounder_orchestrator' ? 'Orchestrator' : 'Specialist',
      m1Label: 'DELIVERABLES',
      m1Value: `${agentDelivs.length} Total`,
      m2Label: 'APPROVED',
      m2Value: `${approved} Approved`,
      m3Label: 'SEAT RATE',
      m3Value: agent.monthly_price === 0 ? '$0/mo' : `$${agent.monthly_price}/mo`,
      statusTag: agent.status === 'paused' ? 'PAUSED BY FOUNDER' : 'ACTIVE IN WORKSPACE',
      statusTime: formatLocalDate(agent.created_at, 'Live'),
      statusNote: agent.custom_instructions || agent.title
    };
  }

  toggleFilter(): void {
    this.showFilterInput.update(v => !v);
    if (!this.showFilterInput()) this.searchFilter.set('');
  }

  openChat(agent: HiredAgent): void {
    this.chatService.openChatWithAgent(agent).subscribe({
      next: (conv) => {
        this.router.navigate(['/chat', conv.id]);
      },
      error: () => {
        this.router.navigate(['/chat'], { queryParams: { agentId: agent.id } });
      }
    });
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
    const wsId = this.activeWorkspace()?.id || this.currentUser()?.current_active_workspace_id;
    if (!target || !wsId) return;

    this.isSavingConfig.set(true);
    this.agentService
      .updateHiredAgent(wsId, target.id, {
        custom_instructions: this.customInstructionsDraft.trim()
      })
      .subscribe({
        next: () => {
          this.isSavingConfig.set(false);
          this.editingAgent.set(null);
          this.showToast(`Updated operating instructions for ${target.name}.`);
          this.notificationService.showSuccess(
            'Instructions Saved',
            `Operating instructions saved for ${target.name}.`,
            'DIRECTIVE ACTIVE'
          );
        },
        error: (err) => {
          this.isSavingConfig.set(false);
          this.notificationService.showError(
            'Update Failed',
            err?.error?.detail || 'Could not update agent instructions.'
          );
        }
      });
  }

  togglePauseAgent(agent: HiredAgent): void {
    const wsId = this.activeWorkspace()?.id || this.currentUser()?.current_active_workspace_id;
    if (!wsId) return;

    const nextStatus = agent.status === 'paused' ? 'active' : 'paused';
    this.agentService
      .updateHiredAgent(wsId, agent.id, { status: nextStatus })
      .subscribe({
        next: () => {
          if (this.editingAgent()?.id === agent.id) {
            this.editingAgent.set(null);
          }
          this.showToast(`${agent.name} is now ${nextStatus}.`);
          this.notificationService.showInfo(
            `Agent ${nextStatus === 'active' ? 'Resumed' : 'Paused'}`,
            `${agent.name} status set to ${nextStatus}.`
          );
        },
        error: (err) => {
          this.notificationService.showError('Status Update Failed', err?.error?.detail || 'Please retry.');
        }
      });
  }

  terminateAgent(agent: HiredAgent): void {
    const wsId = this.activeWorkspace()?.id || this.currentUser()?.current_active_workspace_id;
    if (!wsId) return;

    this.agentService.terminateAgent(wsId, agent.id).subscribe({
      next: () => {
        if (this.editingAgent()?.id === agent.id) {
          this.editingAgent.set(null);
        }
        this.showToast(`${agent.name} was removed from workspace workforce.`);
        this.notificationService.showInfo('Employee Terminated', `${agent.name} removed from active roster.`);
      },
      error: (err) => {
        this.notificationService.showError('Termination Failed', err?.error?.detail || 'Could not remove agent.');
      }
    });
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

    const wsId = this.activeWorkspace()?.id || this.currentUser()?.current_active_workspace_id;
    if (!wsId) return;

    this.agentService.hireAgent(wsId, {
      catalog_id: item.id,
      custom_instructions: `Operate as ${item.title} for ${this.activeWorkspace()?.name || 'workspace'}.`
    }).subscribe({
      next: () => {
        this.activeTab.set('active');
        this.showToast(`${item.name} has been hired and added to your active roster.`);
        this.notificationService.showSuccess(
          `${item.name} Hired`,
          `${item.name} is now provisioned and active in ${this.activeWorkspace()?.name || 'workspace'}.`,
          `RUNTIME • $${item.monthly_price}/mo`
        );
      },
      error: (err) => {
        this.notificationService.showError('Hire Failed', err?.error?.detail || `Could not provision ${item.name}. Please retry.`);
      }
    });
  }

  private showToast(msg: string): void {
    this.actionToast.set(msg);
    setTimeout(() => {
      if (this.actionToast() === msg) this.actionToast.set(null);
    }, 3000);
  }
}
