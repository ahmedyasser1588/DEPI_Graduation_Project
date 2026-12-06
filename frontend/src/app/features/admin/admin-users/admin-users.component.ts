import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { AdminUser, UserRole } from '../../../models';
import { AppDatePipe } from '../../../shared/helper/date-utils';

@Component({
  selector: 'app-admin-users',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, AppDatePipe],
  templateUrl: './admin-users.component.html',
  styleUrl: './admin-users.component.css'
})
export class AdminUsersComponent implements OnInit {
  readonly adminService = inject(AdminService);
  readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  searchQuery = signal('');
  statusFilter = signal<'ALL' | 'ACTIVE' | 'SUSPENDED' | 'ADMIN'>('ALL');
  showAddUserModal = signal(false);

  newFullName = '';
  newEmail = '';
  newPassword = '';
  newRole: UserRole = 'USER';

  readonly users = this.adminService.users;
  readonly workspaces = this.adminService.adminWorkspaces;
  readonly activeEmail = computed(() => (this.authService.currentUser()?.email || '').toLowerCase());

  readonly filteredUsers = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const filter = this.statusFilter();

    return this.users().filter(u => {
      const filterOk =
        filter === 'ALL' ||
        (filter === 'ACTIVE' && u.is_active) ||
        (filter === 'SUSPENDED' && !u.is_active) ||
        (filter === 'ADMIN' && u.role === 'ADMIN');
      if (!filterOk) return false;
      if (!q) return true;
      return `${u.full_name} ${u.email} ${u.role}`.toLowerCase().includes(q);
    });
  });

  readonly activeCount = computed(() => this.users().filter(u => u.is_active).length);
  readonly suspendedCount = computed(() => this.users().filter(u => !u.is_active).length);
  readonly adminCount = computed(() => this.users().filter(u => u.role === 'ADMIN').length);

  ngOnInit(): void {
    this.adminService.loadUsers().subscribe({ error: () => {} });
    this.adminService.loadWorkspaces().subscribe({ error: () => {} });
  }

  toggleStatus(user: AdminUser): void {
    if (user.email.toLowerCase() === this.activeEmail()) {
      this.notificationService.showError(
        'Cannot Suspend Active Admin',
        'You cannot suspend the account you are currently signed in with.'
      );
      return;
    }

    const nextActive = !user.is_active;
    this.adminService.updateUserStatus(user.id, nextActive).subscribe({
      next: (updated) => {
        if (!updated.is_active) {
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
      },
      error: (err) => {
        this.notificationService.showError('Status Update Failed', err?.error?.detail || 'Could not update user status.');
      }
    });
  }

  toggleRole(user: AdminUser): void {
    if (user.email.toLowerCase() === this.activeEmail()) {
      this.notificationService.showError(
        'Self Role Change Blocked',
        'Cannot change your own role while signed in as Administrator.'
      );
      return;
    }

    const nextRole: UserRole = user.role === 'ADMIN' ? 'USER' : 'ADMIN';
    this.adminService.updateUserRole(user.id, nextRole).subscribe({
      next: (updated) => {
        this.notificationService.showSuccess(
          'Role Updated',
          `${updated.full_name} is now assigned the ${updated.role} role.`
        );
      },
      error: (err) => {
        this.notificationService.showError('Role Update Failed', err?.error?.detail || 'Could not update role.');
      }
    });
  }

  removeUser(user: AdminUser): void {
    if (user.email.toLowerCase() === this.activeEmail()) {
      this.notificationService.showError(
        'Action Blocked',
        'Cannot delete the currently logged-in administrator account.'
      );
      return;
    }

    this.adminService.deleteUser(user.id).subscribe({
      next: () => {
        this.notificationService.showInfo('Account Removed', `Removed ${user.email} from managed users.`);
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not delete account.');
      }
    });
  }

  openAddUser(): void {
    this.newFullName = '';
    this.newEmail = '';
    this.newPassword = '';
    this.newRole = 'USER';
    this.showAddUserModal.set(true);
  }

  provisionUser(): void {
    if (!this.newFullName.trim() || !this.newEmail.trim() || !this.newPassword) {
      this.notificationService.showError(
        'Missing User Details',
        'Please enter Full Name, Email, and initial Password.'
      );
      return;
    }

    this.adminService
      .createUser({
        full_name: this.newFullName.trim(),
        email: this.newEmail.trim(),
        password: this.newPassword,
        role: this.newRole
      })
      .subscribe({
        next: (created) => {
          this.showAddUserModal.set(false);
          this.notificationService.showSuccess(
            'User Added to Directory',
            `${created.full_name} (${created.email}) created cleanly.`
          );
        },
        error: (err) => {
          this.notificationService.showError(
            'Create User Failed',
            err?.error?.detail || 'Could not create user account.'
          );
        }
      });
  }
}
