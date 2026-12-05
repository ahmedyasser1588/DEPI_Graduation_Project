import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { IntegrationService } from '../../../core/services/integration.service';
import { AuthService } from '../../../core/services/auth.service';
import { WorkspaceService } from '../../../core/services/workspace.service';
import { NotificationService } from '../../../core/services/notification.service';

@Component({
  selector: 'app-notion-callback',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './notion-callback.component.html',
  styleUrl: './notion-callback.component.css'
})
export class NotionCallbackComponent implements OnInit {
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
      this.errorMessage.set(err ? `Notion OAuth denied: ${err}` : 'Missing Notion authorization code.');
      return;
    }

    const wsId =
      sessionStorage.getItem('mwz_oauth_ws_id') ||
      this.authService.currentUser()?.current_active_workspace_id ||
      this.workspaceService.activeWorkspace()?.id;

    if (!wsId) {
      this.errorMessage.set('No active workspace found to attach Notion integration.');
      return;
    }

    const redirectUri = `${window.location.origin}/integrations/notion/callback`;
    this.integrationService
      .completeNotionOAuth(wsId, { code, state, redirect_uri: redirectUri })
      .subscribe({
        next: (integration) => {
          sessionStorage.removeItem('mwz_oauth_ws_id');
          this.notificationService.showSuccess(
            'Notion Connected',
            `Connected ${integration.account_name || 'Notion workspace'}.`,
            'OAUTH • NOTION'
          );
          this.router.navigate(['/integrations']);
        },
        error: (httpErr) => {
          const msg = httpErr?.error?.detail || 'Failed to complete Notion OAuth handshake.';
          this.errorMessage.set(msg);
          this.notificationService.showError('Notion Connection Failed', msg);
        }
      });
  }
}
