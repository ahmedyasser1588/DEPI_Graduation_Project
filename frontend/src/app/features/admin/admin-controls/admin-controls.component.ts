import { CommonModule } from '@angular/common';
import { Component, OnInit, effect, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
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
  private readonly notificationService = inject(NotificationService);

  maintenanceMode = false;
  maintenanceMessage = '';
  allowPublicSignup = true;
  allowAgentHiring = true;
  strictHitlEnforcement = true;
  defaultSeatPriceUsd = 5;
  maxVaultStorageMb = 500;
  announcementEnabled = false;
  announcementMessage = '';

  readonly agents = this.adminService.adminAgents;
  readonly auditLogs = this.adminService.auditLogs;

  constructor() {
    effect(() => {
      const cfg = this.adminService.siteConfig();
      this.maintenanceMode = cfg.maintenance_mode;
      this.maintenanceMessage = cfg.maintenance_message || '';
      this.allowPublicSignup = cfg.allow_public_signup;
      this.allowAgentHiring = cfg.allow_agent_hiring;
      this.strictHitlEnforcement = cfg.strict_hitl_enforcement;
      this.defaultSeatPriceUsd = cfg.default_seat_price_usd;
      this.maxVaultStorageMb = cfg.max_vault_storage_mb;
      this.announcementEnabled = cfg.announcement_enabled;
      this.announcementMessage = cfg.announcement_message || '';
    });
  }

  ngOnInit(): void {
    this.adminService.loadControls().subscribe({ error: () => {} });
    this.adminService.loadAgents().subscribe({ error: () => {} });
    this.adminService.loadLogs().subscribe({ error: () => {} });
  }

  saveSiteControls(): void {
    if (this.defaultSeatPriceUsd < 0 || this.maxVaultStorageMb < 50) {
      this.notificationService.showError(
        'Invalid Policy Values',
        'Seat price must be >= $0 and Vault storage quota must be at least 50 MB.'
      );
      return;
    }

    this.adminService
      .updateControls({
        maintenance_mode: this.maintenanceMode,
        maintenance_message: this.maintenanceMessage.trim(),
        allow_public_signup: this.allowPublicSignup,
        allow_agent_hiring: this.allowAgentHiring,
        strict_hitl_enforcement: this.strictHitlEnforcement,
        default_seat_price_usd: this.defaultSeatPriceUsd,
        max_vault_storage_mb: this.maxVaultStorageMb,
        announcement_enabled: this.announcementEnabled,
        announcement_message: this.announcementMessage.trim()
      })
      .subscribe({
        next: () => {
          this.notificationService.showSuccess(
            'Site Controls Saved',
            'Global access policies, pricing defaults, and announcements are now live across the platform.',
            'ADMIN POLICY ACTIVE'
          );
        },
        error: (err) => {
          this.notificationService.showError(
            'Save Failed',
            err?.error?.detail || 'Could not persist site controls.'
          );
        }
      });
  }

  formatTime(iso?: string): string {
    if (!iso) return 'Recent';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' +
      dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' });
  }
}
