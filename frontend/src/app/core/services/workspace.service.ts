import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap, of, catchError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { Workspace, WorkspaceCreateRequest } from '../../models';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class WorkspaceService {
  private activeWorkspaceSignal = signal<Workspace>({
    id: '67493a1f9e2b1a001c234567',
    owner_id: '67492f109e2b1a001c111222',
    name: 'Acme Corp',
    slug: 'acme-corp',
    industry: 'Enterprise AI & SaaS',
    brand_description: 'Next-gen enterprise software and autonomous operations infrastructure.',
    target_audience: 'Mid-market and enterprise operations teams.',
    website_url: 'https://acmecorp.ai'
  });

  private workspacesListSignal = signal<Workspace[]>([]);

  readonly activeWorkspace = computed(() => this.activeWorkspaceSignal());
  readonly allWorkspaces = computed(() => this.workspacesListSignal());

  private readonly workspacesUrl = `${environment.apiBaseUrl}/workspaces`;

  constructor(
    private http: HttpClient,
    private authService: AuthService
  ) {
    this.loadWorkspaces();
  }

  loadWorkspaces(): void {
    this.http.get<Workspace[]>(`${this.workspacesUrl}/`).pipe(
      catchError(() => of([this.activeWorkspaceSignal()]))
    ).subscribe(list => {
      if (list && list.length > 0) {
        this.workspacesListSignal.set(list);
        if (!list.some(w => w.id === this.activeWorkspaceSignal().id)) {
          this.switchWorkspace(list[0]);
        }
      } else {
        this.workspacesListSignal.set([this.activeWorkspaceSignal()]);
      }
    });
  }

  getWorkspaces(): Observable<Workspace[]> {
    return this.http.get<Workspace[]>(`${this.workspacesUrl}/`).pipe(
      tap(workspaces => {
        this.workspacesListSignal.set(workspaces);
      })
    );
  }

  createWorkspace(payload: WorkspaceCreateRequest): Observable<Workspace> {
    return this.http.post<Workspace>(`${this.workspacesUrl}/`, payload).pipe(
      catchError(() => {
        const mockWs: Workspace = {
          id: `ws_${Date.now()}`,
          owner_id: this.authService.currentUser()?.id || '67492f109e2b1a001c111222',
          name: payload.name,
          slug: payload.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, ''),
          industry: payload.industry,
          brand_description: payload.brand_description,
          target_audience: payload.target_audience,
          website_url: payload.website_url
        };
        return of(mockWs);
      }),
      tap(newWs => {
        this.workspacesListSignal.update(list => [...list, newWs]);
        this.switchWorkspace(newWs);
      })
    );
  }

  updateActiveWorkspaceDetails(updates: Partial<Workspace>): void {
    const current = this.activeWorkspaceSignal();
    const updated: Workspace = {
      ...current,
      ...updates,
      settings: {
        ...current.settings,
        ...updates.settings
      }
    };
    this.activeWorkspaceSignal.set(updated);
    this.workspacesListSignal.update(list =>
      list.map(w => (w.id === updated.id ? updated : w))
    );
  }

  switchWorkspace(workspace: Workspace): void {
    this.activeWorkspaceSignal.set(workspace);
    this.authService.updateActiveWorkspace(workspace.id);
  }
}
