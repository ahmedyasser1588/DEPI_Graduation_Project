import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { WorkspaceService } from '../../core/services/workspace.service';
import { AuthService } from '../../core/services/auth.service';
import { BillingService } from '../../core/services/billing.service';
import { AgentService } from '../../core/services/agent.service';
import { NotificationService } from '../../core/services/notification.service';
import { PlanTier, Workspace } from '../../models';
import { copyTextToClipboard } from '../../shared/helper/helper';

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
  readonly isApiKeyVisible = signal<boolean>(false);
  readonly isApiKeyCopied = signal<boolean>(false);
  readonly apiKey = signal<string>('mwz_live_98f2a4c7d1e3b6a094c8f21e84d3b7a1');

  readonly activeWorkspace = this.workspaceService.activeWorkspace;
  readonly allWorkspaces = this.workspaceService.allWorkspaces;
  readonly currentUser = this.authService.currentUser;
  readonly userAvatarUrl = this.authService.userAvatarUrl;
  readonly subscription = this.billingService.subscription;
  readonly calculatedBurn = this.billingService.calculatedBurn;
  readonly hiredAgentsCount = computed(() => this.agentService.myWorkforce().length);

  // Active workspace edit fields
  wsName = '';
  wsSlug = '';
  wsIndustry = '';
  wsWebsite = '';
  wsTargetAudience = '';
  wsDescription = '';

  // AI Governance fields
  modelName = 'claude-3-7-sonnet-enterprise';
  temperature = 0.2;
  brandTone = 'Deterministic Executive';
  requireFounderApproval = true;
  strictChromaGrounding = true;
  piiRedaction = true;

  // New workspace creation fields (strictly empty by default)
  newWsName = '';
  newWsIndustry = '';
  newWsWebsite = '';
  newWsAudience = '';

  readonly tabs: { id: SettingsTab; label: string }[] = [
    { id: 'general', label: 'General & Brand' },
    { id: 'workspaces', label: 'Workspaces' },
    { id: 'governance', label: 'AI Governance' },
    { id: 'billing', label: 'Billing & Quotas' },
    { id: 'security', label: 'Security & API' }
  ];

  readonly industryOptions = [
    'Enterprise AI & SaaS',
    'B2B SaaS / Enterprise Software',
    'Fintech & Quantitative Trading',
    'E-Commerce & Direct-to-Consumer',
    'Healthcare & Biotechnology',
    'Professional Services & Agency'
  ];

  readonly modelOptions = [
    'claude-3-7-sonnet-enterprise',
    'gpt-4o-deterministic',
    'gemini-2-5-pro-vault'
  ];

  readonly toneOptions = [
    'Deterministic Executive',
    'Analytical Technical',
    'Consultative Growth',
    'Concise Financial'
  ];

  readonly planTiers: { id: PlanTier; title: string; price: string; summary: string }[] = [
    { id: 'FREE', title: 'Starter', price: '$0/mo', summary: 'Alex Supervisor + 1 workspace' },
    { id: 'PAY_AS_YOU_HIRE', title: 'Pay-as-you-Hire', price: '$5/seat/mo', summary: 'Flexible specialist scaling' },
    { id: 'SCALE', title: 'Enterprise Scale', price: '$49/mo', summary: 'Multi-tenant vaults + full API' }
  ];

  constructor() {
    effect(() => {
      const ws = this.activeWorkspace();
      this.syncFormFromWorkspace(ws);
    });
  }

  ngOnInit(): void {
    this.syncFormFromWorkspace(this.activeWorkspace());
  }

  private syncFormFromWorkspace(ws: Workspace): void {
    this.wsName = ws.name || '';
    this.wsSlug = ws.slug || '';
    this.wsIndustry = ws.industry || '';
    this.wsWebsite = ws.website_url || '';
    this.wsTargetAudience = ws.target_audience || '';
    this.wsDescription = ws.brand_description || '';
    this.modelName = ws.settings?.model_name || 'claude-3-7-sonnet-enterprise';
    this.temperature = ws.settings?.temperature ?? 0.2;
    this.brandTone = ws.settings?.brand_tone || 'Deterministic Executive';
  }

  setTab(tab: SettingsTab): void {
    this.activeTab.set(tab);
    this.saveBanner.set(null);
  }

  saveGeneralSettings(): void {
    if (!this.wsName.trim()) {
      this.notificationService.showError('Workspace Name Required', 'Please provide a workspace name before saving.');
      return;
    }
    this.workspaceService.updateActiveWorkspaceDetails({
      name: this.wsName.trim(),
      slug: this.wsSlug.trim() || this.wsName.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-'),
      industry: this.wsIndustry,
      website_url: this.wsWebsite.trim(),
      target_audience: this.wsTargetAudience.trim(),
      brand_description: this.wsDescription.trim()
    });
    this.showSavedToast('Workspace profile & brand metadata updated.');
  }

  saveGovernanceSettings(): void {
    this.workspaceService.updateActiveWorkspaceDetails({
      settings: {
        model_name: this.modelName,
        temperature: this.temperature,
        brand_tone: this.brandTone
      }
    });
    this.showSavedToast('AI execution & governance guardrails saved.');
  }

  switchWorkspace(ws: Workspace): void {
    this.workspaceService.switchWorkspace(ws);
    this.showSavedToast(`Switched active tenant to ${ws.name}.`);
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
      website_url: this.newWsWebsite.trim() || undefined,
      target_audience: this.newWsAudience.trim() || undefined,
      brand_description: `${this.newWsName.trim()} autonomous operations workspace.`
    }).subscribe(() => {
      this.toggleNewWorkspaceForm();
      this.showSavedToast('New isolated workspace provisioned.');
    });
  }

  selectPlan(plan: PlanTier): void {
    this.billingService.setPlan(plan).subscribe(() => {
      this.showSavedToast('Subscription tier updated.');
    });
  }

  toggleApiKeyVisibility(): void {
    this.isApiKeyVisible.update(v => !v);
  }

  async copyApiKey(): Promise<void> {
    await copyTextToClipboard(this.apiKey());
    this.isApiKeyCopied.set(true);
    this.notificationService.showSuccess('API Key Copied', 'Workspace secret key copied to clipboard.');
    setTimeout(() => this.isApiKeyCopied.set(false), 2000);
  }

  rotateApiKey(): void {
    const randomHex = Math.random().toString(16).substring(2, 14) + Math.random().toString(16).substring(2, 14);
    this.apiKey.set(`mwz_live_${randomHex}`);
    this.showSavedToast('New tenant API key generated. Update webhook consumers.');
  }

  get maskedApiKey(): string {
    const key = this.apiKey();
    return `${key.slice(0, 12)}••••••••••••••••••••${key.slice(-4)}`;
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
