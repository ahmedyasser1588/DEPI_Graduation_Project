import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import { User, UserLoginRequest, UserRegisterRequest, AuthResponse } from '../../models';
import { AdminService } from './admin.service';

const AVATAR_PALETTES = [
  ['#4F46E5', '#6366F1'],
  ['#0D9488', '#14B8A6'],
  ['#2563EB', '#3B82F6'],
  ['#7C3AED', '#8B5CF6'],
  ['#059669', '#10B981']
];

export function deriveNameFromEmail(email: string): string {
  const local = (email || '').split('@')[0] || 'Founder';
  const parts = local
    .replace(/[._-]+/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return 'Founder';
  return parts
    .map(p => p.charAt(0).toUpperCase() + p.slice(1).toLowerCase())
    .join(' ');
}

export function getInitials(name: string): string {
  const words = (name || '').trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return 'U';
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0].charAt(0) + words[words.length - 1].charAt(0)).toUpperCase();
}

export function generateUserAvatarSvg(name: string, seed: string): string {
  const initials = getInitials(name);
  let hash = 0;
  for (let i = 0; i < seed.length; i++) {
    hash = seed.charCodeAt(i) + ((hash << 5) - hash);
  }
  const [c1, c2] = AVATAR_PALETTES[Math.abs(hash) % AVATAR_PALETTES.length];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="${c1}"/><stop offset="100%" stop-color="${c2}"/></linearGradient></defs>
    <rect width="96" height="96" rx="22" fill="url(#g)"/>
    <text x="50%" y="53%" dominant-baseline="middle" text-anchor="middle" fill="#ffffff" font-family="Inter, Arial, sans-serif" font-size="34" font-weight="700">${initials}</text>
  </svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

export const DEDICATED_ADMIN_EMAIL = 'admin';
export const DEDICATED_ADMIN_PASSWORD = 'Admin@123';

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private tokenSignal = signal<string | null>(null);
  private currentUserSignal = signal<User | null>(null);
  private registeredUsers = new Map<string, { user: User; password?: string }>();

  private readonly TOKEN_KEY = 'mwz_auth_token';
  private readonly USER_KEY = 'mwz_auth_user';
  private readonly REGISTRY_KEY = 'mwz_registered_users';

  readonly token = computed(() => this.tokenSignal());
  readonly currentUser = computed(() => this.currentUserSignal());
  readonly isAuthenticated = computed(() => !!this.tokenSignal());
  readonly isAdmin = computed(() => this.currentUserSignal()?.role === 'ADMIN');
  readonly userInitials = computed(() => getInitials(this.currentUserSignal()?.full_name || 'Guest'));
  readonly userAvatarUrl = computed(() => {
    const user = this.currentUserSignal();
    if (!user) return generateUserAvatarSvg('Guest', 'guest');
    return user.avatar_url || generateUserAvatarSvg(user.full_name, user.email);
  });

  private readonly authUrl = `${environment.apiBaseUrl}/auth`;
  private readonly adminService = inject(AdminService);

  constructor(private http: HttpClient) {
    this.seedAdminAccount();
    this.restoreSessionFromStorage();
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

  private restoreSessionFromStorage(): void {
    const store = this.storage;
    if (!store) return;

    try {
      const rawRegistry = store.getItem(this.REGISTRY_KEY);
      if (rawRegistry) {
        const parsed = JSON.parse(rawRegistry) as Array<[string, { user: User; password?: string }]>;
        for (const [k, v] of parsed) {
          if (k && v?.user) {
            const restoredUser: User =
              k === DEDICATED_ADMIN_EMAIL ? { ...v.user, role: 'ADMIN', is_active: true } : v.user;
            this.registeredUsers.set(k, { ...v, user: restoredUser });
          }
        }
      }

      const savedToken = store.getItem(this.TOKEN_KEY);
      const savedUserRaw = store.getItem(this.USER_KEY);
      if (savedToken && savedUserRaw) {
        const savedUser = JSON.parse(savedUserRaw) as User;
        if (savedUser?.email) {
          const normalized = savedUser.email.toLowerCase() === DEDICATED_ADMIN_EMAIL
            ? { ...savedUser, role: 'ADMIN' as const, is_active: true }
            : savedUser;
          this.tokenSignal.set(savedToken);
          this.currentUserSignal.set(normalized);
          this.persistSession();
        }
      }
    } catch {
      // Ignore malformed storage entries safely
    }
  }

  private persistSession(): void {
    const store = this.storage;
    if (!store) return;
    try {
      const token = this.tokenSignal();
      const user = this.currentUserSignal();
      if (token && user) {
        store.setItem(this.TOKEN_KEY, token);
        store.setItem(this.USER_KEY, JSON.stringify(user));
      } else {
        store.removeItem(this.TOKEN_KEY);
        store.removeItem(this.USER_KEY);
      }
      store.setItem(this.REGISTRY_KEY, JSON.stringify(Array.from(this.registeredUsers.entries())));
    } catch {
      // Ignore quota / security errors cleanly
    }
  }

  private seedAdminAccount(): void {
    const adminUser: User = {
      id: 'usr_admin_root',
      email: DEDICATED_ADMIN_EMAIL,
      full_name: 'Platform Administrator',
      avatar_url: generateUserAvatarSvg('Platform Administrator', DEDICATED_ADMIN_EMAIL),
      role: 'ADMIN',
      is_active: true,
      current_active_workspace_id: '67493a1f9e2b1a001c234567'
    };
    this.registeredUsers.set(DEDICATED_ADMIN_EMAIL, {
      user: adminUser,
      password: DEDICATED_ADMIN_PASSWORD
    });
  }

  login(credentials: UserLoginRequest): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${this.authUrl}/login`, credentials).pipe(
      tap(res => {
        const avatar = res.user.avatar_url || generateUserAvatarSvg(res.user.full_name, res.user.email);
        const resolvedRole: 'ADMIN' | 'USER' =
          res.user.role || (res.user.email.toLowerCase() === DEDICATED_ADMIN_EMAIL ? 'ADMIN' : 'USER');
        const enrichedUser: User = { ...res.user, role: resolvedRole, avatar_url: avatar };
        this.registeredUsers.set(enrichedUser.email.toLowerCase(), {
          user: enrichedUser,
          password: credentials.password
        });
        this.tokenSignal.set(res.access_token);
        this.currentUserSignal.set(enrichedUser);
        this.persistSession();
        this.adminService.recordAuthEvent({
          email: enrichedUser.email,
          fullName: enrichedUser.full_name,
          eventType: 'SIGN_IN',
          status: 'SUCCESS',
          detail: resolvedRole === 'ADMIN' ? 'Administrator signed in' : 'Authenticated via credentials'
        });
      })
    );
  }

  register(payload: UserRegisterRequest): Observable<User> {
    return this.http.post<User>(`${this.authUrl}/register`, payload).pipe(
      tap(user => {
        const avatar = user.avatar_url || generateUserAvatarSvg(user.full_name, user.email);
        const enrichedUser: User = { ...user, role: user.role || 'USER', avatar_url: avatar };
        this.registeredUsers.set(enrichedUser.email.toLowerCase(), {
          user: enrichedUser,
          password: payload.password
        });
        this.currentUserSignal.set(enrichedUser);
        this.tokenSignal.set(`jwt_session_${Date.now()}`);
        this.persistSession();
        this.adminService.recordAuthEvent({
          email: enrichedUser.email,
          fullName: enrichedUser.full_name,
          eventType: 'REGISTER',
          status: 'SUCCESS',
          workspaceName: payload.workspace_name,
          detail: `Created new account & workspace "${payload.workspace_name || 'Workspace'}"`
        });
      })
    );
  }

  logout(): void {
    const active = this.currentUserSignal();
    if (active) {
      this.adminService.recordAuthEvent({
        email: active.email,
        fullName: active.full_name,
        eventType: 'SIGN_OUT',
        status: 'SUCCESS',
        detail: 'User closed session'
      });
    }
    this.tokenSignal.set(null);
    this.currentUserSignal.set(null);
    this.persistSession();
  }

  /**
   * Verify login against accounts registered in this session when backend is offline.
   * Rejects unregistered emails, suspended accounts, or mismatched passwords cleanly.
   */
  attemptOfflineLogin(
    email: string,
    password: string
  ): { ok: true; user: User } | { ok: false; reason: 'NOT_REGISTERED' | 'INVALID_PASSWORD' | 'SUSPENDED' } {
    const normalizedEmail = (email || '').trim().toLowerCase();
    const record = this.registeredUsers.get(normalizedEmail);
    if (!record) {
      this.adminService.recordAuthEvent({
        email: normalizedEmail,
        fullName: deriveNameFromEmail(normalizedEmail),
        eventType: 'BLOCKED_LOGIN',
        status: 'BLOCKED',
        detail: 'Blocked sign-in attempt for unregistered email'
      });
      return { ok: false, reason: 'NOT_REGISTERED' };
    }
    if (this.adminService.isEmailSuspended(normalizedEmail)) {
      this.adminService.recordAuthEvent({
        email: normalizedEmail,
        fullName: record.user.full_name,
        eventType: 'BLOCKED_LOGIN',
        status: 'BLOCKED',
        detail: 'Blocked sign-in for administrator-suspended account'
      });
      return { ok: false, reason: 'SUSPENDED' };
    }
    if (record.password && record.password !== password) {
      this.adminService.recordAuthEvent({
        email: normalizedEmail,
        fullName: record.user.full_name,
        eventType: 'BLOCKED_LOGIN',
        status: 'BLOCKED',
        detail: 'Incorrect password rejected'
      });
      return { ok: false, reason: 'INVALID_PASSWORD' };
    }
    this.tokenSignal.set(`mock_dev_jwt_${Date.now()}`);
    this.currentUserSignal.set(record.user);
    this.persistSession();
    this.adminService.recordAuthEvent({
      email: record.user.email,
      fullName: record.user.full_name,
      eventType: 'SIGN_IN',
      status: 'SUCCESS',
      detail: 'Signed in with registered credentials'
    });
    return { ok: true, user: record.user };
  }

  isEmailRegistered(email: string): boolean {
    return this.registeredUsers.has((email || '').trim().toLowerCase());
  }

  /**
   * Register and activate an in-memory user session matching the entered email & name,
   * automatically updating displayed account name, email, and personalized avatar.
   */
  setDevFallbackSession(
    email: string,
    fullName?: string,
    password?: string,
    eventType: 'REGISTER' | 'SIGN_IN' | 'GOOGLE_AUTH' = 'REGISTER',
    workspaceName?: string
  ): void {
    const normalizedEmail = (email || 'founder@mowuzzuf.ai').trim().toLowerCase();
    const existing = this.registeredUsers.get(normalizedEmail);
    const resolvedName = fullName?.trim() || existing?.user.full_name || deriveNameFromEmail(normalizedEmail);
    const resolvedRole: 'ADMIN' | 'USER' =
      existing?.user.role || (normalizedEmail === DEDICATED_ADMIN_EMAIL ? 'ADMIN' : 'USER');
    const resolvedUser: User = {
      id: existing?.user.id || `usr_${Date.now()}`,
      email: normalizedEmail,
      full_name: resolvedName,
      avatar_url: generateUserAvatarSvg(resolvedName, normalizedEmail),
      role: resolvedRole,
      is_active: true,
      current_active_workspace_id: existing?.user.current_active_workspace_id || '67493a1f9e2b1a001c234567'
    };

    this.registeredUsers.set(normalizedEmail, {
      user: resolvedUser,
      password: password ?? existing?.password
    });
    this.tokenSignal.set(`mock_dev_jwt_${Date.now()}`);
    this.currentUserSignal.set(resolvedUser);
    this.persistSession();
    this.adminService.recordAuthEvent({
      email: resolvedUser.email,
      fullName: resolvedUser.full_name,
      eventType,
      status: 'SUCCESS',
      workspaceName,
      detail:
        eventType === 'GOOGLE_AUTH'
          ? 'Authenticated via Google OAuth'
          : `Registered & initialized session (${resolvedUser.full_name})`
    });
  }

  syncUserRole(email: string, role: 'ADMIN' | 'USER'): void {
    const normalized = (email || '').trim().toLowerCase();
    const record = this.registeredUsers.get(normalized);
    if (record) {
      const updatedUser = { ...record.user, role };
      this.registeredUsers.set(normalized, { ...record, user: updatedUser });
      if (this.currentUserSignal()?.email.toLowerCase() === normalized) {
        this.currentUserSignal.set(updatedUser);
      }
      this.persistSession();
    }
  }

  updateAdminAccountCredentials(params: {
    fullName: string;
    email: string;
    currentPassword?: string;
    newPassword?: string;
  }): { ok: true; user: User } | { ok: false; error: string } {
    const active = this.currentUserSignal();
    if (!active) {
      return { ok: false, error: 'No active administrator session found.' };
    }

    const oldEmailKey = active.email.toLowerCase();
    const newEmailKey = (params.email || '').trim().toLowerCase();
    if (!newEmailKey) {
      return { ok: false, error: 'Login email or username cannot be empty.' };
    }

    const existingRecord = this.registeredUsers.get(oldEmailKey);
    if (params.newPassword) {
      if (!params.currentPassword || (existingRecord?.password && existingRecord.password !== params.currentPassword)) {
        return { ok: false, error: 'Current password is incorrect.' };
      }
      if (params.newPassword.length < 6) {
        return { ok: false, error: 'New password must be at least 6 characters.' };
      }
    }

    const resolvedName = params.fullName.trim() || active.full_name;
    const updatedUser: User = {
      ...active,
      full_name: resolvedName,
      email: newEmailKey,
      avatar_url: generateUserAvatarSvg(resolvedName, newEmailKey)
    };

    if (oldEmailKey !== newEmailKey) {
      this.registeredUsers.delete(oldEmailKey);
    }
    this.registeredUsers.set(newEmailKey, {
      user: updatedUser,
      password: params.newPassword || existingRecord?.password
    });
    this.currentUserSignal.set(updatedUser);
    this.persistSession();
    this.adminService.syncManagedUserIdentity(oldEmailKey, updatedUser);
    return { ok: true, user: updatedUser };
  }

  updateActiveWorkspace(workspaceId: string): void {
    const user = this.currentUserSignal();
    if (user) {
      this.currentUserSignal.set({
        ...user,
        current_active_workspace_id: workspaceId
      });
    }
  }
}
