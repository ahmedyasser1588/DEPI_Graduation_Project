import { Component, computed, effect, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { IntegrationService } from '../../core/services/integration.service';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { IntegrationProvider, UserIntegration } from '../../models';
import { AppDatePipe } from '../../shared/helper/date-utils';

export interface ProviderMeta {
  provider: IntegrationProvider;
  label: string;
  tag: string;
  subtitle: string;
  description: string;
  supportsOAuth: boolean;
  iconBg: string;
  iconText: string;
}

@Component({
  selector: 'app-integrations-hub',
  standalone: true,
  imports: [CommonModule, FormsModule, AppDatePipe],
  templateUrl: './integrations-hub.component.html',
  styleUrl: './integrations-hub.component.css'
})
export class IntegrationsHubComponent {
  private integrationService = inject(IntegrationService);
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);
  private workspaceService = inject(WorkspaceService);

  readonly integrations = this.integrationService.integrations;
  readonly currentUser = this.authService.currentUser;
  readonly activeWorkspace = this.workspaceService.activeWorkspace;

  readonly isLoading = signal<boolean>(false);
  readonly toastMessage = signal<string | null>(null);
  readonly modalProvider = signal<ProviderMeta | null>(null);
  readonly inspectedIntegration = signal<UserIntegration | null>(null);

  accountNameDraft = '';
  accessTokenDraft = '';

  readonly providerCatalog: ProviderMeta[] = [
    {
      provider: 'notion',
      label: 'Notion',
      tag: 'Docs & DBs',
      subtitle: 'OAuth 2.0 or Integration Token',
      description: 'Export sales playbooks, strategy documents, and meeting memos directly into Notion pages.',
      supportsOAuth: true,
      iconBg: 'bg-slate-900',
      iconText: 'text-white'
    },
    {
      provider: 'gmail',
      label: 'Gmail',
      tag: 'Cold Outreach',
      subtitle: 'Google Workspace OAuth',
      description: 'Dispatch HITL-approved outreach and follow-up email sequences from your verified account.',
      supportsOAuth: true,
      iconBg: 'bg-rose-50 border border-rose-200',
      iconText: 'text-rose-600'
    },
    {
      provider: 'google_drive',
      label: 'Drive & Sheets',
      tag: 'Cloud Storage',
      subtitle: 'Google Cloud Connector',
      description: 'Back up deliverable files and export financial modeling worksheets to Google Drive.',
      supportsOAuth: false,
      iconBg: 'bg-emerald-50 border border-emerald-200',
      iconText: 'text-emerald-600'
    },
    {
      provider: 'whatsapp',
      label: 'WhatsApp',
      tag: 'Founder Alerts',
      subtitle: 'Business Messaging API',
      description: 'Send HITL approval notifications and approved outbound WhatsApp messages.',
      supportsOAuth: false,
      iconBg: 'bg-teal-50 border border-teal-200',
      iconText: 'text-teal-700'
    },
    {
      provider: 'slack',
      label: 'Slack',
      tag: 'Alert Feed',
      subtitle: 'Workspace Webhook / Token',
      description: 'Receive real-time channel alerts when AI employees generate new deliverables or need sign-off.',
      supportsOAuth: false,
      iconBg: 'bg-indigo-50 border border-indigo-200',
      iconText: 'text-indigo-600'
    },
    {
      provider: 'linkedin',
      label: 'LinkedIn',
      tag: 'Social Publish',
      subtitle: 'HITL Social Distribution',
      description: 'Stage and publish executive thought-leadership posts after human approval.',
      supportsOAuth: false,
      iconBg: 'bg-sky-50 border border-sky-200',
      iconText: 'text-sky-700'
    }
  ];

  constructor() {
    effect(
      () => {
        const wsId = this.wsId;
        if (wsId && this.authService.isAuthenticated()) {
          this.refreshIntegrations(wsId);
        }
      },
      { allowSignalWrites: true }
    );
  }

  private get wsId(): string {
    return (
      this.activeWorkspace()?.id ||
      this.currentUser()?.current_active_workspace_id ||
      ''
    );
  }

  readonly activeCount = computed(() =>
    this.integrations().filter(i => i.status === 'connected').length
  );

  getIntegration(provider: IntegrationProvider): UserIntegration | undefined {
    return this.integrations().find(i => i.provider === provider);
  }

  isConnected(provider: IntegrationProvider): boolean {
    return this.getIntegration(provider)?.status === 'connected';
  }

  refreshIntegrations(wsId: string): void {
    this.isLoading.set(true);
    this.integrationService.loadIntegrations(wsId).subscribe({
      next: () => this.isLoading.set(false),
      error: () => this.isLoading.set(false)
    });
  }

  connectProvider(meta: ProviderMeta): void {
    const wsId = this.wsId;
    if (!wsId) return;

    if (meta.provider === 'gmail') {
      sessionStorage.setItem('mwz_oauth_ws_id', wsId);
      const redirectUri = `${window.location.origin}/integrations/gmail/callback`;
      this.integrationService.getGmailOAuthUrl(wsId, redirectUri).subscribe({
        next: (res) => {
          window.location.href = res.authorization_url;
        },
        error: () => {
          this.openConnectModal(meta);
        }
      });
      return;
    }

    if (meta.provider === 'notion') {
      sessionStorage.setItem('mwz_oauth_ws_id', wsId);
      const redirectUri = `${window.location.origin}/integrations/notion/callback`;
      this.integrationService.getNotionOAuthUrl(wsId, redirectUri).subscribe({
        next: (res) => {
          window.location.href = res.authorization_url;
        },
        error: () => {
          this.openConnectModal(meta);
        }
      });
      return;
    }

    this.openConnectModal(meta);
  }

  openConnectModal(meta: ProviderMeta): void {
    this.modalProvider.set(meta);
    this.accountNameDraft = this.currentUser()?.email || `${this.activeWorkspace()?.name || 'Workspace'} ${meta.label}`;
    this.accessTokenDraft = '';
  }

  closeConnectModal(): void {
    this.modalProvider.set(null);
  }

  submitManualConnect(): void {
    const meta = this.modalProvider();
    const wsId = this.wsId;
    if (!meta || !wsId) return;

    this.integrationService
      .connect(wsId, {
        provider: meta.provider,
        account_name: this.accountNameDraft.trim() || `${meta.label} Account`,
        access_token: this.accessTokenDraft.trim() || undefined
      })
      .subscribe({
        next: () => {
          this.closeConnectModal();
          const msg = `${meta.label} connected to ${this.activeWorkspace()?.name || 'workspace'}.`;
          this.showToast(msg);
          this.notificationService.showSuccess('Integration Connected', msg);
        },
        error: (err) => {
          this.notificationService.showError(
            'Connection Failed',
            err?.error?.detail || `Could not connect ${meta.label}.`
          );
        }
      });
  }

  disconnectProvider(meta: ProviderMeta): void {
    const wsId = this.wsId;
    if (!wsId) return;

    this.integrationService.disconnect(wsId, meta.provider).subscribe({
      next: () => {
        const msg = `${meta.label} disconnected from workspace.`;
        this.showToast(msg);
        this.notificationService.showInfo('Connector Disconnected', msg);
      },
      error: (err) => {
        this.notificationService.showError(
          'Disconnect Failed',
          err?.error?.detail || `Could not disconnect ${meta.label}.`
        );
      }
    });
  }

  private showToast(msg: string): void {
    this.toastMessage.set(msg);
    setTimeout(() => {
      if (this.toastMessage() === msg) this.toastMessage.set(null);
    }, 3200);
  }
}
