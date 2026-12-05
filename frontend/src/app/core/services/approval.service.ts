import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { ApprovalResponse, ApprovalReviewRequest, ApprovalStatus } from '../../models';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class ApprovalService {
  private readonly baseUrl = `${environment.apiBaseUrl}/approvals`;

  private approvalsSignal = signal<ApprovalResponse[]>([]);
  readonly approvals = computed(() => this.approvalsSignal());
  readonly pendingCount = computed(
    () => this.approvalsSignal().filter(a => a.status === 'pending').length
  );

  private readonly authService = inject(AuthService);

  constructor(private http: HttpClient) {
    if (typeof window !== 'undefined') {
      effect(
        () => {
          const authed = this.authService.isAuthenticated();
          const wsId = this.authService.currentUser()?.current_active_workspace_id;
          if (authed && wsId && typeof this.http?.get === 'function') {
            this.getApprovals(wsId).subscribe({ error: () => {} });
          } else if (!authed) {
            this.approvalsSignal.set([]);
          }
        },
        { allowSignalWrites: true }
      );
    }
  }

  getApprovals(workspaceId: string, status?: ApprovalStatus): Observable<ApprovalResponse[]> {
    let params = new HttpParams();
    if (status) params = params.set('status', status);

    return this.http.get<ApprovalResponse[]>(`${this.baseUrl}/${workspaceId}`, { params }).pipe(
      tap(list => {
        this.approvalsSignal.set(Array.isArray(list) ? list : []);
      })
    );
  }

  reviewApproval(
    workspaceId: string,
    approvalId: string,
    payload: ApprovalReviewRequest
  ): Observable<ApprovalResponse> {
    return this.http
      .post<ApprovalResponse>(`${this.baseUrl}/${workspaceId}/${approvalId}/review`, payload)
      .pipe(
        tap(updated => {
          this.approvalsSignal.update(list =>
            list.map(item => (item.id === approvalId ? updated : item))
          );
        })
      );
  }

  prependApproval(item: ApprovalResponse): void {
    this.approvalsSignal.update(list => {
      const exists = list.some(a => a.id === item.id);
      return exists ? list.map(a => (a.id === item.id ? item : a)) : [item, ...list];
    });
  }
}
