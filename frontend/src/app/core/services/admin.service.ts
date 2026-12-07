import { Injectable, computed, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  AdminOverview,
  AdminAgentCatalogItem,
  AdminAgentCrawlResponse,
  AdminAgentRagDoc,
  AdminUser,
  AdminCreateUserRequest,
  AdminAuthLog,
  AdminPageTraffic,
  AdminAuditLog,
  AdminLogsResponse,
  PlatformControls,
  PlatformSettings,
  RotateKeyResponse,
  Workspace,
  UserRole
} from '../../models';

const DEFAULT_SITE_CONTROLS: PlatformControls = {
  maintenance_mode: false,
  maintenance_message: 'Platform maintenance in progress. Please check back shortly.',
  allow_public_signup: true,
  allow_agent_hiring: true,
  strict_hitl_enforcement: true,
  default_seat_price_usd: 5,
  max_vault_storage_mb: 500,
  announcement_enabled: false,
  announcement_message: ''
};

const DEFAULT_SETTINGS: PlatformSettings = {
  llm_provider: 'openai',
  default_model_name: 'gpt-4o',
  embedding_model: 'text-embedding-3-small',
  temperature: 0.2,
  master_api_key_masked: 'mwz_live_••••••••••••'
};

@Injectable({
  providedIn: 'root'
})
export class AdminService {
  private readonly adminUrl = `${environment.apiBaseUrl}/admin`;
  private readonly VISITOR_KEY_STORAGE = 'mwz_visitor_key';

  private siteConfigSignal = signal<PlatformControls>(DEFAULT_SITE_CONTROLS);
  private overviewSignal = signal<AdminOverview | null>(null);
  private adminAgentsSignal = signal<AdminAgentCatalogItem[]>([]);
  private agentRagDocsSignal = signal<Record<string, AdminAgentRagDoc[]>>({});
  private usersSignal = signal<AdminUser[]>([]);
  private adminWorkspacesSignal = signal<Workspace[]>([]);
  private authLogsSignal = signal<AdminAuthLog[]>([]);
  private pageTrafficSignal = signal<AdminPageTraffic[]>([]);
  private auditLogsSignal = signal<AdminAuditLog[]>([]);
  private settingsSignal = signal<PlatformSettings>(DEFAULT_SETTINGS);
  private trackedRoutesThisSession = new Set<string>();

  readonly siteConfig = computed(() => this.siteConfigSignal());
  readonly overview = computed(() => this.overviewSignal());
  readonly adminAgents = computed(() => this.adminAgentsSignal());
  readonly agentRagDocs = computed(() => this.agentRagDocsSignal());
  readonly users = computed(() => this.usersSignal());
  readonly adminWorkspaces = computed(() => this.adminWorkspacesSignal());
  readonly authLogs = computed(() => this.authLogsSignal());
  readonly pageTraffic = computed(() => this.pageTrafficSignal());
  readonly auditLogs = computed(() => this.auditLogsSignal());
  readonly systemSettings = computed(() => this.settingsSignal());

  constructor(private http: HttpClient) {
    if (typeof window !== 'undefined' && typeof this.http?.get === 'function') {
      setTimeout(() => {
        this.fetchPublicControls().subscribe({ error: () => {} });
      }, 0);
    }
  }

  private getOrCreateVisitorKey(): string {
    try {
      if (typeof window === 'undefined' || !window.localStorage) return 'anon_ssr';
      let key = window.localStorage.getItem(this.VISITOR_KEY_STORAGE);
      if (!key) {
        key =
          typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
            ? crypto.randomUUID()
            : `vis_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
        window.localStorage.setItem(this.VISITOR_KEY_STORAGE, key);
      }
      return key;
    } catch {
      return 'anon_browser';
    }
  }

  private resolveRouteLabel(route: string): string {
    const clean = (route || '/').split('?')[0].split('#')[0] || '/';
    if (clean === '/' || clean === '/landing') return 'Landing Page';
    if (clean.startsWith('/marketplace')) return 'Agent Marketplace';
    if (clean.startsWith('/pricing')) return 'Pricing';
    if (clean.startsWith('/how-it-works')) return 'How It Works';
    if (clean.startsWith('/auth/login')) return 'Login';
    if (clean.startsWith('/auth/register')) return 'Register';
    if (clean.startsWith('/onboarding')) return 'Onboarding';
    if (clean.startsWith('/employees')) return 'My Workforce';
    if (clean.startsWith('/chat')) return 'Chat Studio';
    if (clean.startsWith('/approvals')) return 'Approval Center';
    if (clean.startsWith('/knowledge-base')) return 'Knowledge Base';
    if (clean.startsWith('/deliverables')) return 'Deliverables Hub';
    if (clean.startsWith('/integrations')) return 'Integrations Hub';
    if (clean.startsWith('/billing')) return 'Billing';
    if (clean.startsWith('/workspaces')) return 'Workspace Settings';
    if (clean.startsWith('/admin')) return 'Admin Control Plane';
    return clean;
  }

  /** GET /api/v1/admin/controls/public (No auth required) */
  fetchPublicControls(): Observable<PlatformControls> {
    return this.http.get<PlatformControls>(`${this.adminUrl}/controls/public`).pipe(
      tap(cfg => {
        if (cfg) {
          this.siteConfigSignal.set({ ...DEFAULT_SITE_CONTROLS, ...cfg });
        }
      })
    );
  }

  /** POST /api/v1/admin/telemetry/visit (No auth required) */
  trackPageVisit(route: string): void {
    if (typeof window === 'undefined' || typeof this.http?.post !== 'function') return;
    const cleanRoute = (route || '/').split('?')[0].split('#')[0] || '/';

    // Do not count admin dashboard navigation or duplicate revisits within the same session
    if (cleanRoute.startsWith('/admin') || this.trackedRoutesThisSession.has(cleanRoute)) {
      return;
    }
    this.trackedRoutesThisSession.add(cleanRoute);

    this.http
      .post(`${this.adminUrl}/telemetry/visit`, {
        route: cleanRoute,
        label: this.resolveRouteLabel(cleanRoute),
        visitor_key: this.getOrCreateVisitorKey()
      })
      .subscribe({ error: () => {} });
  }

  /** GET /api/v1/admin/overview */
  loadOverview(): Observable<AdminOverview> {
    return this.http.get<AdminOverview>(`${this.adminUrl}/overview`).pipe(
      tap(data => this.overviewSignal.set(data))
    );
  }

  private normalizeRagDoc(doc: AdminAgentRagDoc): AdminAgentRagDoc {
    return {
      ...doc,
      file_size_bytes: doc.file_size_bytes ?? doc.size_bytes ?? 0,
    };
  }

  private normalizeAgentItem(agent: AdminAgentCatalogItem): AdminAgentCatalogItem {
    return {
      ...agent,
      rag_docs_count: agent.rag_docs_count ?? agent.global_rag_count ?? 0,
      global_rag_files: Array.isArray(agent.global_rag_files)
        ? agent.global_rag_files.map(d => this.normalizeRagDoc(d))
        : undefined,
    };
  }

  /** GET /api/v1/admin/agents */
  loadAgents(): Observable<AdminAgentCatalogItem[]> {
    return this.http.get<AdminAgentCatalogItem[]>(`${this.adminUrl}/agents`).pipe(
      tap(list => {
        const normalized = Array.isArray(list) ? list.map(a => this.normalizeAgentItem(a)) : [];
        this.adminAgentsSignal.set(normalized);
        this.agentRagDocsSignal.update(map => {
          const next = { ...map };
          for (const item of normalized) {
            if (Array.isArray(item.global_rag_files)) {
              next[item.id] = item.global_rag_files;
            }
          }
          return next;
        });
      })
    );
  }

  /** PATCH /api/v1/admin/agents/{catalog_id}/toggle */
  toggleAgentEnabled(catalogId: string, isEnabled: boolean): Observable<AdminAgentCatalogItem> {
    return this.http
      .patch<AdminAgentCatalogItem>(`${this.adminUrl}/agents/${catalogId}/toggle`, {
        is_enabled: isEnabled
      })
      .pipe(
        tap(updated => {
          this.adminAgentsSignal.update(list =>
            list.map(a => (a.id === catalogId ? { ...a, ...updated } : a))
          );
        })
      );
  }

  /** GET /api/v1/admin/agents/{catalog_id}/rag */
  getAgentRagDocs(catalogId: string): Observable<AdminAgentRagDoc[]> {
    return this.http.get<AdminAgentRagDoc[]>(`${this.adminUrl}/agents/${catalogId}/rag`).pipe(
      tap(docs => {
        const normalized = Array.isArray(docs) ? docs.map(d => this.normalizeRagDoc(d)) : [];
        this.agentRagDocsSignal.update(map => ({
          ...map,
          [catalogId]: normalized
        }));
      })
    );
  }

  /** POST /api/v1/admin/agents/{catalog_id}/rag/upload */
  uploadAgentRagDoc(catalogId: string, file: File): Observable<AdminAgentRagDoc> {
    const formData = new FormData();
    formData.append('file', file);
    return this.http
      .post<AdminAgentRagDoc>(`${this.adminUrl}/agents/${catalogId}/rag/upload`, formData)
      .pipe(
        tap(rawDoc => {
          const doc = this.normalizeRagDoc(rawDoc);
          this.agentRagDocsSignal.update(map => ({
            ...map,
            [catalogId]: [doc, ...(map[catalogId] || []).filter(d => d.id !== doc.id)]
          }));
          this.adminAgentsSignal.update(list =>
            list.map(a =>
              a.id === catalogId
                ? { ...a, rag_docs_count: (a.rag_docs_count ?? a.global_rag_count ?? 0) + 1 }
                : a
            )
          );
        })
      );
  }

  /** POST /api/v1/admin/agents/{catalog_id}/rag/crawl */
  crawlAgentRagUrl(
    catalogId: string,
    url: string,
    maxPages: number = 3
  ): Observable<AdminAgentCrawlResponse> {
    return this.http
      .post<AdminAgentCrawlResponse>(`${this.adminUrl}/agents/${catalogId}/rag/crawl`, {
        url,
        max_pages: maxPages
      })
      .pipe(
        tap(res => {
          const added = (res.created_docs || []).map(d => this.normalizeRagDoc(d));
          if (added.length > 0) {
            this.agentRagDocsSignal.update(map => {
              const existing = map[catalogId] || [];
              const existingIds = new Set(added.map(d => d.id));
              return {
                ...map,
                [catalogId]: [...added, ...existing.filter(d => !existingIds.has(d.id))]
              };
            });
            this.adminAgentsSignal.update(list =>
              list.map(a =>
                a.id === catalogId
                  ? {
                      ...a,
                      rag_docs_count: (a.rag_docs_count ?? a.global_rag_count ?? 0) + added.length
                    }
                  : a
              )
            );
          }
        })
      );
  }

  /** DELETE /api/v1/admin/agents/{catalog_id}/rag/{doc_id} */
  deleteAgentRagDoc(catalogId: string, docId: string): Observable<{ message?: string }> {
    return this.http
      .delete<{ message?: string }>(`${this.adminUrl}/agents/${catalogId}/rag/${docId}`)
      .pipe(
        tap(() => {
          this.agentRagDocsSignal.update(map => ({
            ...map,
            [catalogId]: (map[catalogId] || []).filter(d => d.id !== docId)
          }));
        })
      );
  }

  /** GET /api/v1/admin/users */
  loadUsers(): Observable<AdminUser[]> {
    return this.http.get<AdminUser[]>(`${this.adminUrl}/users`).pipe(
      tap(list => this.usersSignal.set(Array.isArray(list) ? list : []))
    );
  }

  /** POST /api/v1/admin/users */
  createUser(payload: AdminCreateUserRequest): Observable<AdminUser> {
    return this.http.post<AdminUser>(`${this.adminUrl}/users`, payload).pipe(
      tap(user => {
        this.usersSignal.update(list => [user, ...list]);
      })
    );
  }

  /** PATCH /api/v1/admin/users/{user_id}/status */
  updateUserStatus(userId: string, isActive: boolean): Observable<AdminUser> {
    return this.http
      .patch<AdminUser>(`${this.adminUrl}/users/${userId}/status`, { is_active: isActive })
      .pipe(
        tap(updated => {
          this.usersSignal.update(list =>
            list.map(u => (u.id === userId ? { ...u, ...updated } : u))
          );
        })
      );
  }

  /** PATCH /api/v1/admin/users/{user_id}/role */
  updateUserRole(userId: string, role: UserRole): Observable<AdminUser> {
    return this.http
      .patch<AdminUser>(`${this.adminUrl}/users/${userId}/role`, { role })
      .pipe(
        tap(updated => {
          this.usersSignal.update(list =>
            list.map(u => (u.id === userId ? { ...u, ...updated } : u))
          );
        })
      );
  }

  /** DELETE /api/v1/admin/users/{user_id} */
  deleteUser(userId: string): Observable<{ message?: string }> {
    return this.http.delete<{ message?: string }>(`${this.adminUrl}/users/${userId}`).pipe(
      tap(() => {
        this.usersSignal.update(list => list.filter(u => u.id !== userId));
      })
    );
  }

  /** GET /api/v1/admin/workspaces */
  loadWorkspaces(): Observable<Workspace[]> {
    return this.http.get<Workspace[]>(`${this.adminUrl}/workspaces`).pipe(
      tap(list => this.adminWorkspacesSignal.set(Array.isArray(list) ? list : []))
    );
  }

  /** GET /api/v1/admin/logs */
  loadLogs(): Observable<AdminLogsResponse> {
    return this.http.get<AdminLogsResponse>(`${this.adminUrl}/logs`).pipe(
      tap(res => {
        this.authLogsSignal.set(Array.isArray(res?.auth_logs) ? res.auth_logs : []);
        this.pageTrafficSignal.set(Array.isArray(res?.page_traffic) ? res.page_traffic : []);
        this.auditLogsSignal.set(Array.isArray(res?.audit_logs) ? res.audit_logs : []);
      })
    );
  }

  /** DELETE /api/v1/admin/logs/auth */
  clearAuthLogs(): Observable<{ message?: string }> {
    return this.http.delete<{ message?: string }>(`${this.adminUrl}/logs/auth`).pipe(
      tap(() => {
        this.authLogsSignal.set([]);
      })
    );
  }

  /** GET /api/v1/admin/controls */
  loadControls(): Observable<PlatformControls> {
    return this.http.get<PlatformControls>(`${this.adminUrl}/controls`).pipe(
      tap(cfg => {
        if (cfg) {
          this.siteConfigSignal.set({ ...DEFAULT_SITE_CONTROLS, ...cfg });
        }
      })
    );
  }

  /** PUT /api/v1/admin/controls */
  updateControls(payload: Partial<PlatformControls>): Observable<PlatformControls> {
    const merged: PlatformControls = { ...this.siteConfigSignal(), ...payload };
    return this.http.put<PlatformControls>(`${this.adminUrl}/controls`, merged).pipe(
      tap(saved => {
        this.siteConfigSignal.set({ ...DEFAULT_SITE_CONTROLS, ...saved });
      })
    );
  }

  /** GET /api/v1/admin/settings */
  loadSettings(): Observable<PlatformSettings> {
    return this.http.get<PlatformSettings>(`${this.adminUrl}/settings`).pipe(
      tap(cfg => {
        if (cfg) {
          this.settingsSignal.set({ ...DEFAULT_SETTINGS, ...cfg });
        }
      })
    );
  }

  /** PATCH /api/v1/admin/settings */
  updateSettings(payload: Partial<PlatformSettings>): Observable<PlatformSettings> {
    return this.http.patch<PlatformSettings>(`${this.adminUrl}/settings`, payload).pipe(
      tap(saved => {
        this.settingsSignal.set({ ...DEFAULT_SETTINGS, ...saved });
      })
    );
  }

  /** POST /api/v1/admin/settings/rotate-key */
  rotateMasterApiKey(): Observable<RotateKeyResponse> {
    return this.http.post<RotateKeyResponse>(`${this.adminUrl}/settings/rotate-key`, {}).pipe(
      tap(res => {
        this.settingsSignal.update(cur => ({
          ...cur,
          master_api_key_masked: res.master_api_key_masked,
          rotated_at: res.rotated_at
        }));
      })
    );
  }
}
