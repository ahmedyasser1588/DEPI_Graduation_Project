import { CommonModule } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService, ManagedUserRecord } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceService } from '../../../core/services/workspace.service';

@Component({
  selector: 'app-admin-users',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './admin-users.component.html',
  styleUrl: './admin-users.component.css'
})
export class AdminUsersComponent {
  readonly adminService = inject(AdminService);
  readonly authService = inject(AuthService);
  readonly workspaceService = inject(WorkspaceService);
  private readonly notificationService = inject(NotificationService);

  searchQuery = signal('');
  statusFilter = signal<'ALL' | 'ACTIVE' | 'SUSPENDED' | 'ADMIN'>('ALL');
  showAddUserModal = signal(false);

  newFullName = '';
  newEmail = '';
  newWorkspace = '';

  readonly managedUsers = this.adminService.managedUsers;
  readonly allWorkspaces = this.workspaceService.allWorkspaces;
  readonly activeEmail = computed(() => (this.authService.currentUser()?.email || '').toLowerCase());

  readonly filteredUsers = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const filter = this.statusFilter();

    return this.managedUsers().filter(u => {
      const filterOk =
        filter === 'ALL' ||
        (filter === 'ACTIVE' && u.status === 'ACTIVE') ||
        (filter === 'SUSPENDED' && u.status === 'SUSPENDED') ||
        (filter === 'ADMIN' && u.role === 'ADMIN');
      if (!filterOk) return false;
      if (!q) return true;
      return `${u.fullName} ${u.email} ${u.workspaceName}`.toLowerCase().includes(q);
    });
  });

  readonly activeCount = computed(() => this.managedUsers().filter(u => u.status === 'ACTIVE').length);
  readonly suspendedCount = computed(() => this.managedUsers().filter(u => u.status === 'SUSPENDED').length);
  readonly adminCount = computed(() => this.managedUsers().filter(u => u.role === 'ADMIN').length);

  toggleStatus(user: ManagedUserRecord): void {
    if (user.email.toLowerCase() === this.activeEmail()) {
      this.notificationService.showError(
        'Cannot Suspend Active Admin',
        'You cannot suspend the account you are currently signed in with.'
      );
      return;
    }

    const actor = this.authService.currentUser()?.email || 'Admin';
    const updated = this.adminService.toggleUserStatus(user.id, actor);
    if (updated) {
      if (updated.status === 'SUSPENDED') {
        this.notificationService.showWarning(
          'User Account Suspended',
          `${updated.email} can no longer sign in until reactivated.`
        );
      } else {
        this.notificationService.showSuccess(
          'User Account Activated',
          `${updated.email} access has been restored.`
        );
      }
    }
  }

  toggleRole(user: ManagedUserRecord): void {
    if (user.id === 'usr_admin_root' || user.email.toLowerCase() === 'admin') {
      this.notificationService.showError(
        'Root Admin Protected',
        'The primary administrator account cannot be changed to User.'
      );
      return;
    }
    const actor = this.authService.currentUser()?.email || 'admin';
    const updated = this.adminService.toggleUserRole(user.id, actor);
    if (updated) {
      this.authService.syncUserRole(updated.email, updated.role);
      this.notificationService.showSuccess(
        'Role Updated',
        `${updated.fullName} is now assigned the ${updated.role} role.`
      );
    }
  }

  removeUser(user: ManagedUserRecord): void {
    if (user.email.toLowerCase() === this.activeEmail()) {
      this.notificationService.showError(
        'Action Blocked',
        'Cannot delete the currently logged-in administrator account.'
      );
      return;
    }

    const actor = this.authService.currentUser()?.email || 'Admin';
    const removed = this.adminService.removeManagedUser(user.id, actor);
    if (removed) {
      this.notificationService.showInfo('Account Removed', `Removed ${removed} from managed users.`);
    }
  }

  openAddUser(): void {
    this.newFullName = '';
    this.newEmail = '';
    this.newWorkspace = '';
    this.showAddUserModal.set(true);
  }

  provisionUser(): void {
    if (!this.newFullName.trim() || !this.newEmail.trim()) {
      this.notificationService.showError(
        'Missing User Details',
        'Please enter both Full Name and Work Email.'
      );
      return;
    }
    this.adminService.upsertManagedUser({
      email: this.newEmail.trim(),
      fullName: this.newFullName.trim(),
      workspaceName: this.newWorkspace.trim() || 'Acme Corp'
    });
    this.showAddUserModal.set(false);
    this.notificationService.showSuccess(
      'User Added to Directory',
      `${this.newFullName.trim()} (${this.newEmail.trim()}) added by administrator.`
    );
  }
}
