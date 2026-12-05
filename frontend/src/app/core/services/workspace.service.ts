import { Injectable, signal, computed, effect } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  Workspace,
  WorkspaceCreateRequest,
  WorkspaceUpdateRequest,
  WorkspaceMemory,
  WorkspaceMemoryCreateRequest
} from '../../models';
import { AuthService } from './auth.service';

const EMPTY_WORKSPACE: Workspace = {
  id: '',
  owner_id: '',
  name: 'My Workspace',
  slug: ''
};

@Injectable({
  providedIn: 'root'
})
export class WorkspaceService {
  private activeWorkspaceSignal = signal<Workspace>(EMPTY_WORKSPACE);
  private workspacesListSignal = signal<Workspace[]>([]);

  readonly activeWorkspace = computed(() => this.activeWorkspaceSignal());
  readonly allWorkspaces = computed(() => this.workspacesListSignal());

  private readonly workspacesUrl = `${environment.apiBaseUrl}/workspaces`;

  constructor(
    private http: HttpClient,
    private authService: AuthService
  ) {
    if (typeof window !== 'undefined') {
      effect(
        () => {
          const authed = this.authService.isAuthenticated();
          if (authed && typeof this.http?.get === 'function') {
            this.loadWorkspaces().subscribe({ error: () => {} });
          } else if (!authed) {
            this.workspacesListSignal.set([]);
            this.activeWorkspaceSignal.set(EMPTY_WORKSPACE);
          }
        },
        { allowSignalWrites: true }
      );
    }
  }

  loadWorkspaces(): Observable<Workspace[]> {
    return this.http.get<Workspace[]>(`${this.workspacesUrl}/`).pipe(
      tap(list => {
        const safeList = Array.isArray(list) ? list : [];
        this.workspacesListSignal.set(safeList);
        if (safeList.length > 0) {
          const preferredId = this.authService.currentUser()?.current_active_workspace_id;
          const match =
            safeList.find(w => w.id === preferredId) ||
            safeList.find(w => w.id === this.activeWorkspaceSignal().id) ||
            safeList[0];
          this.activeWorkspaceSignal.set(match);
          if (match.id && match.id !== preferredId) {
            this.authService.updateActiveWorkspace(match.id);
          }
        } else {
          this.activeWorkspaceSignal.set(EMPTY_WORKSPACE);
        }
      })
    );
  }

  getWorkspaces(): Observable<Workspace[]> {
    return this.loadWorkspaces();
  }

  getWorkspace(id: string): Observable<Workspace> {
    return this.http.get<Workspace>(`${this.workspacesUrl}/${id}`);
  }

  createWorkspace(payload: WorkspaceCreateRequest): Observable<Workspace> {
    return this.http.post<Workspace>(`${this.workspacesUrl}/`, payload).pipe(
      tap(newWs => {
        this.workspacesListSignal.update(list => [...list, newWs]);
        this.switchWorkspace(newWs);
      })
    );
  }

  updateWorkspace(id: string, payload: WorkspaceUpdateRequest): Observable<Workspace> {
    return this.http.patch<Workspace>(`${this.workspacesUrl}/${id}`, payload).pipe(
      tap(updated => {
        this.workspacesListSignal.update(list => list.map(w => (w.id === id ? updated : w)));
        if (this.activeWorkspaceSignal().id === id) {
          this.activeWorkspaceSignal.set(updated);
        }
      })
    );
  }

  deleteWorkspace(id: string): Observable<{ message?: string }> {
    return this.http.delete<{ message?: string }>(`${this.workspacesUrl}/${id}`).pipe(
      tap(() => {
        this.workspacesListSignal.update(list => list.filter(w => w.id !== id));
        const remaining = this.workspacesListSignal();
        if (this.activeWorkspaceSignal().id === id) {
          if (remaining.length > 0) {
            this.switchWorkspace(remaining[0]);
          } else {
            this.activeWorkspaceSignal.set(EMPTY_WORKSPACE);
          }
        }
      })
    );
  }

  switchWorkspace(workspace: Workspace): void {
    this.activeWorkspaceSignal.set(workspace);
    this.authService.updateActiveWorkspace(workspace.id);
    if (workspace.id && typeof this.http?.post === 'function') {
      this.authService.switchWorkspace(workspace.id).subscribe({ error: () => {} });
    }
  }

  getMemories(workspaceId: string): Observable<WorkspaceMemory[]> {
    return this.http.get<WorkspaceMemory[]>(`${this.workspacesUrl}/${workspaceId}/memories`);
  }

  addMemory(workspaceId: string, payload: WorkspaceMemoryCreateRequest): Observable<WorkspaceMemory> {
    return this.http.post<WorkspaceMemory>(`${this.workspacesUrl}/${workspaceId}/memories`, payload);
  }

  deleteMemory(workspaceId: string, memoryId: string): Observable<{ message?: string }> {
    return this.http.delete<{ message?: string }>(`${this.workspacesUrl}/${workspaceId}/memories/${memoryId}`);
  }
}
