import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { IntegrationService } from '../../../core/services/integration.service';
import { AuthService } from '../../../core/services/auth.service';
import { WorkspaceService } from '../../../core/services/workspace.service';
import { NotificationService } from '../../../core/services/notification.service';

@Component({
  selector: 'app-gmail-callback',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './gmail-callback.component.html',
  styleUrl: './gmail-callback.component.css'
})
export class GmailCallbackComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private integrationService = inject(IntegrationService);
  private authService = inject(AuthService);
  private workspaceService = inject(WorkspaceService);
  private notificationService = inject(NotificationService);

  readonly errorMessage = signal<string | null>(null);

  ngOnInit(): void {
    const code = this.route.snapshot.queryParamMap.get('code');
    const state = this.route.snapshot.queryParamMap.get('state') || '';
    const err = this.route.snapshot.queryParamMap.get('error');

    if (err || !code) {
      this.errorMessage.set(err ? `Gmail OAuth denied: ${err}` : 'Missing Gmail authorization code.');
      return;
    }

    const wsId =
      sessionStorage.getItem('mwz_oauth_ws_id') ||
      this.authService.currentUser()?.current_active_workspace_id ||
      this.workspaceService.activeWorkspace()?.id;

    if (!wsId) {
      this.errorMessage.set('No active workspace found to attach Gmail integration.');
      return;
    }

    const redirectUri = `${window.location.origin}/integrations/gmail/callback`;
    this.integrationService
      .completeGmailOAuth(wsId, { code, state, redirect_uri: redirectUri })
      .subscribe({
        next: (integration) => {
          sessionStorage.removeItem('mwz_oauth_ws_id');
          this.notificationService.showSuccess(
            'Gmail Connected',
            `Connected ${integration.account_name || 'your Gmail account'}.`,
            'OAUTH • GMAIL'
          );
          this.router.navigate(['/integrations']);
        },
        error: (httpErr) => {
          const msg = httpErr?.error?.detail || 'Failed to complete Gmail OAuth handshake.';
          this.errorMessage.set(msg);
          this.notificationService.showError('Gmail Connection Failed', msg);
        }
      });
  }
}
