import { Injectable, signal, computed } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  Deliverable,
  DeliverableStatus,
  DeliverableType,
  DeliverableUpdateRequest,
  DeliverableSyncNotionResponse
} from '../../models';

@Injectable({
  providedIn: 'root'
})
export class DeliverableService {
  private readonly baseUrl = `${environment.apiBaseUrl}/deliverables`;

  private deliverablesSignal = signal<Deliverable[]>([]);
  readonly deliverables = computed(() => this.deliverablesSignal());

  constructor(private http: HttpClient) {}

  getDeliverables(
    workspaceId: string,
    filters?: { type?: DeliverableType; status?: DeliverableStatus }
  ): Observable<Deliverable[]> {
    let params = new HttpParams();
    if (filters?.type) params = params.set('type', filters.type);
    if (filters?.status) params = params.set('status', filters.status);

    return this.http.get<Deliverable[]>(`${this.baseUrl}/${workspaceId}`, { params }).pipe(
      tap(items => {
        this.deliverablesSignal.set(Array.isArray(items) ? items : []);
      })
    );
  }

  getDeliverable(workspaceId: string, delivId: string): Observable<Deliverable> {
    return this.http.get<Deliverable>(`${this.baseUrl}/${workspaceId}/${delivId}`);
  }

  updateDeliverable(
    workspaceId: string,
    delivId: string,
    payload: DeliverableUpdateRequest
  ): Observable<Deliverable> {
    return this.http
      .patch<Deliverable>(`${this.baseUrl}/${workspaceId}/${delivId}`, payload)
      .pipe(
        tap(updated => {
          this.deliverablesSignal.update(all =>
            all.map(d => (d.id === delivId ? updated : d))
          );
        })
      );
  }

  exportDeliverable(workspaceId: string, delivId: string): Observable<Blob> {
    return this.http.get(`${this.baseUrl}/${workspaceId}/${delivId}/export`, {
      responseType: 'blob'
    });
  }

  syncToNotion(workspaceId: string, delivId: string): Observable<DeliverableSyncNotionResponse> {
    return this.http
      .post<DeliverableSyncNotionResponse>(`${this.baseUrl}/${workspaceId}/${delivId}/sync-notion`, {})
      .pipe(
        tap(res => {
          if (res.synced) {
            this.deliverablesSignal.update(all =>
              all.map(d =>
                d.id === delivId
                  ? {
                      ...d,
                      status: 'synced_to_integration',
                      synced_integration: 'notion',
                      synced_external_url: res.url || d.synced_external_url
                    }
                  : d
              )
            );
          }
        })
      );
  }

  deleteDeliverable(workspaceId: string, delivId: string): Observable<{ message?: string }> {
    return this.http.delete<{ message?: string }>(`${this.baseUrl}/${workspaceId}/${delivId}`).pipe(
      tap(() => {
        this.deliverablesSignal.update(all => all.filter(d => d.id !== delivId));
      })
    );
  }

  upsertLocalDeliverable(item: Deliverable): void {
    this.deliverablesSignal.update(list => {
      const exists = list.some(d => d.id === item.id);
      return exists ? list.map(d => (d.id === item.id ? item : d)) : [item, ...list];
    });
  }
}
