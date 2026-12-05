import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { WorkspaceSubscription, PlanTier } from '../../models';
import { AgentService } from './agent.service';

@Injectable({
  providedIn: 'root'
})
export class BillingService {
  private readonly opsUrl = `${environment.apiBaseUrl}/ops/billing`;

  private subscriptionSignal = signal<WorkspaceSubscription | null>(null);
  readonly subscription = computed(() => this.subscriptionSignal());

  readonly calculatedBurn = computed(() => {
    const sub = this.subscriptionSignal();
    if (sub && typeof sub.monthly_amount === 'number') {
      return sub.monthly_amount;
    }
    const hired = this.agentService.myWorkforce();
    return hired.reduce((acc, a) => acc + (a.monthly_price || 0), 0);
  });

  constructor(
    private http: HttpClient,
    private agentService: AgentService
  ) {}

  getBilling(workspaceId: string): Observable<WorkspaceSubscription> {
    return this.http.get<WorkspaceSubscription>(`${this.opsUrl}/${workspaceId}`).pipe(
      tap(sub => {
        this.subscriptionSignal.set(sub);
      })
    );
  }

  setPlan(workspaceId: string, plan: PlanTier): Observable<WorkspaceSubscription> {
    return this.http
      .post<WorkspaceSubscription>(`${this.opsUrl}/${workspaceId}/plan`, { plan })
      .pipe(
        tap(sub => {
          this.subscriptionSignal.set(sub);
        })
      );
  }
}
