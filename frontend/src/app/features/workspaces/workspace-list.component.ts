import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { WorkspaceService } from '../../core/services/workspace.service';
import { AuthService } from '../../core/services/auth.service';
import { BillingService } from '../../core/services/billing.service';
import { AgentService } from '../../core/services/agent.service';
import { NotificationService } from '../../core/services/notification.service';
import { PlanTier, Workspace, WorkspaceMemory } from '../../models';

export type SettingsTab = 'general' | 'workspaces' | 'governance' | 'billing' | 'security';

@Component({
  selector: 'app-workspace-list',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './workspace-list.component.html',
  styleUrl: './workspace-list.component.css'
})
export class WorkspaceListComponent implements OnInit {
  private workspaceService = inject(WorkspaceService);
  private authService = inject(AuthService);
  private billingService = inject(BillingService);
  private agentService = inject(AgentService);
  private notificationService = inject(NotificationService);

  readonly activeTab = signal<SettingsTab>('general');
  readonly saveBanner = signal<string | null>(null);
  readonly isCreatingWorkspace = signal<boolean>(false);
  readonly isSavingGeneral = signal<boolean>(false);
  readonly memories = signal<WorkspaceMemory[]>([]);

  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly allWorkspaces = this.workspaceService.allWorkspaces;
  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly subscription = this.billingService.subscription;
  readonly calculatedBurn = this.billingService.calculatedBurn;
  readonly hiredAgentsCount = computed(() => this.agentService.myWorkforce().length);
  readonly activePlanTier = computed<PlanTier>(() => this.subscription()?.plan || 'free');

  // Active workspace edit fields
  wsName = '';
  wsSlug = '';
  wsIndustry = '';
  wsWebsite = '';
  wsTargetAudience = '';
  wsDescription = '';

  // AI Governance / brand tone
  brandTone = 'Professional & Direct';

  // Brand Memory form
  newMemoryTitle = '';
  newMemoryCategory = 'brand_voice';
  newMemoryContent = '';

  // Security / Account password change
  profileFullName = '';
  currentPassword = '';
  newPassword = '';

  // New workspace creation fields
  newWsName = '';
  newWsIndustry = '';
  newWsWebsite = '';
  newWsAudience = '';

  readonly tabs: { id: SettingsTab; label: string }[] = [
    { id: 'general', label: 'General & Brand' },
    { id: 'workspaces', label: 'Workspaces' },
    { id: 'governance', label: 'Brand Memory' },
    { id: 'billing', label: 'Billing & Quotas' },
    { id: 'security', label: 'Account & Security' }
  ];

  readonly industryOptions = [
    'Enterprise AI & SaaS',
    'B2B SaaS / Enterprise Software',
    'Fintech & Quantitative Trading',
    'E-Commerce & Direct-to-Consumer',
    'Healthcare & Biotechnology',
    'Professional Services & Agency'
  ];

  readonly toneOptions = [
    'Professional & Direct',
    'Bold & Founder-Led',
    'Consultative & Analytical',
    'Friendly & Approachable',
    'Executive Enterprise'
  ];

  readonly planTiers: { id: PlanTier; title: string; price: string; summary: string }[] = [
    { id: 'free', title: 'Starter', price: '$0/mo', summary: 'Alex Supervisor + 1 workspace' },
    { id: 'pay_as_you_hire', title: 'Pay-as-you-Hire', price: '$5/seat/mo', summary: 'Flexible specialist scaling' },
    { id: 'scale', title: 'Enterprise Scale', price: '$49/mo', summary: 'Multi-tenant vaults + full API' }
  ];

  readonly resolvedWorkspaceId = computed(
    () => this.activeWorkspace().id || this.currentUser()?.current_active_workspace_id || ''
  );

  constructor() {
    effect(
      () => {
        const ws = this.activeWorkspace();
        const wsId = ws?.id || this.currentUser()?.current_active_workspace_id || '';
        if (ws?.id) {
          this.syncFormFromWorkspace(ws);
        }
        if (wsId && this.authService.isAuthenticated()) {
          this.workspaceService.getMemories(wsId).subscribe({
            next: list => this.memories.set(Array.isArray(list) ? list : []),
            error: () => {}
          });
          this.billingService.getBilling(wsId).subscribe({ error: () => {} });
        }
      },
      { allowSignalWrites: true }
    );
  }

  ngOnInit(): void {
    if (this.activeWorkspace().id) {
      this.syncFormFromWorkspace(this.activeWorkspace());
    } else if (this.authService.isAuthenticated()) {
      this.workspaceService.loadWorkspaces().subscribe({ error: () => {} });
    }
    this.profileFullName = this.currentUser()?.full_name || '';
  }

  private normalizeWebsiteUrl(raw: string): string | undefined {
    const trimmed = raw.trim();
    if (!trimmed) return undefined;
    return /^https?:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;
  }

  private syncFormFromWorkspace(ws: Workspace): void {
    this.wsName = ws.name || '';
    this.wsSlug = ws.slug || '';
    this.wsIndustry = ws.industry || '';
    this.wsWebsite = ws.website_url || '';
    this.wsTargetAudience = ws.target_audience || '';
    this.wsDescription = ws.brand_description || '';
    this.brandTone = ws.brand_tone || ws.settings?.brand_tone || 'Professional & Direct';
  }

  setTab(tab: SettingsTab): void {
    this.activeTab.set(tab);
    this.saveBanner.set(null);
  }

  saveGeneralSettings(): void {
    const wsId = this.resolvedWorkspaceId();
    if (!wsId) {
      this.notificationService.showError(
        'Workspace Unavailable',
        'No active workspace was loaded yet. Refresh the page or create a workspace in the Workspaces tab.'
      );
      return;
    }
    if (!this.wsName.trim()) {
      this.notificationService.showError('Workspace Name Required', 'Please provide a workspace name before saving.');
      return;
    }

    const normalizedUrl = this.normalizeWebsiteUrl(this.wsWebsite);
    if (normalizedUrl) {
      this.wsWebsite = normalizedUrl;
    }

    this.isSavingGeneral.set(true);
    this.workspaceService
      .updateWorkspace(wsId, {
        name: this.wsName.trim(),
        industry: this.wsIndustry || undefined,
        website_url: normalizedUrl,
        target_audience: this.wsTargetAudience.trim() || undefined,
        brand_description: this.wsDescription.trim() || undefined,
        brand_tone: this.brandTone || undefined
      })
      .subscribe({
        next: () => {
          this.isSavingGeneral.set(false);
          this.showSavedToast('Workspace profile & brand metadata updated.');
        },
        error: (err) => {
          this.isSavingGeneral.set(false);
          this.notificationService.showError('Update Failed', err?.error?.detail || 'Could not update workspace.');
        }
      });
  }

  addBrandMemory(): void {
    const wsId = this.resolvedWorkspaceId();
    if (!wsId || !this.newMemoryTitle.trim() || !this.newMemoryContent.trim()) {
      this.notificationService.showError('Memory Incomplete', 'Provide both title and content.');
      return;
    }

    this.workspaceService
      .addMemory(wsId, {
        title: this.newMemoryTitle.trim(),
        content: this.newMemoryContent.trim(),
        category: this.newMemoryCategory,
        tags: [this.newMemoryCategory]
      })
      .subscribe({
        next: (mem) => {
          this.memories.update(list => [mem, ...list]);
          this.newMemoryTitle = '';
          this.newMemoryContent = '';
          this.showSavedToast('Brand memory rule saved to workspace.');
        },
        error: (err) => {
          this.notificationService.showError('Save Failed', err?.error?.detail || 'Could not add brand memory.');
        }
      });
  }

  removeBrandMemory(memoryId: string): void {
    const wsId = this.resolvedWorkspaceId();
    if (!wsId) return;
    this.workspaceService.deleteMemory(wsId, memoryId).subscribe({
      next: () => {
        this.memories.update(list => list.filter(m => m.id !== memoryId));
        this.showSavedToast('Brand memory entry deleted.');
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not remove brand memory.');
      }
    });
  }

  switchWorkspace(ws: Workspace): void {
    this.workspaceService.switchWorkspace(ws);
    this.showSavedToast(`Switched active tenant to ${ws.name}.`);
  }

  deleteWorkspace(ws: Workspace): void {
    if (this.allWorkspaces().length <= 1) {
      this.notificationService.showWarning('Cannot Delete', 'You must maintain at least one active workspace.');
      return;
    }
    this.workspaceService.deleteWorkspace(ws.id).subscribe({
      next: () => {
        this.showSavedToast(`Workspace "${ws.name}" deleted.`);
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not delete workspace.');
      }
    });
  }

  toggleNewWorkspaceForm(): void {
    this.isCreatingWorkspace.update(v => !v);
    if (!this.isCreatingWorkspace()) {
      this.newWsName = '';
      this.newWsIndustry = '';
      this.newWsWebsite = '';
      this.newWsAudience = '';
    }
  }

  createWorkspace(): void {
    if (!this.newWsName.trim()) {
      this.notificationService.showError('Workspace Name Required', 'Enter a name for your new isolated workspace.');
      return;
    }
    this.workspaceService.createWorkspace({
      name: this.newWsName.trim(),
      industry: this.newWsIndustry || 'Enterprise AI & SaaS',
      website_url: this.normalizeWebsiteUrl(this.newWsWebsite),
      target_audience: this.newWsAudience.trim() || undefined,
      brand_description: `${this.newWsName.trim()} autonomous operations workspace.`
    }).subscribe({
      next: () => {
        this.toggleNewWorkspaceForm();
        this.showSavedToast('New isolated workspace provisioned.');
      },
      error: (err) => {
        this.notificationService.showError('Creation Failed', err?.error?.detail || 'Could not create workspace.');
      }
    });
  }

  selectPlan(plan: PlanTier): void {
    const wsId = this.resolvedWorkspaceId();
    if (!wsId) return;
    this.billingService.setPlan(wsId, plan).subscribe({
      next: () => this.showSavedToast('Subscription tier updated.'),
      error: (err) => this.notificationService.showError('Plan Update Failed', err?.error?.detail || 'Retry failed.')
    });
  }

  updateAccountProfile(): void {
    if (!this.profileFullName.trim()) return;
    this.authService.updateProfile({ full_name: this.profileFullName.trim() }).subscribe({
      next: () => this.showSavedToast('Profile updated.'),
      error: (err) => this.notificationService.showError('Profile Failed', err?.error?.detail || 'Could not update profile.')
    });
  }

  updateAccountPassword(): void {
    if (!this.currentPassword || this.newPassword.length < 6) {
      this.notificationService.showError('Invalid Password', 'Enter current password and a new password (min 6 chars).');
      return;
    }
    this.authService.changePassword({
      current_password: this.currentPassword,
      new_password: this.newPassword
    }).subscribe({
      next: () => {
        this.currentPassword = '';
        this.newPassword = '';
        this.showSavedToast('Account password updated cleanly.');
      },
      error: (err) => {
        this.notificationService.showError('Password Update Failed', err?.error?.detail || 'Current password incorrect.');
      }
    });
  }

  private showSavedToast(message: string): void {
    this.saveBanner.set(message);
    this.notificationService.showSuccess('Settings Updated', message);
    setTimeout(() => {
      if (this.saveBanner() === message) {
        this.saveBanner.set(null);
      }
    }, 3200);
  }
}
