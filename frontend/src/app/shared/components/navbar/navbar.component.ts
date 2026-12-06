import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule, Router } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { ApprovalService } from '../../../core/services/approval.service';
import { DeliverableService } from '../../../core/services/deliverable.service';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceService } from '../../../core/services/workspace.service';
import { LayoutService } from '../../../core/services/layout.service';
import { Workspace } from '../../../models';

@Component({
  selector: 'app-navbar',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './navbar.component.html',
  styleUrl: './navbar.component.css'
})
export class NavbarComponent {
  readonly layout = inject(LayoutService);
  private authService = inject(AuthService);
  private approvalService = inject(ApprovalService);
  private deliverableService = inject(DeliverableService);
  private notificationService = inject(NotificationService);
  private workspaceService = inject(WorkspaceService);
  private router = inject(Router);

  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly allWorkspaces = this.workspaceService.allWorkspaces;
  readonly pendingApprovalsCount = this.approvalService.pendingCount;

  readonly isNotificationsOpen = signal<boolean>(false);
  readonly isProfileOpen = signal<boolean>(false);
  readonly isMobileNavOpen = signal<boolean>(false);
  searchQuery = '';

  readonly mobileLinks = [
    { label: 'My Workforce', route: '/employees' },
    { label: '1-on-1 Chat Studio', route: '/chat' },
    { label: 'Approval Center', route: '/approvals', showBadge: true },
    { label: 'Knowledge Base', route: '/knowledge-base' },
    { label: 'Deliverables Hub', route: '/deliverables' },
    { label: 'Integrations', route: '/integrations' },
    { label: 'Billing & Quotas', route: '/billing' },
    { label: 'Workspace Settings', route: '/workspaces' },
    { label: 'Public Home', route: '/' }
  ];

  readonly notifications = computed(() => {
    const items: Array<{ id: string; title: string; detail: string; route: string; time: string }> = [];

    for (const appr of this.approvalService.approvals().filter(a => a.status === 'pending').slice(0, 3)) {
      items.push({
        id: `appr_${appr.id}`,
        title: `${appr.proposed_by_name} awaiting approval`,
        detail: `${appr.action_type.replaceAll('_', ' ')} → ${appr.destination_platform}`,
        route: '/approvals',
        time: 'PENDING'
      });
    }

    for (const deliv of this.deliverableService.deliverables().slice(0, 3)) {
      items.push({
        id: `deliv_${deliv.id}`,
        title: `${deliv.tracking_code || 'Deliverable'}: ${deliv.title}`,
        detail: `Status: ${deliv.status.replaceAll('_', ' ')}`,
        route: '/deliverables',
        time: deliv.status.toUpperCase()
      });
    }

    return items.slice(0, 5);
  });

  onGlobalSearch(): void {
    const q = this.searchQuery.trim();
    if (!q) return;
    if (q.toLowerCase().includes('pdf') || q.toLowerCase().includes('doc') || q.toLowerCase().includes('vault')) {
      this.router.navigate(['/knowledge-base']);
    } else if (q.toLowerCase().includes('karim') || q.toLowerCase().includes('nora') || q.toLowerCase().includes('salma')) {
      this.router.navigate(['/employees']);
    } else if (q.toLowerCase().includes('approv')) {
      this.router.navigate(['/approvals']);
    } else {
      this.router.navigate(['/deliverables']);
    }
  }

  selectWorkspaceMobile(ws: Workspace): void {
    this.workspaceService.switchWorkspace(ws);
    this.isMobileNavOpen.set(false);
  }

  toggleNotifications(): void {
    this.isNotificationsOpen.update(v => !v);
    this.isProfileOpen.set(false);
    this.isMobileNavOpen.set(false);
  }

  toggleProfile(): void {
    this.isProfileOpen.update(v => !v);
    this.isNotificationsOpen.set(false);
    this.isMobileNavOpen.set(false);
  }

  toggleMobileNav(): void {
    this.isMobileNavOpen.update(v => !v);
    this.isNotificationsOpen.set(false);
    this.isProfileOpen.set(false);
  }

  openNotification(route: string): void {
    this.isNotificationsOpen.set(false);
    this.router.navigate([route]);
  }

  logout(): void {
    this.isProfileOpen.set(false);
    this.isMobileNavOpen.set(false);
    this.authService.logout();
    this.notificationService.showInfo('Signed Out', 'Workspace session closed securely.');
    this.router.navigate(['/auth/login']);
  }
}
