import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject } from '@angular/core';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { NotificationService } from '../../../core/services/notification.service';
import { AdminAgentCatalogItem } from '../../../models';

@Component({
  selector: 'app-admin-overview',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './admin-overview.component.html',
  styleUrl: './admin-overview.component.css'
})
export class AdminOverviewComponent implements OnInit {
  readonly adminService = inject(AdminService);
  private readonly notificationService = inject(NotificationService);

  readonly overview = this.adminService.overview;
  readonly agents = this.adminService.adminAgents;
  readonly authLogs = this.adminService.authLogs;
  readonly siteConfig = this.adminService.siteConfig;

  readonly recentAuthEvents = computed(() => this.authLogs().slice(0, 6));
  readonly enabledAgentsCount = computed(
    () => this.agents().filter(a => a.is_enabled !== false).length
  );

  ngOnInit(): void {
    this.adminService.loadOverview().subscribe({ error: () => {} });
    this.adminService.loadAgents().subscribe({ error: () => {} });
    this.adminService.loadLogs().subscribe({ error: () => {} });
    this.adminService.loadControls().subscribe({ error: () => {} });
  }

  toggleAgent(agent: AdminAgentCatalogItem): void {
    const nextEnabled = !(agent.is_enabled !== false);
    this.adminService.toggleAgentEnabled(agent.id, nextEnabled).subscribe({
      next: () => {
        if (nextEnabled) {
          this.notificationService.showSuccess(`${agent.name} Enabled`, `${agent.name} is active for users.`);
        } else {
          this.notificationService.showWarning(`${agent.name} Paused`, `${agent.name} is temporarily paused.`);
        }
      },
      error: (err) => {
        this.notificationService.showError('Toggle Failed', err?.error?.detail || 'Could not update agent status.');
      }
    });
  }

  toggleMaintenance(): void {
    const nextVal = !this.siteConfig().maintenance_mode;
    this.adminService.updateControls({ maintenance_mode: nextVal }).subscribe({
      next: () => {
        if (nextVal) {
          this.notificationService.showWarning('Maintenance Mode Enabled', 'Global maintenance banner active.');
        } else {
          this.notificationService.showSuccess('Maintenance Mode Disabled', 'Site restored to normal operational status.');
        }
      },
      error: (err) => this.notificationService.showError('Update Failed', err?.error?.detail || 'Retry failed.')
    });
  }

  togglePublicSignup(): void {
    const nextVal = !this.siteConfig().allow_public_signup;
    this.adminService.updateControls({ allow_public_signup: nextVal }).subscribe({
      next: () => {
        this.notificationService.showSuccess(
          nextVal ? 'Registrations Opened' : 'Registrations Paused',
          nextVal ? 'New visitors can create accounts on /auth/register.' : 'Public account creation is now paused.'
        );
      },
      error: (err) => this.notificationService.showError('Update Failed', err?.error?.detail || 'Retry failed.')
    });
  }

  toggleAgentHiring(): void {
    const nextVal = !this.siteConfig().allow_agent_hiring;
    this.adminService.updateControls({ allow_agent_hiring: nextVal }).subscribe({
      next: () => {
        this.notificationService.showSuccess(
          nextVal ? 'Agent Hiring Enabled' : 'Agent Hiring Paused',
          nextVal ? 'Users can hire AI specialists from Marketplace.' : 'Marketplace hiring actions are paused.'
        );
      },
      error: (err) => this.notificationService.showError('Update Failed', err?.error?.detail || 'Retry failed.')
    });
  }

  formatTime(iso?: string): string {
    if (!iso) return 'Just now';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
}
