import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  UserIntegration,
  IntegrationProvider,
  IntegrationConnectRequest,
  OAuthUrlResponse
} from '../../models';

@Injectable({
  providedIn: 'root'
})
export class IntegrationService {
  private readonly opsUrl = `${environment.apiBaseUrl}/ops/integrations`;

  private integrationsSignal = signal<UserIntegration[]>([]);
  readonly integrations = computed(() => this.integrationsSignal());

  constructor(private http: HttpClient) {}

  loadIntegrations(workspaceId: string): Observable<UserIntegration[]> {
    return this.http.get<UserIntegration[]>(`${this.opsUrl}/${workspaceId}`).pipe(
      tap(list => {
        this.integrationsSignal.set(Array.isArray(list) ? list : []);
      })
    );
  }

  connect(workspaceId: string, payload: IntegrationConnectRequest): Observable<UserIntegration> {
    return this.http.post<UserIntegration>(`${this.opsUrl}/${workspaceId}/connect`, payload).pipe(
      tap(updated => {
        this.upsertIntegration(updated);
      })
    );
  }

  disconnect(workspaceId: string, provider: IntegrationProvider): Observable<{ message?: string }> {
    return this.http
      .delete<{ message?: string }>(`${this.opsUrl}/${workspaceId}/${provider}`)
      .pipe(
        tap(() => {
          this.integrationsSignal.update(list =>
            list.map(i =>
              i.provider === provider
                ? { ...i, status: 'disconnected', account_name: undefined }
                : i
            )
          );
        })
      );
  }

  getGmailOAuthUrl(workspaceId: string, redirectUri: string): Observable<OAuthUrlResponse> {
    return this.http.get<OAuthUrlResponse>(`${this.opsUrl}/${workspaceId}/gmail/oauth-url`, {
      params: { redirect_uri: redirectUri }
    });
  }

  completeGmailOAuth(
    workspaceId: string,
    payload: { code: string; state: string; redirect_uri: string }
  ): Observable<UserIntegration> {
    return this.http
      .post<UserIntegration>(`${this.opsUrl}/${workspaceId}/gmail/oauth-callback`, payload)
      .pipe(tap(updated => this.upsertIntegration(updated)));
  }

  getNotionOAuthUrl(workspaceId: string, redirectUri: string): Observable<OAuthUrlResponse> {
    return this.http.get<OAuthUrlResponse>(`${this.opsUrl}/${workspaceId}/notion/oauth-url`, {
      params: { redirect_uri: redirectUri }
    });
  }

  completeNotionOAuth(
    workspaceId: string,
    payload: { code: string; state: string; redirect_uri: string }
  ): Observable<UserIntegration> {
    return this.http
      .post<UserIntegration>(`${this.opsUrl}/${workspaceId}/notion/oauth-callback`, payload)
      .pipe(tap(updated => this.upsertIntegration(updated)));
  }

  private upsertIntegration(item: UserIntegration): void {
    this.integrationsSignal.update(list => {
      const exists = list.some(i => i.provider === item.provider);
      return exists ? list.map(i => (i.provider === item.provider ? item : i)) : [...list, item];
    });
  }
}
