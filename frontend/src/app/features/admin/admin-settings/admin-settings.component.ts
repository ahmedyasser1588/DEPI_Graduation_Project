import { CommonModule } from '@angular/common';
import { Component, OnInit, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { copyTextToClipboard } from '../../../shared/helper/helper';
import { AppDatePipe } from '../../../shared/helper/date-utils';

export type AdminSettingsTab = 'account' | 'runtime' | 'security';

@Component({
  selector: 'app-admin-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, AppDatePipe],
  templateUrl: './admin-settings.component.html',
  styleUrl: './admin-settings.component.css'
})
export class AdminSettingsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  readonly activeTab = signal<AdminSettingsTab>('account');
  readonly rotatedFullKey = signal<string | null>(null);

  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly systemSettings = this.adminService.systemSettings;

  // Account fields
  adminFullName = '';
  currentPassword = '';
  newPassword = '';
  confirmPassword = '';

  // AI Runtime & RAG Engine fields
  llmProvider = 'openai';
  defaultModelName = 'gpt-4o';
  embeddingModel = 'text-embedding-3-small';
  temperature = 0.2;

  readonly llmOptions = [
    'gpt-4o',
    'gpt-4o-mini',
    'claude-3-7-sonnet-enterprise',
    'gemini-2-5-pro-vault'
  ];

  readonly embeddingOptions = [
    'text-embedding-3-small',
    'text-embedding-3-large'
  ];

  constructor() {
    effect(() => {
      const sys = this.systemSettings();
      if (sys.default_model_name) this.defaultModelName = sys.default_model_name;
      if (sys.embedding_model) this.embeddingModel = sys.embedding_model;
      if (sys.llm_provider) this.llmProvider = sys.llm_provider;
      if (typeof sys.temperature === 'number') this.temperature = sys.temperature;
    });
  }

  ngOnInit(): void {
    this.adminFullName = this.currentUser()?.full_name || 'Platform Administrator';
    this.adminService.loadSettings().subscribe({ error: () => {} });
  }

  saveAccountSettings(): void {
    if (this.adminFullName.trim() && this.adminFullName.trim() !== this.currentUser()?.full_name) {
      this.authService.updateProfile({ full_name: this.adminFullName.trim() }).subscribe({
        next: (updated) => {
          this.notificationService.showSuccess('Admin Profile Saved', `Updated name to "${updated.full_name}".`);
        },
        error: (err) => {
          this.notificationService.showError('Profile Failed', err?.error?.detail || 'Could not update profile.');
        }
      });
    }

    if (this.newPassword) {
      if (this.newPassword !== this.confirmPassword) {
        this.notificationService.showError('Password Mismatch', 'New password and confirmation do not match.');
        return;
      }
      if (!this.currentPassword) {
        this.notificationService.showError('Current Password Required', 'Enter your current password to set a new one.');
        return;
      }
      this.authService
        .changePassword({
          current_password: this.currentPassword,
          new_password: this.newPassword
        })
        .subscribe({
          next: () => {
            this.currentPassword = '';
            this.newPassword = '';
            this.confirmPassword = '';
            this.notificationService.showSuccess('Password Changed', 'Administrator password updated cleanly.');
          },
          error: (err) => {
            this.notificationService.showError('Password Rejected', err?.error?.detail || 'Current password incorrect.');
          }
        });
    }
  }

  saveRuntimeSettings(): void {
    this.adminService
      .updateSettings({
        llm_provider: this.llmProvider,
        default_model_name: this.defaultModelName,
        embedding_model: this.embeddingModel,
        temperature: this.temperature
      })
      .subscribe({
        next: () => {
          this.notificationService.showSuccess(
            'AI Runtime Settings Saved',
            `Configured ${this.defaultModelName} (${this.embeddingModel}).`
          );
        },
        error: (err) => {
          this.notificationService.showError('Save Failed', err?.error?.detail || 'Could not update settings.');
        }
      });
  }

  rotateMasterKey(): void {
    this.adminService.rotateMasterApiKey().subscribe({
      next: (res) => {
        this.rotatedFullKey.set(res.master_api_key);
        this.notificationService.showWarning(
          'Master Key Rotated',
          'Copy your new Master API Key now — it will only be shown once.'
        );
      },
      error: (err) => {
        this.notificationService.showError('Key Rotation Failed', err?.error?.detail || 'Could not rotate key.');
      }
    });
  }

  async copyKey(val?: string | null): Promise<void> {
    if (!val) return;
    await copyTextToClipboard(val);
    this.notificationService.showSuccess('Copied', 'API key copied to clipboard.');
  }

  resetSiteDefaults(): void {
    this.adminService
      .updateControls({
        maintenance_mode: false,
        allow_public_signup: true,
        allow_agent_hiring: true,
        strict_hitl_enforcement: true,
        default_seat_price_usd: 5,
        max_vault_storage_mb: 500,
        announcement_enabled: false
      })
      .subscribe({
        next: () => {
          this.notificationService.showInfo(
            'Site Controls Reset',
            'All site switches and quotas restored to defaults.'
          );
        },
        error: (err) => {
          this.notificationService.showError('Reset Failed', err?.error?.detail || 'Could not reset site controls.');
        }
      });
  }
}
