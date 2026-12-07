import { Injectable, inject, signal, computed, effect } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  AgentCatalogItem,
  HiredAgent,
  AgentHireRequest,
  HiredAgentUpdateRequest
} from '../../models';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class AgentService {
  private readonly baseUrl = `${environment.apiBaseUrl}/agents`;

  private catalogSignal = signal<AgentCatalogItem[]>([]);
  private myWorkforceSignal = signal<HiredAgent[]>([]);
  private catalogLoadingSignal = signal<boolean>(false);

  readonly catalog = computed(() => this.catalogSignal());
  readonly myWorkforce = computed(() => this.myWorkforceSignal());
  readonly catalogLoading = computed(() => this.catalogLoadingSignal());

  private readonly authService = inject(AuthService);

  constructor(private http: HttpClient) {
    if (typeof window !== 'undefined' && typeof this.http?.get === 'function') {
      setTimeout(() => {
        this.getCatalog().subscribe({ error: () => {} });
      }, 0);

      effect(
        () => {
          const authed = this.authService.isAuthenticated();
          const wsId = this.authService.currentUser()?.current_active_workspace_id;
          if (authed && wsId && typeof this.http?.get === 'function') {
            this.getMyWorkforce(wsId).subscribe({ error: () => {} });
          } else if (!authed) {
            this.myWorkforceSignal.set([]);
          }
        },
        { allowSignalWrites: true }
      );
    }
  }

  getCatalog(filters?: {
    category?: string;
    source?: string;
    search?: string;
  }): Observable<AgentCatalogItem[]> {
    let params = new HttpParams();
    if (filters?.category) params = params.set('category', filters.category);
    if (filters?.source) params = params.set('source', filters.source);
    if (filters?.search) params = params.set('search', filters.search);

    this.catalogLoadingSignal.set(true);
    return this.http.get<AgentCatalogItem[]>(`${this.baseUrl}/catalog`, { params }).pipe(
      tap({
        next: items => {
          this.catalogSignal.set(Array.isArray(items) ? items : []);
          this.catalogLoadingSignal.set(false);
        },
        error: () => {
          this.catalogLoadingSignal.set(false);
        }
      })
    );
  }

  findHiredAgent(catalogId?: string, name?: string): HiredAgent | undefined {
    if (!this.authService.isAuthenticated()) {
      return undefined;
    }
    const list = this.myWorkforceSignal();
    const normalizedName = name?.trim().toLowerCase();
    return list.find(
      agent =>
        (!!catalogId && agent.catalog_id === catalogId) ||
        (!!normalizedName && agent.name.trim().toLowerCase() === normalizedName)
    );
  }

  hireAgent(workspaceId: string, request: AgentHireRequest): Observable<HiredAgent> {
    return this.http.post<HiredAgent>(`${this.baseUrl}/hire`, request, {
      params: { workspace_id: workspaceId }
    }).pipe(
      tap(hired => {
        this.myWorkforceSignal.update(list => {
          const exists = list.some(a => a.id === hired.id);
          return exists ? list.map(a => (a.id === hired.id ? hired : a)) : [...list, hired];
        });
      })
    );
  }

  getMyWorkforce(workspaceId: string): Observable<HiredAgent[]> {
    return this.http.get<HiredAgent[]>(`${this.baseUrl}/my-workforce/${workspaceId}`).pipe(
      tap(workforce => {
        this.myWorkforceSignal.set(Array.isArray(workforce) ? workforce : []);
      })
    );
  }

  updateHiredAgent(
    workspaceId: string,
    hiredAgentId: string,
    payload: HiredAgentUpdateRequest
  ): Observable<HiredAgent> {
    return this.http
      .patch<HiredAgent>(`${this.baseUrl}/my-workforce/${workspaceId}/${hiredAgentId}`, payload)
      .pipe(
        tap(updated => {
          this.myWorkforceSignal.update(list =>
            list.map(agent => (agent.id === hiredAgentId ? updated : agent))
          );
        })
      );
  }

  terminateAgent(workspaceId: string, hiredAgentId: string): Observable<{ message?: string }> {
    return this.http
      .delete<{ message?: string }>(`${this.baseUrl}/my-workforce/${workspaceId}/${hiredAgentId}`)
      .pipe(
        tap(() => {
          this.myWorkforceSignal.update(list => list.filter(a => a.id !== hiredAgentId));
        })
      );
  }
}
