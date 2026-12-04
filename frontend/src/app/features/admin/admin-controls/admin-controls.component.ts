import { CommonModule } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { AgentService } from '../../../core/services/agent.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';

@Component({
  selector: 'app-admin-controls',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './admin-controls.component.html',
  styleUrl: './admin-controls.component.css'
})
export class AdminControlsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  readonly agentService = inject(AgentService);
  private readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  maintenanceMode = false;
  allowPublicSignup = true;
  allowAgentHiring = true;
  strictHitlEnforcement = true;
  defaultSeatPriceUsd = 5;
  maxVaultStorageMb = 500;
  announcementEnabled = false;
  announcementMessage = '';

  readonly catalog = this.agentService.catalog;
  readonly workforce = this.agentService.myWorkforce;
  readonly auditTrail = this.adminService.auditTrail;

  ngOnInit(): void {
    const cfg = this.adminService.siteConfig();
    this.maintenanceMode = cfg.maintenanceMode;
    this.allowPublicSignup = cfg.allowPublicSignup;
    this.allowAgentHiring = cfg.allowAgentHiring;
    this.strictHitlEnforcement = cfg.strictHitlEnforcement;
    this.defaultSeatPriceUsd = cfg.defaultSeatPriceUsd;
    this.maxVaultStorageMb = cfg.maxVaultStorageMb;
    this.announcementEnabled = cfg.announcementEnabled;
    this.announcementMessage = cfg.announcementMessage;
  }

  saveSiteControls(): void {
    if (this.defaultSeatPriceUsd < 0 || this.maxVaultStorageMb < 50) {
      this.notificationService.showError(
        'Invalid Policy Values',
        'Seat price must be >= $0 and Vault storage quota must be at least 50 MB.'
      );
      return;
    }

    const actor = this.authService.currentUser()?.email || 'Admin';
    this.adminService.updateSiteControls(
      {
        maintenanceMode: this.maintenanceMode,
        allowPublicSignup: this.allowPublicSignup,
        allowAgentHiring: this.allowAgentHiring,
        strictHitlEnforcement: this.strictHitlEnforcement,
        defaultSeatPriceUsd: this.defaultSeatPriceUsd,
        maxVaultStorageMb: this.maxVaultStorageMb,
        announcementEnabled: this.announcementEnabled,
        announcementMessage: this.announcementMessage.trim()
      },
      actor,
      'Saved Global Site Control Policies'
    );

    this.notificationService.showSuccess(
      'Site Controls Saved',
      'Global access policies, pricing defaults, and announcements are now live across the platform.',
      'ADMIN POLICY ACTIVE'
    );
  }

  isAgentHired(catalogId: string): boolean {
    return this.workforce().some(w => w.catalog_id === catalogId || w.name.toLowerCase() === catalogId.split('_')[1]);
  }

  formatTime(iso: string): string {
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' +
      dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' });
  }
}
