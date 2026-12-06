import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { HELPER_COMPONENTS } from '../../../shared/helper/helper';

@Component({
  selector: 'app-google-callback',
  standalone: true,
  imports: [CommonModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './google-callback.component.html',
  styleUrl: './google-callback.component.css'
})
export class GoogleCallbackComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);

  readonly statusMessage = signal<string>('Completing Google authentication...');
  readonly errorMessage = signal<string | null>(null);

  ngOnInit(): void {
    const code = this.route.snapshot.queryParamMap.get('code');
    const state = this.route.snapshot.queryParamMap.get('state') || '';
    const error = this.route.snapshot.queryParamMap.get('error');

    if (error) {
      this.errorMessage.set(`Google sign-in was cancelled or denied (${error}).`);
      return;
    }

    if (!code) {
      this.errorMessage.set('Missing authorization code from Google OAuth redirect.');
      return;
    }

    const redirectUri = `${window.location.origin}/auth/google/callback`;
    this.authService
      .completeGoogleAuth({
        code,
        state,
        redirect_uri: redirectUri,
        id_token: null
      })
      .subscribe({
        next: (res) => {
          const mode = sessionStorage.getItem('mwz_google_auth_mode');
          const returnUrl = sessionStorage.getItem('mwz_google_return_url');
          sessionStorage.removeItem('mwz_google_auth_mode');
          sessionStorage.removeItem('mwz_google_return_url');

          this.notificationService.showSuccess(
            'Google Sign-In Confirmed',
            `Signed in as ${res.user.full_name}.`,
            `ACCOUNT • ${res.user.email}`
          );

          if (this.authService.isAdmin()) {
            this.router.navigate(['/admin']);
            return;
          }
          if (returnUrl && !returnUrl.startsWith('/admin')) {
            this.router.navigate([returnUrl]);
            return;
          }
          this.router.navigate([mode === 'register' ? '/onboarding' : '/employees']);
        },
        error: (err) => {
          const detail = err?.error?.detail || 'Failed to exchange Google authorization code with server.';
          this.errorMessage.set(detail);
          this.notificationService.showError('Google Sign-In Failed', detail);
        }
      });
  }
}
