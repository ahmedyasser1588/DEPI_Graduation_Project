import { CommonModule } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { AuthService } from '../../core/services/auth.service';
import { BillingService } from '../../core/services/billing.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { PlanTier } from '../../models/billing.model';
import { AppDatePipe } from '../../shared/helper/date-utils';

interface PlanOption {
  tier: PlanTier;
  name: string;
  priceLabel: string;
  cadence: string;
  summary: string;
  features: string[];
}

@Component({
  selector: 'app-billing',
  standalone: true,
  imports: [CommonModule, RouterModule, AppDatePipe],
  templateUrl: './billing.component.html',
  styleUrl: './billing.component.css'
})
export class BillingComponent {
  readonly billingService = inject(BillingService);
  readonly agentService = inject(AgentService);
  readonly workspaceService = inject(WorkspaceService);
  readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  statusNotice = signal('');

  readonly subscription = this.billingService.subscription;
  readonly calculatedBurn = this.billingService.calculatedBurn;
  readonly workforce = this.agentService.myWorkforce;

  constructor() {
    effect(() => {
      const wsId =
        this.workspaceService.activeWorkspace()?.id ||
        this.authService.currentUser()?.current_active_workspace_id;
      if (wsId && this.authService.isAuthenticated()) {
        this.billingService.getBilling(wsId).subscribe({ error: () => {} });
      }
    });
  }

  readonly activePlanTier = computed<PlanTier>(() => this.subscription()?.plan || 'free');
  readonly isSubscriptionActive = computed<boolean>(() => this.subscription()?.is_active ?? true);

  readonly paidAgentsCount = computed(
    () => this.workforce().filter((a) => a.category !== 'cofounder_orchestrator' && a.monthly_price > 0).length
  );

  readonly plans: PlanOption[] = [
    {
      tier: 'free',
      name: 'Free Seed Tier',
      priceLabel: '$0',
      cadence: 'forever + pay per hired agent',
      summary: 'Includes Alex Strategic Supervisor free, up to 5 grounded documents, and full HITL approval controls.',
      features: [
        'Alex Strategic Supervisor included free',
        'Up to 5 ChromaDB vault documents',
        'Full 1-on-1 Chat Studio access'
      ]
    },
    {
      tier: 'pay_as_you_hire',
      name: 'Pay-As-You-Hire',
      priceLabel: '$5',
      cadence: 'per active specialist / month',
      summary: 'Scale dynamically with flat $5/seat specialist pricing, Notion sync, and 90-day immutable audit retention.',
      features: [
        'Unlimited specialists at $5/mo flat',
        'Up to 50 company knowledge documents',
        '1-click Notion & outbound dispatch sync'
      ]
    },
    {
      tier: 'scale',
      name: 'Enterprise Scale',
      priceLabel: '$49',
      cadence: 'workspace license / month',
      summary: 'Unlimited knowledge ingestion, priority container concurrency, REST webhooks, and multi-tenant isolation.',
      features: [
        'All specialist agents + priority runtime',
        'Unlimited ChromaDB document ingestion',
        'Custom REST webhooks & REST API access'
      ]
    }
  ];

  readonly lineItems = computed(() => this.subscription()?.line_items || []);

  selectPlan(tier: PlanTier): void {
    const wsId =
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id;
    if (!wsId) return;

    this.billingService.setPlan(wsId, tier).subscribe({
      next: () => {
        const selected = this.plans.find((p) => p.tier === tier);
        const msg = `Workspace plan updated to ${selected?.name || tier}.`;
        this.statusNotice.set(msg);
        this.notificationService.showSuccess('Plan Updated', msg, `TIER • ${tier.toUpperCase()}`);
        setTimeout(() => this.statusNotice.set(''), 3200);
      },
      error: (err) => {
        this.notificationService.showError(
          'Plan Switch Failed',
          err?.error?.detail || 'Unable to update subscription tier. Please retry.'
        );
      }
    });
  }
}
