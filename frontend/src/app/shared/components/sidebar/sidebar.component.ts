import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { WorkspaceService } from '../../../core/services/workspace.service';
import { ApprovalService } from '../../../core/services/approval.service';
import { BillingService } from '../../../core/services/billing.service';
import { LayoutService } from '../../../core/services/layout.service';
import { Workspace } from '../../../models';
import { BrandLogoComponent } from '../../helper/helper';

interface SidebarNavItem {
  label: string;
  route: string;
  iconPath: string;
  secondaryIconPath?: string;
  showApprovalBadge?: boolean;
  exact?: boolean;
}

@Component({
  selector: 'app-sidebar',
  standalone: true,
  imports: [CommonModule, RouterModule, BrandLogoComponent],
  templateUrl: './sidebar.component.html',
  styleUrl: './sidebar.component.css'
})
export class SidebarComponent {
  readonly layout = inject(LayoutService);
  private workspaceService = inject(WorkspaceService);
  private approvalService = inject(ApprovalService);
  private billingService = inject(BillingService);

  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly allWorkspaces = this.workspaceService.allWorkspaces;
  readonly pendingApprovalsCount = this.approvalService.pendingCount;
  readonly activePlanLabel = computed(() =>
    (this.billingService.subscription()?.plan || 'free').replaceAll('_', ' ')
  );
  readonly isWorkspaceDropdownOpen = signal<boolean>(false);

  readonly navItems: SidebarNavItem[] = [
    {
      label: 'My Workforce',
      route: '/employees',
      iconPath: 'M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z'
    },
    {
      label: '1-on-1 Chat Studio',
      route: '/chat',
      iconPath: 'M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z'
    },
    {
      label: 'Approval Center',
      route: '/approvals',
      showApprovalBadge: true,
      iconPath: 'M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z'
    },
    {
      label: 'Knowledge Base',
      route: '/knowledge-base',
      iconPath: 'M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582-4 8-4s8 1.79 8 4m0 5c0 2.21-3.582 4-8 4s-8-1.79-8-4'
    },
    {
      label: 'Deliverables Hub',
      route: '/deliverables',
      iconPath: 'M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4'
    },
    {
      label: 'Integrations',
      route: '/integrations',
      iconPath: 'M11 4a2 2 0 114 0v1a1 1 0 001 1h3a1 1 0 011 1v3a1 1 0 01-1 1h-1a2 2 0 100 4h1a1 1 0 011 1v3a1 1 0 01-1 1h-3a1 1 0 01-1-1v-1a2 2 0 10-4 0v1a1 1 0 01-1 1H7a1 1 0 01-1-1v-3a1 1 0 00-1-1H4a2 2 0 110-4h1a1 1 0 001-1V7a1 1 0 011-1h3a1 1 0 001-1V4z'
    },
    {
      label: 'Settings',
      route: '/workspaces',
      iconPath: 'M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z',
      secondaryIconPath: 'M15 12a3 3 0 11-6 0 3 3 0 016 0z'
    }
  ];

  toggleWorkspaceDropdown(): void {
    this.isWorkspaceDropdownOpen.update(v => !v);
  }

  selectWorkspace(ws: Workspace): void {
    this.workspaceService.switchWorkspace(ws);
    this.isWorkspaceDropdownOpen.set(false);
  }
}
