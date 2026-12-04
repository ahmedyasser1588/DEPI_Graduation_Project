import { CommonModule } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { AuthService } from '../../core/services/auth.service';
import { BillingService } from '../../core/services/billing.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { PlanTier } from '../../models/billing.model';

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
  imports: [CommonModule, RouterModule],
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

  readonly paidAgentsCount = computed(
    () => this.workforce().filter((a) => a.category !== 'orchestrator' && a.monthly_price > 0).length
  );

  readonly plans: PlanOption[] = [
    {
      tier: 'FREE',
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
      tier: 'PAY_AS_YOU_HIRE',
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
      tier: 'SCALE',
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

  readonly invoices = computed(() => {
    const wsName = this.workspaceService.activeWorkspace()?.name || 'Acme Corp';
    const currentAmount = this.calculatedBurn();
    return [
      {
        id: 'INV-2025-05',
        date: 'May 01, 2025',
        description: `${wsName} — Active Autonomous Workforce (${this.paidAgentsCount()} paid seats)`,
        amount: `$${currentAmount.toFixed(2)}`,
        status: 'ACTIVE CYCLE'
      },
      {
        id: 'INV-2025-04',
        date: 'Apr 01, 2025',
        description: `${wsName} — Workspace Infrastructure & Alex Supervisor`,
        amount: '$0.00',
        status: 'PAID'
      }
    ];
  });

  selectPlan(tier: PlanTier): void {
    this.billingService.setPlan(tier).subscribe({
      next: () => {
        const selected = this.plans.find((p) => p.tier === tier);
        const msg = `Workspace plan updated to ${selected?.name || tier}.`;
        this.statusNotice.set(msg);
        this.notificationService.showSuccess('Plan Updated', msg, `TIER • ${tier}`);
        setTimeout(() => this.statusNotice.set(''), 3200);
      },
      error: () => {
        this.notificationService.showError('Plan Switch Failed', 'Unable to update subscription tier. Please retry.');
      }
    });
  }
}
