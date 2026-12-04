import { CommonModule } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { copyTextToClipboard } from '../../../shared/helper/helper';

export type AdminSettingsTab = 'account' | 'runtime' | 'security';

@Component({
  selector: 'app-admin-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './admin-settings.component.html',
  styleUrl: './admin-settings.component.css'
})
export class AdminSettingsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  readonly activeTab = signal<AdminSettingsTab>('account');
  readonly showMasterKey = signal<boolean>(false);

  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly systemSettings = this.adminService.systemSettings;

  // Account fields
  adminFullName = '';
  adminEmail = '';
  currentPassword = '';
  newPassword = '';
  confirmPassword = '';

  // AI Runtime & RAG Engine fields
  defaultLlmModel = 'claude-3-7-sonnet-enterprise';
  embeddingModel = 'text-embedding-3-small';
  ragTopK = 5;
  cosineThreshold = 0.82;
  logRetentionDays = '90 Days';

  // Security Policy fields
  enforceStrongPasswords = true;
  autoBlockRepeatedFailures = true;
  maxFailedLoginAttempts = 5;

  readonly llmOptions = [
    'claude-3-7-sonnet-enterprise',
    'gpt-4o-deterministic',
    'gemini-2-5-pro-vault'
  ];

  readonly embeddingOptions = [
    'text-embedding-3-small',
    'text-embedding-3-large'
  ];

  readonly retentionOptions = ['30 Days', '90 Days', '180 Days', 'Unlimited'];

  ngOnInit(): void {
    const user = this.currentUser();
    this.adminFullName = user?.full_name || 'Platform Administrator';
    this.adminEmail = user?.email || 'admin';

    const sys = this.systemSettings();
    this.defaultLlmModel = sys.defaultLlmModel;
    this.embeddingModel = sys.embeddingModel;
    this.ragTopK = sys.ragTopK;
    this.cosineThreshold = sys.cosineThreshold;
    this.logRetentionDays = sys.logRetentionDays;
    this.enforceStrongPasswords = sys.enforceStrongPasswords;
    this.autoBlockRepeatedFailures = sys.autoBlockRepeatedFailures;
    this.maxFailedLoginAttempts = sys.maxFailedLoginAttempts;
  }

  saveAccountSettings(): void {
    if (this.newPassword && this.newPassword !== this.confirmPassword) {
      this.notificationService.showError(
        'Password Mismatch',
        'New password and confirmation password do not match.'
      );
      return;
    }

    const res = this.authService.updateAdminAccountCredentials({
      fullName: this.adminFullName,
      email: this.adminEmail,
      currentPassword: this.currentPassword || undefined,
      newPassword: this.newPassword || undefined
    });

    if (!res.ok) {
      this.notificationService.showError('Update Rejected', res.error);
      return;
    }

    this.currentPassword = '';
    this.newPassword = '';
    this.confirmPassword = '';
    this.notificationService.showSuccess(
      'Admin Credentials Saved',
      `Updated profile for "${res.user.full_name}" (${res.user.email}).`,
      'ROOT ADMIN UPDATED'
    );
  }

  saveRuntimeSettings(): void {
    if (this.ragTopK < 1 || this.ragTopK > 20 || this.cosineThreshold < 0.5 || this.cosineThreshold > 0.99) {
      this.notificationService.showError(
        'Invalid RAG Thresholds',
        'Top-K must be between 1 and 20, and Cosine Threshold between 0.50 and 0.99.'
      );
      return;
    }

    const actor = this.currentUser()?.email || 'admin';
    this.adminService.updateSystemSettings(
      {
        defaultLlmModel: this.defaultLlmModel,
        embeddingModel: this.embeddingModel,
        ragTopK: this.ragTopK,
        cosineThreshold: this.cosineThreshold,
        logRetentionDays: this.logRetentionDays
      },
      actor,
      'Updated AI Runtime & RAG Vector Engine Settings'
    );
    this.notificationService.showSuccess(
      'AI Runtime Settings Saved',
      `Configured ${this.defaultLlmModel} with Top-${this.ragTopK} retrieval (${this.embeddingModel}).`
    );
  }

  saveSecuritySettings(): void {
    const actor = this.currentUser()?.email || 'admin';
    this.adminService.updateSystemSettings(
      {
        enforceStrongPasswords: this.enforceStrongPasswords,
        autoBlockRepeatedFailures: this.autoBlockRepeatedFailures,
        maxFailedLoginAttempts: Math.max(1, this.maxFailedLoginAttempts)
      },
      actor,
      'Updated Platform Security & Login Guardrails'
    );
    this.notificationService.showSuccess(
      'Security Guardrails Saved',
      'Platform authentication & password policies have been updated.'
    );
  }

  get maskedMasterKey(): string {
    const key = this.systemSettings().masterApiKey;
    return `${key.slice(0, 14)}••••••••••••••••${key.slice(-4)}`;
  }

  async copyMasterKey(): Promise<void> {
    await copyTextToClipboard(this.systemSettings().masterApiKey);
    this.notificationService.showSuccess('Master Key Copied', 'Admin API key copied to clipboard.');
  }

  rotateMasterKey(): void {
    const actor = this.currentUser()?.email || 'admin';
    this.adminService.rotateMasterApiKey(actor);
    this.notificationService.showWarning(
      'Master Key Rotated',
      'Generated a new Admin Master System Key. Previous keys are invalidated.'
    );
  }

  async exportPlatformSnapshot(): Promise<void> {
    const snapshot = {
      exportedAt: new Date().toISOString(),
      usersCount: this.adminService.managedUsers().length,
      ragFilesCount: this.adminService.totalRagFilesCount(),
      siteConfig: this.adminService.siteConfig(),
      systemSettings: {
        ...this.systemSettings(),
        masterApiKey: '[REDACTED]'
      }
    };
    await copyTextToClipboard(JSON.stringify(snapshot, null, 2));
    this.notificationService.showSuccess(
      'Snapshot Exported',
      'Copied Admin configuration snapshot JSON to clipboard.'
    );
  }

  resetSiteDefaults(): void {
    const actor = this.currentUser()?.email || 'admin';
    this.adminService.updateSiteControls(
      {
        maintenanceMode: false,
        allowPublicSignup: true,
        allowAgentHiring: true,
        strictHitlEnforcement: true,
        defaultSeatPriceUsd: 5,
        maxVaultStorageMb: 500,
        announcementEnabled: false
      },
      actor,
      'Reset Site Controls to Default Policies'
    );
    this.notificationService.showInfo(
      'Site Controls Reset',
      'All site switches and quotas restored to factory defaults.'
    );
  }
}
