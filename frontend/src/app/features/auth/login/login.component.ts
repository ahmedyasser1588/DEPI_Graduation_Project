import { Component, signal, inject, OnInit, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule, ActivatedRoute } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { HELPER_COMPONENTS, clearAutofilledFields } from '../../../shared/helper/helper';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './login.component.html',
  styleUrl: './login.component.css'
})
export class LoginComponent implements OnInit {
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);

  email = '';
  password = '';
  rememberMe = false;

  readonly showPassword = signal<boolean>(false);
  readonly isLoading = signal<boolean>(false);
  readonly errorMessage = signal<string | null>(null);
  readonly queryParams = signal<Record<string, string>>({});

  readonly redirectNotice = computed(() => {
    const params = this.queryParams();
    if (params['intent'] === 'hire') {
      const name = params['agentName'] ? ` ${params['agentName']}` : ' AI specialists';
      return `Please sign in or create an account to hire${name} into your workspace.`;
    }
    if (params['intent'] === 'deploy') {
      return 'Please sign in or create an account to deploy your AI workforce roster.';
    }
    if (params['returnUrl']) {
      return 'Please sign in to access your Mowuzzuf.ai workspace.';
    }
    return null;
  });

  ngOnInit(): void {
    this.queryParams.set({ ...this.route.snapshot.queryParams });
    clearAutofilledFields(() => {
      this.email = '';
      this.password = '';
    });
  }

  togglePasswordVisibility(): void {
    this.showPassword.update(v => !v);
  }

  onSubmit(): void {
    if (!this.email.trim() || !this.password) {
      const msg = 'Please enter both work email and password.';
      this.errorMessage.set(msg);
      this.notificationService.showError('Sign In Incomplete', msg);
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    this.authService
      .login({
        email: this.email.trim(),
        password: this.password
      })
      .subscribe({
        next: (res) => {
          this.isLoading.set(false);
          this.notificationService.showSuccess(
            'Signed In Successfully',
            `Welcome back, ${res.user.full_name}!`,
            `ACCOUNT • ${res.user.email}`
          );
          this.navigateAfterAuth();
        },
        error: (err) => {
          this.isLoading.set(false);
          const msg =
            err?.error?.detail ||
            (err?.status === 0
              ? 'Unable to reach Mowuzzuf.ai servers. Please check your connection and try again.'
              : 'Invalid email or password.');
          this.errorMessage.set(msg);
          this.notificationService.showError('Sign In Failed', msg);
        }
      });
  }

  continueWithGoogle(): void {
    this.isLoading.set(true);
    this.errorMessage.set(null);
    const params = this.queryParams();
    if (params['returnUrl']) {
      sessionStorage.setItem('mwz_google_return_url', params['returnUrl']);
    } else {
      sessionStorage.removeItem('mwz_google_return_url');
    }
    sessionStorage.setItem('mwz_google_auth_mode', 'login');

    const redirectUri = `${window.location.origin}/auth/google/callback`;
    this.authService.getGoogleAuthUrl(redirectUri).subscribe({
      next: (res) => {
        window.location.href = res.authorization_url;
      },
      error: (err) => {
        this.isLoading.set(false);
        const msg = err?.error?.detail || 'Google OAuth is not available right now.';
        this.errorMessage.set(msg);
        this.notificationService.showError('Google Sign-In Unavailable', msg);
      }
    });
  }

  private navigateAfterAuth(): void {
    const params = this.queryParams();
    const rawReturn = params['returnUrl'];

    if (this.authService.isAdmin()) {
      const target = rawReturn && rawReturn.startsWith('/admin') ? rawReturn : '/admin';
      this.router.navigate([target]);
      return;
    }

    const forwardParams: Record<string, string> = {};
    if (params['intent']) forwardParams['intent'] = params['intent'];
    if (params['agent']) forwardParams['agent'] = params['agent'];

    const userTarget =
      rawReturn && !rawReturn.startsWith('/admin') && rawReturn !== '/onboarding'
        ? rawReturn
        : '/employees';

    this.router.navigate([userTarget], {
      queryParams: Object.keys(forwardParams).length ? forwardParams : undefined
    });
  }
}
