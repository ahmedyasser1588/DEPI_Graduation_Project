import { CommonModule } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { AgentService } from '../../../core/services/agent.service';
import { BillingService } from '../../../core/services/billing.service';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceService } from '../../../core/services/workspace.service';
import { AgentCatalogItem } from '../../../models';

@Component({
  selector: 'app-admin-overview',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './admin-overview.component.html',
  styleUrl: './admin-overview.component.css'
})
export class AdminOverviewComponent {
  readonly adminService = inject(AdminService);
  readonly authService = inject(AuthService);
  readonly agentService = inject(AgentService);
  readonly billingService = inject(BillingService);
  readonly workspaceService = inject(WorkspaceService);
  private readonly notificationService = inject(NotificationService);

  readonly catalog = this.agentService.catalog;
  readonly totalVisitors = this.adminService.totalVisitors;
  readonly totalSignInsCount = this.adminService.totalSignInsCount;
  readonly totalRegistrationsCount = this.adminService.totalRegistrationsCount;
  readonly blockedLoginCount = this.adminService.blockedLoginCount;
  readonly totalRagFilesCount = this.adminService.totalRagFilesCount;
  readonly totalAgentUsersCount = this.adminService.totalAgentUsersCount;
  readonly authLogs = this.adminService.authLogs;
  readonly managedUsers = this.adminService.managedUsers;
  readonly siteConfig = this.adminService.siteConfig;
  readonly auditTrail = this.adminService.auditTrail;

  readonly recentAuthEvents = computed(() => this.authLogs().slice(0, 5));
  readonly registeredNonAdminCount = computed(
    () => this.managedUsers().filter(u => u.role !== 'ADMIN').length
  );
  readonly enabledAgentsCount = computed(
    () => this.catalog().filter(a => this.adminService.isAgentEnabled(a.id)).length
  );

  toggleAgent(agent: AgentCatalogItem): void {
    const actor = this.authService.currentUser()?.email || 'admin';
    const nextEnabled = this.adminService.toggleAgentEnabled(agent.id, agent.name, actor);
    if (nextEnabled) {
      this.notificationService.showSuccess(`${agent.name} Enabled`, `${agent.name} is active for users.`);
    } else {
      this.notificationService.showWarning(`${agent.name} Paused`, `${agent.name} is temporarily paused.`);
    }
  }

  toggleMaintenance(): void {
    const nextVal = !this.siteConfig().maintenanceMode;
    const actor = this.authService.currentUser()?.email || 'admin';
    this.adminService.updateSiteControls(
      { maintenanceMode: nextVal },
      actor,
      `${nextVal ? 'Enabled' : 'Disabled'} Global Maintenance Mode`
    );
    if (nextVal) {
      this.notificationService.showWarning('Maintenance Mode Enabled', 'A global maintenance banner is now active across the site.');
    } else {
      this.notificationService.showSuccess('Maintenance Mode Disabled', 'Site restored to normal operational status.');
    }
  }

  togglePublicSignup(): void {
    const nextVal = !this.siteConfig().allowPublicSignup;
    const actor = this.authService.currentUser()?.email || 'admin';
    this.adminService.updateSiteControls(
      { allowPublicSignup: nextVal },
      actor,
      `${nextVal ? 'Opened' : 'Paused'} Public Registrations`
    );
    this.notificationService.showSuccess(
      nextVal ? 'Registrations Opened' : 'Registrations Paused',
      nextVal ? 'New visitors can create accounts on /auth/register.' : 'Public account creation is now paused.'
    );
  }

  toggleAgentHiring(): void {
    const nextVal = !this.siteConfig().allowAgentHiring;
    const actor = this.authService.currentUser()?.email || 'admin';
    this.adminService.updateSiteControls(
      { allowAgentHiring: nextVal },
      actor,
      `${nextVal ? 'Enabled' : 'Paused'} Marketplace Agent Hiring`
    );
    this.notificationService.showSuccess(
      nextVal ? 'Agent Hiring Enabled' : 'Agent Hiring Paused',
      nextVal ? 'Users can hire AI specialists from Marketplace.' : 'Marketplace hiring actions are paused.'
    );
  }

  formatTime(iso: string): string {
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + ' · ' +
      dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' });
  }
}
