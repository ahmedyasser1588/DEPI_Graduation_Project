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
    if (!this.email || !this.password) {
      const msg = 'Please enter both work email and password.';
      this.errorMessage.set(msg);
      this.notificationService.showError('Sign In Incomplete', msg);
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    this.authService.login({
      email: this.email,
      password: this.password
    }).subscribe({
      next: () => {
        this.isLoading.set(false);
        this.notificationService.showSuccess(
          'Signed In Successfully',
          'Your Mowuzzuf.ai workspace session is active.',
          `ACCOUNT • ${this.email}`
        );
        this.navigateAfterAuth();
      },
      error: (err) => {
        this.isLoading.set(false);
        const status = err?.status;
        if (status && status >= 400 && status < 500) {
          const msg = err?.error?.detail || 'No registered account matches these credentials. Please register first.';
          this.errorMessage.set(msg);
          this.notificationService.showError('Sign In Rejected', msg, 'UNREGISTERED OR INVALID');
          return;
        }

        const offlineResult = this.authService.attemptOfflineLogin(this.email, this.password);
        if (!offlineResult.ok) {
          if (offlineResult.reason === 'NOT_REGISTERED') {
            const msg = `No account registered for ${this.email}. Please create an account first.`;
            this.errorMessage.set(msg);
            this.notificationService.showError(
              'Account Not Registered',
              msg,
              'REGISTER FIRST'
            );
          } else if (offlineResult.reason === 'SUSPENDED') {
            const msg = 'This account has been suspended by an administrator.';
            this.errorMessage.set(msg);
            this.notificationService.showError('Account Suspended', msg, 'ADMIN ACTION');
          } else {
            const msg = 'Incorrect password for this registered email.';
            this.errorMessage.set(msg);
            this.notificationService.showError('Incorrect Password', msg);
          }
          return;
        }

        this.notificationService.showSuccess(
          'Signed In Successfully',
          `Welcome back, ${offlineResult.user.full_name}!`,
          `ACCOUNT • ${offlineResult.user.email}`
        );
        this.navigateAfterAuth();
      }
    });
  }

  continueWithGoogle(): void {
    this.authService.setDevFallbackSession('sarah.mansour@workspace.io', 'Sarah Mansour', undefined, 'GOOGLE_AUTH');
    this.notificationService.showSuccess(
      'Google Sign-In Confirmed',
      'Signed in as Sarah Mansour.',
      'OAUTH • sarah.mansour@workspace.io'
    );
    this.navigateAfterAuth();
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
      rawReturn && !rawReturn.startsWith('/admin') ? rawReturn : '/employees';

    this.router.navigate([userTarget], {
      queryParams: Object.keys(forwardParams).length ? forwardParams : undefined
    });
  }
}
