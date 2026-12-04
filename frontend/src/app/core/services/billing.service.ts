import { Injectable, signal, computed } from '@angular/core';
import { Observable, of } from 'rxjs';
import { WorkspaceSubscription, PlanTier } from '../../models';
import { AgentService } from './agent.service';

@Injectable({
  providedIn: 'root'
})
export class BillingService {
  private subscriptionSignal = signal<WorkspaceSubscription>({
    workspace_id: '67493a1f9e2b1a001c234567',
    plan: 'PAY_AS_YOU_HIRE',
    hired_agents_count: 1,
    monthly_amount: 0.0,
    is_active: true,
    next_billing_date: new Date(Date.now() + 86400000 * 28).toISOString()
  });

  readonly subscription = computed(() => this.subscriptionSignal());

  readonly calculatedBurn = computed(() => {
    const hired = this.agentService.myWorkforce();
    const count = hired.length;
    const plan = this.subscriptionSignal().plan;

    if (plan === 'SCALE') return 50.0;
    if (plan === 'PAY_AS_YOU_HIRE') {
      const billable = Math.max(0, count - 1);
      return billable * 5.0;
    }
    return 0.0;
  });

  constructor(private agentService: AgentService) {}

  setPlan(plan: PlanTier): Observable<boolean> {
    this.subscriptionSignal.update(s => ({
      ...s,
      plan,
      monthly_amount: plan === 'SCALE' ? 50.0 : plan === 'PAY_AS_YOU_HIRE' ? 5.0 : 0.0
    }));
    return of(true);
  }
}
