import { Injectable, computed, signal } from '@angular/core';
import { User } from '../../models';
import { generateUserAvatarSvg } from './auth.service';

export type AuthEventType = 'SIGN_IN' | 'REGISTER' | 'GOOGLE_AUTH' | 'BLOCKED_LOGIN' | 'SIGN_OUT';

export interface AuthActivityLog {
  id: string;
  timestamp: string;
  email: string;
  fullName: string;
  eventType: AuthEventType;
  status: 'SUCCESS' | 'BLOCKED';
  ipAddress: string;
  device: string;
  detail: string;
}

export interface PageTrafficStat {
  route: string;
  label: string;
  views: number;
  uniqueVisitors: number;
  avgTimeLabel: string;
}

export interface ManagedUserRecord {
  id: string;
  fullName: string;
  email: string;
  avatarUrl: string;
  role: 'ADMIN' | 'USER';
  status: 'ACTIVE' | 'SUSPENDED';
  workspaceName: string;
  planTier: string;
  lastSeen: string;
  signInCount: number;
}

export interface SiteControlConfig {
  maintenanceMode: boolean;
  allowPublicSignup: boolean;
  allowAgentHiring: boolean;
  strictHitlEnforcement: boolean;
  defaultSeatPriceUsd: number;
  maxVaultStorageMb: number;
  announcementEnabled: boolean;
  announcementMessage: string;
}

export interface AdminAuditEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  target: string;
}

export interface AdminSystemSettings {
  defaultLlmModel: string;
  embeddingModel: string;
  ragTopK: number;
  cosineThreshold: number;
  logRetentionDays: string;
  enforceStrongPasswords: boolean;
  autoBlockRepeatedFailures: boolean;
  maxFailedLoginAttempts: number;
  masterApiKey: string;
}

export interface AgentRagFile {
  id: string;
  catalogId: string;
  filename: string;
  mimeType: string;
  sizeBytes: number;
  chunksCount: number;
  uploadedAt: string;
  uploadedBy: string;
}

export interface AgentUsageMetrics {
  catalogId: string;
  usedByEmails: string[];
  hiredByEmails: string[];
  totalInteractions: number;
  lastUsedAt?: string;
}

const ROUTE_LABELS: Record<string, string> = {
  '/': 'Landing Page',
  '/landing': 'Landing Page',
  '/marketplace': 'Agent Marketplace',
  '/pricing': 'Commercial Pricing',
  '/how-it-works': 'How It Works',
  '/auth/login': 'Sign In Page',
  '/auth/register': 'Registration Page',
  '/onboarding': 'Workspace Onboarding',
  '/employees': 'My Workforce',
  '/chat': '1-on-1 Chat Studio',
  '/knowledge-base': 'Knowledge Base',
  '/deliverables': 'Deliverables Hub',
  '/integrations': 'Integrations',
  '/workspaces': 'Workspace Settings',
  '/billing': 'Billing & Quotas'
};

@Injectable({
  providedIn: 'root'
})
export class AdminService {
  // Real non-inflating visitor & route telemetry (admin routes and back-and-forth clicks are not double-counted)
  private readonly uniqueVisitorKeysSignal = signal<Set<string>>(new Set());
  private readonly visitedRouteKeys = new Set<string>();
  private readonly routeStatsSignal = signal<PageTrafficStat[]>([]);
  private readonly authLogsSignal = signal<AuthActivityLog[]>([]);

  // Starts with ONLY the dedicated Platform Administrator account
  private readonly managedUsersSignal = signal<ManagedUserRecord[]>([
    {
      id: 'usr_admin_root',
      fullName: 'Platform Administrator',
      email: 'admin',
      avatarUrl: generateUserAvatarSvg('Platform Administrator', 'admin'),
      role: 'ADMIN',
      status: 'ACTIVE',
      workspaceName: 'Root System',
      planTier: 'ADMIN',
      lastSeen: 'Not signed in yet',
      signInCount: 0
    }
  ]);

  private readonly siteConfigSignal = signal<SiteControlConfig>({
    maintenanceMode: false,
    allowPublicSignup: true,
    allowAgentHiring: true,
    strictHitlEnforcement: true,
    defaultSeatPriceUsd: 5,
    maxVaultStorageMb: 500,
    announcementEnabled: false,
    announcementMessage: 'Platform operating nominally. All ChromaDB Vector Vaults & AI specialists online.'
  });

  // 6 Agents Control State (Enable/Pause, Per-Agent RAG files, Per-Agent Usage)
  private readonly agentEnabledMapSignal = signal<Record<string, boolean>>({
    cat_alex_01: true,
    cat_nora_02: true,
    cat_karim_03: true,
    cat_tarek_04: true,
    cat_salma_05: true,
    cat_youssef_06: true
  });

  private readonly agentRagFilesSignal = signal<AgentRagFile[]>([]);
  private readonly agentUsageMapSignal = signal<Record<string, AgentUsageMetrics>>({});
  private readonly auditTrailSignal = signal<AdminAuditEntry[]>([]);

  private readonly systemSettingsSignal = signal<AdminSystemSettings>({
    defaultLlmModel: 'claude-3-7-sonnet-enterprise',
    embeddingModel: 'text-embedding-3-small',
    ragTopK: 5,
    cosineThreshold: 0.82,
    logRetentionDays: '90 Days',
    enforceStrongPasswords: true,
    autoBlockRepeatedFailures: true,
    maxFailedLoginAttempts: 5,
    masterApiKey: 'mwz_admin_sys_72a4f91e08c24d6b91f3e072a1c9'
  });

  readonly totalVisitors = computed(() => this.uniqueVisitorKeysSignal().size);
  readonly totalPageViews = computed(() =>
    this.routeStatsSignal().reduce((sum, r) => sum + r.views, 0)
  );
  readonly sessionPageHits = computed(() => this.routeStatsSignal().length);
  readonly activeOnlineNow = computed(() => (this.uniqueVisitorKeysSignal().size > 0 ? 1 : 0));
  readonly routeStats = this.routeStatsSignal.asReadonly();
  readonly authLogs = this.authLogsSignal.asReadonly();
  readonly managedUsers = this.managedUsersSignal.asReadonly();
  readonly siteConfig = this.siteConfigSignal.asReadonly();
  readonly auditTrail = this.auditTrailSignal.asReadonly();
  readonly agentEnabledMap = this.agentEnabledMapSignal.asReadonly();
  readonly agentRagFiles = this.agentRagFilesSignal.asReadonly();
  readonly agentUsageMap = this.agentUsageMapSignal.asReadonly();
  readonly systemSettings = this.systemSettingsSignal.asReadonly();

  readonly totalSignInsCount = computed(
    () =>
      this.authLogsSignal().filter(
        l => (l.eventType === 'SIGN_IN' || l.eventType === 'GOOGLE_AUTH') && l.email !== 'admin'
      ).length
  );
  readonly totalRegistrationsCount = computed(
    () => this.authLogsSignal().filter(l => l.eventType === 'REGISTER').length
  );
  readonly blockedLoginCount = computed(
    () => this.authLogsSignal().filter(l => l.status === 'BLOCKED').length
  );

  readonly totalRagFilesCount = computed(() => this.agentRagFilesSignal().length);
  readonly totalAgentUsersCount = computed(() => {
    const uniqueUsers = new Set<string>();
    Object.values(this.agentUsageMapSignal()).forEach(m => {
      m.usedByEmails.forEach(email => uniqueUsers.add(email));
    });
    return uniqueUsers.size;
  });

  private readonly suspendedEmails = new Set<string>();
  private activeSessionEmail = '';
  private readonly ADMIN_STATE_KEY = 'mwz_admin_state';

  constructor() {
    this.restoreState();
  }

  private get storage(): Storage | null {
    try {
      return typeof window !== 'undefined' && typeof window.localStorage !== 'undefined'
        ? window.localStorage
        : null;
    } catch {
      return null;
    }
  }

  private restoreState(): void {
    const store = this.storage;
    if (!store) return;

    try {
      const userRaw = store.getItem('mwz_auth_user');
      if (userRaw) {
        const u = JSON.parse(userRaw) as { email?: string };
        if (u?.email) this.activeSessionEmail = u.email.toLowerCase();
      }

      const raw = store.getItem(this.ADMIN_STATE_KEY);
      if (!raw) return;
      const data = JSON.parse(raw);

      if (Array.isArray(data.uniqueVisitors)) {
        this.uniqueVisitorKeysSignal.set(new Set(data.uniqueVisitors));
      }
      if (Array.isArray(data.visitedRoutes)) {
        data.visitedRoutes.forEach((k: string) => this.visitedRouteKeys.add(k));
      }
      if (Array.isArray(data.routeStats)) this.routeStatsSignal.set(data.routeStats);
      if (Array.isArray(data.authLogs)) this.authLogsSignal.set(data.authLogs);
      if (Array.isArray(data.managedUsers) && data.managedUsers.length > 0) {
        const restored = (data.managedUsers as ManagedUserRecord[]).map(u =>
          u.email.toLowerCase() === 'admin'
            ? { ...u, role: 'ADMIN' as const, status: 'ACTIVE' as const }
            : u
        );
        this.managedUsersSignal.set(restored);
      }
      if (data.siteConfig) this.siteConfigSignal.set(data.siteConfig);
      if (data.agentEnabledMap) this.agentEnabledMapSignal.set(data.agentEnabledMap);
      if (Array.isArray(data.agentRagFiles)) this.agentRagFilesSignal.set(data.agentRagFiles);
      if (data.agentUsageMap) this.agentUsageMapSignal.set(data.agentUsageMap);
      if (Array.isArray(data.auditTrail)) this.auditTrailSignal.set(data.auditTrail);
      if (data.systemSettings) this.systemSettingsSignal.set(data.systemSettings);
      if (Array.isArray(data.suspendedEmails)) {
        data.suspendedEmails.forEach((e: string) => this.suspendedEmails.add(e));
      }
    } catch {
      // Ignore malformed cache safely
    }
  }

  private saveState(): void {
    const store = this.storage;
    if (!store) return;
    try {
      const payload = {
        uniqueVisitors: Array.from(this.uniqueVisitorKeysSignal()),
        visitedRoutes: Array.from(this.visitedRouteKeys),
        routeStats: this.routeStatsSignal(),
        authLogs: this.authLogsSignal(),
        managedUsers: this.managedUsersSignal(),
        siteConfig: this.siteConfigSignal(),
        agentEnabledMap: this.agentEnabledMapSignal(),
        agentRagFiles: this.agentRagFilesSignal(),
        agentUsageMap: this.agentUsageMapSignal(),
        auditTrail: this.auditTrailSignal(),
        systemSettings: this.systemSettingsSignal(),
        suspendedEmails: Array.from(this.suspendedEmails)
      };
      store.setItem(this.ADMIN_STATE_KEY, JSON.stringify(payload));
    } catch {
      // Ignore quota errors cleanly
    }
  }

  trackPageVisit(rawUrl: string): void {
    const cleanRoute = (rawUrl || '/').split('?')[0] || '/';

    // Do not count admin dashboard internal navigation or admin user browsing as public site traffic
    if (cleanRoute.startsWith('/admin') || this.activeSessionEmail === 'admin') {
      return;
    }

    const visitorIdentity = this.activeSessionEmail || 'anonymous_visitor';
    this.uniqueVisitorKeysSignal.update(set => {
      if (set.has(visitorIdentity)) return set;
      const next = new Set(set);
      next.add(visitorIdentity);
      return next;
    });

    // Deduplicate route hits per visitor so going back and forth between pages does not create fake inflated counts
    const routeVisitorKey = `${visitorIdentity}::${cleanRoute}`;
    if (this.visitedRouteKeys.has(routeVisitorKey)) {
      return;
    }
    this.visitedRouteKeys.add(routeVisitorKey);

    this.routeStatsSignal.update(stats => {
      const idx = stats.findIndex(s => s.route === cleanRoute);
      if (idx === -1) {
        return [
          ...stats,
          {
            route: cleanRoute,
            label: ROUTE_LABELS[cleanRoute] || cleanRoute.replace(/^\//, '').replace(/\//g, ' / ') || 'Home',
            views: 1,
            uniqueVisitors: 1,
            avgTimeLabel: 'Visited'
          }
        ];
      }
      return stats.map((item, i) =>
        i === idx
          ? {
              ...item,
              views: item.views + 1,
              uniqueVisitors: item.uniqueVisitors + 1
            }
          : item
      );
    });
    this.saveState();
  }

  recordAuthEvent(params: {
    email: string;
    fullName: string;
    eventType: AuthEventType;
    status: 'SUCCESS' | 'BLOCKED';
    detail: string;
    workspaceName?: string;
  }): void {
    const cleanEmail = (params.email || '').trim().toLowerCase();

    if (params.status === 'SUCCESS' && params.eventType === 'SIGN_OUT') {
      this.activeSessionEmail = '';
    } else if (params.status === 'SUCCESS' && cleanEmail) {
      this.activeSessionEmail = cleanEmail;
      if (cleanEmail !== 'admin') {
        this.uniqueVisitorKeysSignal.update(set => {
          const next = new Set(set);
          // Upgrade initial anonymous_visitor key to the signed-in user's real email so 1 person stays 1 visitor
          next.delete('anonymous_visitor');
          next.add(cleanEmail);
          return next;
        });
      }
    }

    const entry: AuthActivityLog = {
      id: `auth_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      timestamp: new Date().toISOString(),
      email: params.email || 'unknown',
      fullName: params.fullName || 'Guest User',
      eventType: params.eventType,
      status: params.status,
      ipAddress: 'Local Session',
      device: this.detectBrowserLabel(),
      detail: params.detail
    };
    this.authLogsSignal.update(list => [entry, ...list]);

    if (params.status === 'SUCCESS' && cleanEmail && params.eventType !== 'SIGN_OUT') {
      this.upsertManagedUser({
        email: cleanEmail,
        fullName: params.fullName,
        workspaceName: params.workspaceName,
        isSignInEvent: true
      });
    }
    this.saveState();
  }

  upsertManagedUser(params: {
    email: string;
    fullName: string;
    workspaceName?: string;
    userObj?: User;
    isSignInEvent?: boolean;
  }): void {
    const normalized = params.email.trim().toLowerCase();
    if (!normalized) return;

    this.managedUsersSignal.update(users => {
      const idx = users.findIndex(u => u.email.toLowerCase() === normalized);
      if (idx >= 0) {
        return users.map((u, i) =>
          i === idx
            ? {
                ...u,
                fullName: params.fullName || u.fullName,
                workspaceName: params.workspaceName || u.workspaceName,
                lastSeen: 'Just now',
                signInCount: params.isSignInEvent ? u.signInCount + 1 : u.signInCount
              }
            : u
        );
      }

      const newRec: ManagedUserRecord = {
        id: params.userObj?.id || `usr_${Date.now()}`,
        fullName: params.fullName || 'Workspace Owner',
        email: normalized,
        avatarUrl: params.userObj?.avatar_url || generateUserAvatarSvg(params.fullName || normalized, normalized),
        role: params.userObj?.role || (normalized === 'admin' ? 'ADMIN' : 'USER'),
        status: this.suspendedEmails.has(normalized) ? 'SUSPENDED' : 'ACTIVE',
        workspaceName: params.workspaceName || 'Acme Corp',
        planTier: 'PAY_AS_YOU_HIRE',
        lastSeen: 'Just now',
        signInCount: params.isSignInEvent ? 1 : 0
      };
      return [newRec, ...users];
    });
    this.saveState();
  }

  isAgentEnabled(catalogId: string): boolean {
    return this.agentEnabledMapSignal()[catalogId] ?? true;
  }

  toggleAgentEnabled(catalogId: string, agentName: string, actorEmail: string): boolean {
    const nextState = !this.isAgentEnabled(catalogId);
    this.agentEnabledMapSignal.update(map => ({
      ...map,
      [catalogId]: nextState
    }));
    this.appendAudit(
      actorEmail,
      `${nextState ? 'Activated' : 'Paused'} AI Agent ${agentName}`,
      catalogId
    );
    return nextState;
  }

  uploadRagFileForAgent(catalogId: string, agentName: string, file: File, uploadedBy: string): AgentRagFile {
    const estimatedChunks = Math.max(8, Math.round(file.size / 1400));
    const entry: AgentRagFile = {
      id: `rag_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      catalogId,
      filename: file.name,
      mimeType: file.type || 'application/octet-stream',
      sizeBytes: file.size,
      chunksCount: estimatedChunks,
      uploadedAt: new Date().toISOString(),
      uploadedBy: uploadedBy || 'admin'
    };

    this.agentRagFilesSignal.update(list => [entry, ...list]);
    this.appendAudit(
      uploadedBy,
      `Uploaded RAG knowledge file "${file.name}" (${estimatedChunks} chunks) for ${agentName}`,
      catalogId
    );
    return entry;
  }

  removeAgentRagFile(fileId: string, actorEmail: string): AgentRagFile | null {
    const target = this.agentRagFilesSignal().find(f => f.id === fileId) || null;
    if (!target) return null;
    this.agentRagFilesSignal.update(list => list.filter(f => f.id !== fileId));
    this.appendAudit(actorEmail, `Removed RAG file "${target.filename}"`, target.catalogId);
    return target;
  }

  getRagFilesForAgent(catalogId: string): AgentRagFile[] {
    return this.agentRagFilesSignal().filter(f => f.catalogId === catalogId);
  }

  recordAgentUsage(catalogId: string, userEmail: string, action: 'HIRE' | 'CHAT'): void {
    const cleanEmail = (userEmail || '').trim().toLowerCase();
    if (!catalogId || !cleanEmail || cleanEmail === 'admin') return;

    this.agentUsageMapSignal.update(map => {
      const existing = map[catalogId] || {
        catalogId,
        usedByEmails: [],
        hiredByEmails: [],
        totalInteractions: 0
      };
      const usedSet = new Set(existing.usedByEmails);
      usedSet.add(cleanEmail);

      const hiredSet = new Set(existing.hiredByEmails);
      if (action === 'HIRE') {
        hiredSet.add(cleanEmail);
      }

      return {
        ...map,
        [catalogId]: {
          catalogId,
          usedByEmails: Array.from(usedSet),
          hiredByEmails: Array.from(hiredSet),
          totalInteractions: existing.totalInteractions + 1,
          lastUsedAt: new Date().toISOString()
        }
      };
    });
    this.saveState();
  }

  getUsageForAgent(catalogId: string): AgentUsageMetrics {
    return (
      this.agentUsageMapSignal()[catalogId] || {
        catalogId,
        usedByEmails: [],
        hiredByEmails: [],
        totalInteractions: 0
      }
    );
  }

  isEmailSuspended(email: string): boolean {
    return this.suspendedEmails.has((email || '').trim().toLowerCase());
  }

  toggleUserStatus(userId: string, actorEmail: string): ManagedUserRecord | null {
    let updated: ManagedUserRecord | null = null;
    this.managedUsersSignal.update(users =>
      users.map(u => {
        if (u.id !== userId) return u;
        const nextStatus = u.status === 'ACTIVE' ? 'SUSPENDED' : 'ACTIVE';
        if (nextStatus === 'SUSPENDED') {
          this.suspendedEmails.add(u.email.toLowerCase());
        } else {
          this.suspendedEmails.delete(u.email.toLowerCase());
        }
        updated = { ...u, status: nextStatus };
        return updated;
      })
    );
    if (updated) {
      const rec = updated as ManagedUserRecord;
      this.appendAudit(actorEmail, `${rec.status === 'SUSPENDED' ? 'Suspended' : 'Activated'} user account`, rec.email);
    }
    return updated;
  }

  toggleUserRole(userId: string, actorEmail: string): ManagedUserRecord | null {
    let updated: ManagedUserRecord | null = null;
    this.managedUsersSignal.update(users =>
      users.map(u => {
        if (u.id !== userId) return u;
        if (u.id === 'usr_admin_root' || u.email.toLowerCase() === 'admin') {
          return u;
        }
        const nextRole = u.role === 'ADMIN' ? 'USER' : 'ADMIN';
        updated = { ...u, role: nextRole };
        return updated;
      })
    );
    if (updated) {
      const rec = updated as ManagedUserRecord;
      this.appendAudit(actorEmail, `Changed role to ${rec.role}`, rec.email);
    }
    return updated;
  }

  removeManagedUser(userId: string, actorEmail: string): string | null {
    const target = this.managedUsersSignal().find(u => u.id === userId);
    if (!target) return null;
    this.managedUsersSignal.update(users => users.filter(u => u.id !== userId));
    this.appendAudit(actorEmail, 'Removed user from tenant directory', target.email);
    return target.email;
  }

  updateSiteControls(patch: Partial<SiteControlConfig>, actorEmail: string, auditSummary: string): void {
    this.siteConfigSignal.update(cfg => ({ ...cfg, ...patch }));
    this.appendAudit(actorEmail, auditSummary, 'Platform Site Controls');
  }

  clearAuditLogs(actorEmail: string): void {
    this.authLogsSignal.set([]);
    this.appendAudit(actorEmail, 'Cleared historical authentication log buffer', 'Auth Ledger');
  }

  updateSystemSettings(patch: Partial<AdminSystemSettings>, actorEmail: string, auditSummary: string): void {
    this.systemSettingsSignal.update(s => ({ ...s, ...patch }));
    this.appendAudit(actorEmail, auditSummary, 'Admin System Settings');
  }

  rotateMasterApiKey(actorEmail: string): string {
    const rand =
      Math.random().toString(16).slice(2, 14) + Math.random().toString(16).slice(2, 14);
    const nextKey = `mwz_admin_sys_${rand}`;
    this.systemSettingsSignal.update(s => ({ ...s, masterApiKey: nextKey }));
    this.appendAudit(actorEmail, 'Rotated Admin Master System Key', 'Admin System Settings');
    return nextKey;
  }

  syncManagedUserIdentity(oldEmail: string, updatedUser: User): void {
    const prevKey = (oldEmail || '').toLowerCase();
    this.managedUsersSignal.update(users =>
      users.map(u =>
        u.email.toLowerCase() === prevKey
          ? {
              ...u,
              fullName: updatedUser.full_name,
              email: updatedUser.email,
              avatarUrl: updatedUser.avatar_url || u.avatarUrl
            }
          : u
      )
    );
    this.appendAudit(updatedUser.email, 'Updated Admin profile credentials', updatedUser.email);
  }

  private appendAudit(actor: string, action: string, target: string): void {
    const entry: AdminAuditEntry = {
      id: `aud_${Date.now()}_${Math.random().toString(36).slice(2, 5)}`,
      timestamp: new Date().toISOString(),
      actor: actor || 'Administrator',
      action,
      target
    };
    this.auditTrailSignal.update(list => [entry, ...list]);
    this.saveState();
  }

  private detectBrowserLabel(): string {
    if (typeof navigator === 'undefined') return 'Web Browser';
    const ua = navigator.userAgent;
    if (ua.includes('Edg')) return 'Edge • Windows';
    if (ua.includes('Chrome')) return 'Chrome • Desktop';
    if (ua.includes('Firefox')) return 'Firefox • Desktop';
    if (ua.includes('Safari')) return 'Safari • macOS';
    return 'Modern Web Browser';
  }
}
