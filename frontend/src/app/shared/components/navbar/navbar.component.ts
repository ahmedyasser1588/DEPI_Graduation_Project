import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule, Router } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';

@Component({
  selector: 'app-navbar',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './navbar.component.html',
  styleUrl: './navbar.component.css'
})
export class NavbarComponent {
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);
  private router = inject(Router);

  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly isNotificationsOpen = signal<boolean>(false);
  readonly isProfileOpen = signal<boolean>(false);
  readonly isMobileNavOpen = signal<boolean>(false);
  searchQuery = '';

  readonly mobileLinks = [
    { label: 'My Workforce', route: '/employees' },
    { label: '1-on-1 Chat Studio', route: '/chat' },
    { label: 'Knowledge Base', route: '/knowledge-base' },
    { label: 'Deliverables Hub', route: '/deliverables' },
    { label: 'Integrations', route: '/integrations' },
    { label: 'Billing & Quotas', route: '/billing' },
    { label: 'Workspace Settings', route: '/workspaces' }
  ];

  readonly notifications = [
    { id: '1', title: 'Karim drafted PLAY-101', detail: 'Enterprise B2B Sales Playbook awaiting sign-off', route: '/deliverables', time: '14m ago' },
    { id: '2', title: 'ChromaDB Vector Vault Synced', detail: '1,280 knowledge chunks verified with zero drift', route: '/knowledge-base', time: '1h ago' },
    { id: '3', title: 'Notion Integration Healthy', detail: 'Last deterministic push completed in 320ms', route: '/integrations', time: '3h ago' }
  ];

  onGlobalSearch(): void {
    const q = this.searchQuery.trim();
    if (!q) return;
    if (q.toLowerCase().includes('pdf') || q.toLowerCase().includes('doc') || q.toLowerCase().includes('vault')) {
      this.router.navigate(['/knowledge-base']);
    } else if (q.toLowerCase().includes('karim') || q.toLowerCase().includes('nora') || q.toLowerCase().includes('salma')) {
      this.router.navigate(['/employees']);
    } else {
      this.router.navigate(['/deliverables']);
    }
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
    this.authService.logout();
    this.notificationService.showInfo('Signed Out', 'Workspace session closed securely.');
    this.router.navigate(['/auth/login']);
  }
}
