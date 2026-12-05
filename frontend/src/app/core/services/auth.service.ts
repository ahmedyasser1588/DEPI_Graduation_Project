import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  User,
  UserLoginRequest,
  UserRegisterRequest,
  AuthResponse,
  GoogleAuthUrlResponse,
  GoogleAuthExchangeRequest,
  UserProfileUpdateRequest,
  ChangePasswordRequest
} from '../../models';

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

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private tokenSignal = signal<string | null>(null);
  private currentUserSignal = signal<User | null>(null);

  private readonly TOKEN_KEY = 'mwz_auth_token';

  readonly token = computed(() => this.tokenSignal());
  readonly currentUser = computed(() => this.currentUserSignal());
  readonly isAuthenticated = computed(() => !!this.tokenSignal());
  readonly isAdmin = computed(() => {
    const user = this.currentUserSignal();
    return user?.role === 'ADMIN' || !!user?.is_superuser;
  });
  readonly userInitials = computed(() => getInitials(this.currentUserSignal()?.full_name || 'Guest'));
  readonly userAvatarUrl = computed(() => {
    const user = this.currentUserSignal();
    if (!user) return generateUserAvatarSvg('Guest', 'guest');
    return user.avatar_url || generateUserAvatarSvg(user.full_name, user.email);
  });

  private readonly authUrl = `${environment.apiBaseUrl}/auth`;

  constructor(private http: HttpClient) {
    this.restoreTokenFromStorage();
    if (typeof window !== 'undefined' && this.tokenSignal() && typeof this.http?.get === 'function') {
      // Refresh user profile & role from backend after DI resolves so jwtInterceptor never hits circular init
      setTimeout(() => {
        if (this.tokenSignal()) {
          this.fetchMe().subscribe({ error: () => {} });
        }
      }, 0);
    }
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

  private restoreTokenFromStorage(): void {
    const store = this.storage;
    if (!store) return;

    try {
      // Remove any legacy local data caches from prior versions
      store.removeItem('mwz_auth_user');
      store.removeItem('mwz_registered_users');
      store.removeItem('mwz_admin_state');
      store.removeItem('mwz_my_workforce');

      const savedToken = store.getItem(this.TOKEN_KEY);
      if (savedToken) {
        this.tokenSignal.set(savedToken);
      }
    } catch {
      this.clearSession();
    }
  }

  private persistSession(): void {
    const store = this.storage;
    if (!store) return;
    try {
      const token = this.tokenSignal();
      if (token) {
        store.setItem(this.TOKEN_KEY, token);
      } else {
        store.removeItem(this.TOKEN_KEY);
      }
    } catch {
      // Ignore storage restrictions cleanly
    }
  }

  private normalizeUser(user: User): User {
    const resolvedName = user.full_name?.trim() || deriveNameFromEmail(user.email);
    const role = user.role || (user.is_superuser ? 'ADMIN' : 'USER');
    return {
      ...user,
      full_name: resolvedName,
      role,
      avatar_url: user.avatar_url || generateUserAvatarSvg(resolvedName, user.email)
    };
  }

  private applyAuthResponse(res: AuthResponse): void {
    const normalized = this.normalizeUser(res.user);
    this.tokenSignal.set(res.access_token);
    this.currentUserSignal.set(normalized);
    this.persistSession();
  }

  private setCurrentUser(user: User): User {
    const normalized = this.normalizeUser(user);
    this.currentUserSignal.set(normalized);
    this.persistSession();
    return normalized;
  }

  /** POST /api/v1/auth/register -> creates account + first workspace + Alex + returns JWT */
  register(payload: UserRegisterRequest): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${this.authUrl}/register`, payload).pipe(
      tap(res => this.applyAuthResponse(res))
    );
  }

  /** POST /api/v1/auth/login */
  login(credentials: UserLoginRequest): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${this.authUrl}/login`, credentials).pipe(
      tap(res => this.applyAuthResponse(res))
    );
  }

  /** GET /api/v1/auth/google/url?redirect_uri=... */
  getGoogleAuthUrl(redirectUri: string): Observable<GoogleAuthUrlResponse> {
    return this.http.get<GoogleAuthUrlResponse>(`${this.authUrl}/google/url`, {
      params: { redirect_uri: redirectUri }
    });
  }

  /** POST /api/v1/auth/google */
  completeGoogleAuth(payload: GoogleAuthExchangeRequest): Observable<AuthResponse> {
    return this.http.post<AuthResponse>(`${this.authUrl}/google`, payload).pipe(
      tap(res => this.applyAuthResponse(res))
    );
  }

  /** GET /api/v1/auth/me */
  fetchMe(): Observable<User> {
    return this.http.get<User>(`${this.authUrl}/me`).pipe(
      tap(user => this.setCurrentUser(user))
    );
  }

  /** PATCH /api/v1/auth/me */
  updateProfile(payload: UserProfileUpdateRequest): Observable<User> {
    return this.http.patch<User>(`${this.authUrl}/me`, payload).pipe(
      tap(user => this.setCurrentUser(user))
    );
  }

  /** POST /api/v1/auth/change-password */
  changePassword(payload: ChangePasswordRequest): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.authUrl}/change-password`, payload);
  }

  /** POST /api/v1/auth/switch-workspace */
  switchWorkspace(workspaceId: string): Observable<User> {
    return this.http.post<User>(`${this.authUrl}/switch-workspace`, { workspace_id: workspaceId }).pipe(
      tap(user => this.setCurrentUser(user))
    );
  }

  /** POST /api/v1/auth/logout + clear local JWT */
  logout(): void {
    const hasToken = !!this.tokenSignal();
    if (hasToken && typeof this.http?.post === 'function') {
      this.http.post(`${this.authUrl}/logout`, {}).subscribe({ error: () => {} });
    }
    this.clearSession();
  }

  clearSession(): void {
    this.tokenSignal.set(null);
    this.currentUserSignal.set(null);
    this.persistSession();
  }

  updateActiveWorkspace(workspaceId: string): void {
    const user = this.currentUserSignal();
    if (user) {
      this.currentUserSignal.set({
        ...user,
        current_active_workspace_id: workspaceId
      });
      this.persistSession();
    }
  }
}
