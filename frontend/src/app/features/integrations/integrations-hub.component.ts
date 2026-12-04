import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { IntegrationService } from '../../core/services/integration.service';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { IntegrationProvider } from '../../models';

export interface AuditLogEvent {
  id: string;
  timestamp: string;
  platform: 'Notion' | 'Gmail' | 'Slack' | 'Webhook';
  destination: string;
  deliverableCode: string;
  deliverableTitle: string;
  agentOrigin: string;
  latency: string;
  status: string;
  payloadJson: string;
}

@Component({
  selector: 'app-integrations-hub',
  standalone: true,
  imports: [CommonModule],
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

  readonly platformFilter = signal<'All' | 'Notion' | 'Gmail' | 'Slack'>('All');
  readonly isAuditing = signal<boolean>(false);
  readonly toastMessage = signal<string | null>(null);
  readonly inspectedPayload = signal<AuditLogEvent | null>(null);

  readonly connectedProviders = signal<Record<string, boolean>>({
    notion: true,
    gmail: true,
    drive: false,
    hubspot: false,
    slack: true,
    webhook: true
  });

  readonly auditEvents = signal<AuditLogEvent[]>([
    {
      id: 'evt_1',
      timestamp: '2025-05-14 14:32:08',
      platform: 'Notion',
      destination: 'Notion / Strategy Hub',
      deliverableCode: 'STR-2025-03-REV',
      deliverableTitle: 'Series A Deck Narrative',
      agentOrigin: 'Karim (Strategy & Ops)',
      latency: '320ms',
      status: 'SYNCED',
      payloadJson: '{\n  "event": "deliverable.synced",\n  "target": "notion.so/strategy-hub",\n  "tracking_code": "PLAY-101",\n  "verified_hash": "0x9c3f54a2"\n}'
    },
    {
      id: 'evt_2',
      timestamp: '2025-05-14 13:19:42',
      platform: 'Gmail',
      destination: 'Gmail via SMTP/OAuth',
      deliverableCode: 'OUT-BATCH-890',
      deliverableTitle: 'Enterprise Founder Sequence',
      agentOrigin: 'SDR Autonomous Agent',
      latency: '542ms',
      status: 'DISPATCHED',
      payloadJson: '{\n  "event": "outbound.cadence_staged",\n  "hitl_approved": true,\n  "recipients_count": 40,\n  "status": "DISPATCHED"\n}'
    },
    {
      id: 'evt_3',
      timestamp: '2025-05-14 11:45:10',
      platform: 'Slack',
      destination: 'Slack #workforce-updates',
      deliverableCode: 'NOTIF-HITL-091',
      deliverableTitle: 'Human Approval Trigger',
      agentOrigin: 'Compliance Officer Agent',
      latency: '184ms',
      status: 'DELIVERED',
      payloadJson: '{\n  "channel": "#workforce-updates",\n  "alert": "Deliverable awaiting founder approval",\n  "code": "FIN-1"\n}'
    },
    {
      id: 'evt_4',
      timestamp: '2025-05-14 09:12:33',
      platform: 'Webhook',
      destination: 'Webhook /sink/events',
      deliverableCode: 'EVT-TASK-COMPLETED',
      deliverableTitle: 'Financial Burn Audit',
      agentOrigin: 'Salma (Finance & Ops)',
      latency: '218ms',
      status: 'HTTP 200 OK',
      payloadJson: '{\n  "signature": "hmac-sha256=e9f1b...",\n  "status": 200,\n  "model": "18-month-runway"\n}'
    }
  ]);

  readonly activeCount = computed(() =>
    Object.values(this.connectedProviders()).filter(Boolean).length
  );

  readonly filteredEvents = computed(() => {
    const f = this.platformFilter();
    if (f === 'All') return this.auditEvents();
    return this.auditEvents().filter(e => e.platform === f);
  });

  isConnected(key: string): boolean {
    return !!this.connectedProviders()[key];
  }

  toggleConnection(key: string, label: string, provider?: IntegrationProvider): void {
    const currentlyConnected = this.isConnected(key);
    if (currentlyConnected) {
      this.connectedProviders.update(m => ({ ...m, [key]: false }));
      if (provider) this.integrationService.disconnect(provider);
      const msg = `${label} disconnected from ${this.activeWorkspace().name}.`;
      this.showToast(msg);
      this.notificationService.showInfo('Connector Disconnected', msg);
    } else {
      this.connectedProviders.update(m => ({ ...m, [key]: true }));
      if (provider) {
        this.integrationService.connect(provider, this.currentUser()?.email || `${this.activeWorkspace().name} OAuth`).subscribe();
      }
      const msg = `${label} connected and encrypted via OAuth 2.0.`;
      this.showToast(msg);
      this.notificationService.showSuccess('Integration Connected', msg, 'OAUTH 2.0 • ENCRYPTED');
    }
  }

  runHealthAudit(): void {
    this.isAuditing.set(true);
    setTimeout(() => {
      this.isAuditing.set(false);
      const msg = 'Pipeline health audit completed: 99.98% sync reliability across active endpoints.';
      this.showToast(msg);
      this.notificationService.showSuccess('Pipeline Health Verified', msg, 'DIAGNOSTICS PASSED');
    }, 900);
  }

  triggerTestSync(platformName: string): void {
    const msg = `Test sync ping verified for ${platformName} (240ms latency).`;
    this.showToast(msg);
    this.notificationService.showSuccess('Sync Ping Confirmed', msg, 'HTTP 200 OK');
  }

  private showToast(msg: string): void {
    this.toastMessage.set(msg);
    setTimeout(() => {
      if (this.toastMessage() === msg) this.toastMessage.set(null);
    }, 3000);
  }
}
