import { Component, OnInit, computed, ElementRef, HostListener, inject, signal, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { HELPER_COMPONENTS } from '../../shared/helper/helper';
import { AuthService } from '../../core/services/auth.service';
import { AdminService } from '../../core/services/admin.service';
import { AgentService } from '../../core/services/agent.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { AgentCatalogItem, AgentCategory } from '../../models';

export type MarketplaceCategory =
  | 'all'
  | 'sales'
  | 'marketing'
  | 'finance'
  | 'research'
  | 'executive';

export type SortOption = 'rating' | 'runs' | 'name';

export interface MarketplaceAgent {
  id: string;
  catalogId: string;
  code: string;
  name: string;
  role: string;
  category: Exclude<MarketplaceCategory, 'all'>;
  statusLabel: string;
  isEnabled: boolean;
  rating: string;
  ratingValue: number;
  runsLabel: string;
  runsCount: number;
  bio: string;
  deliverablesLabel: string;
  deliverables: string[];
  metricLabel?: string;
  metricValue?: string;
  sparklinePath?: string;
  sparklineColor?: string;
  priceLabel: string;
  priceValue: string;
  avatarUrl: string;
  isSupervisor?: boolean;
}

const CATEGORY_MAP: Record<AgentCategory, Exclude<MarketplaceCategory, 'all'>> = {
  sales_specialist: 'sales',
  marketing_specialist: 'marketing',
  financial_analyst: 'finance',
  market_customer_researcher: 'research',
  cofounder_orchestrator: 'executive',
  pitch_advisor: 'executive'
};

@Component({
  selector: 'app-marketplace',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './marketplace.component.html',
  styleUrl: './marketplace.component.css'
})
export class MarketplaceComponent implements OnInit {
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private authService = inject(AuthService);
  private adminService = inject(AdminService);
  private agentService = inject(AgentService);
  private notificationService = inject(NotificationService);
  private workspaceService = inject(WorkspaceService);

  @ViewChild('searchInput') searchInputRef?: ElementRef<HTMLInputElement>;

  readonly searchQuery = signal<string>('');
  readonly selectedCategory = signal<MarketplaceCategory>('all');
  readonly sortBy = signal<SortOption>('rating');
  readonly hiredBanner = signal<string | null>(null);
  readonly isAuthenticated = this.authService.isAuthenticated;

  readonly hiredCatalogIds = computed(() => {
    return new Set(this.agentService.myWorkforce().map(agent => agent.catalog_id));
  });

  readonly hiredAgentNames = computed(() => {
    return new Set(this.agentService.myWorkforce().map(agent => agent.name.toLowerCase()));
  });

  readonly agents = computed<MarketplaceAgent[]>(() => {
    return this.agentService.catalog().map((item: AgentCatalogItem) => {
      const uiCat = CATEGORY_MAP[item.category] || 'executive';
      const isSupervisor = item.category === 'cofounder_orchestrator';
      return {
        id: item.name.toLowerCase(),
        catalogId: item.id,
        code: item.category.replace(/_/g, ' ').toUpperCase(),
        name: item.name,
        role: item.title,
        category: uiCat,
        statusLabel: !item.is_enabled
          ? 'Paused by Admin'
          : isSupervisor
          ? 'Always-On Governor'
          : 'Active Deployment Ready',
        isEnabled: item.is_enabled !== false,
        rating: (item.rating || 4.9).toFixed(2),
        ratingValue: item.rating || 4.9,
        runsLabel: isSupervisor ? 'Core Node' : `${item.reviews_count || 0} reviews`,
        runsCount: item.reviews_count || 0,
        bio: item.short_bio,
        deliverablesLabel: isSupervisor ? 'SUPERVISORY FUNCTIONS' : 'PRIMARY CAPABILITIES',
        deliverables: (item.tags?.length ? item.tags : item.capabilities || []).slice(0, 3),
        metricLabel: item.built_by || 'Mowuzzuf.ai Official',
        metricValue: `${item.reviews_count || 0} Reviews`,
        sparklinePath: 'M 2 22 L 22 18 L 42 15 L 62 10 L 82 6 L 98 3',
        sparklineColor: isSupervisor ? '#4F46E5' : '#10B981',
        priceLabel: isSupervisor ? 'PLATFORM LICENSE' : 'RUNTIME',
        priceValue: item.monthly_price === 0 ? 'Included' : `$${item.monthly_price}`,
        avatarUrl: item.avatar_url || 'assets/agents/alex.jpg',
        isSupervisor
      };
    });
  });

  readonly categories = computed(() => {
    const all = this.agents();
    return [
      { id: 'all' as MarketplaceCategory, label: 'All Roles', count: all.length },
      { id: 'sales' as MarketplaceCategory, label: 'Sales & Revenue', count: all.filter(a => a.category === 'sales').length },
      { id: 'marketing' as MarketplaceCategory, label: 'Growth & Marketing', count: all.filter(a => a.category === 'marketing').length },
      { id: 'finance' as MarketplaceCategory, label: 'Finance & Unit Economics', count: all.filter(a => a.category === 'finance').length },
      { id: 'research' as MarketplaceCategory, label: 'Research & Intelligence', count: all.filter(a => a.category === 'research').length },
      { id: 'executive' as MarketplaceCategory, label: 'Executive & Strategy', count: all.filter(a => a.category === 'executive').length }
    ];
  });

  readonly filteredAgents = computed(() => {
    const query = this.searchQuery().trim().toLowerCase();
    const category = this.selectedCategory();
    const sort = this.sortBy();

    const matches = this.agents().filter(agent => {
      const categoryOk = category === 'all' || agent.category === category;
      if (!categoryOk) return false;
      if (!query) return true;

      const haystack = [
        agent.name,
        agent.code,
        agent.role,
        agent.bio,
        ...agent.deliverables
      ].join(' ').toLowerCase();

      return haystack.includes(query);
    });

    return [...matches].sort((a, b) => {
      if (a.isSupervisor !== b.isSupervisor) {
        return a.isSupervisor ? 1 : -1;
      }
      if (sort === 'runs') return b.runsCount - a.runsCount;
      if (sort === 'name') return a.name.localeCompare(b.name);
      return b.ratingValue - a.ratingValue;
    });
  });

  readonly hiredCount = computed(() => {
    return this.agentService.myWorkforce().filter(a => a.category !== 'cofounder_orchestrator').length;
  });

  ngOnInit(): void {
    if (this.agentService.catalog().length === 0) {
      this.agentService.getCatalog().subscribe({ error: () => {} });
    }

    const wsId =
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id ||
      '';
    if (this.authService.isAuthenticated() && wsId && this.agentService.myWorkforce().length === 0) {
      this.agentService.getMyWorkforce(wsId).subscribe({ error: () => {} });
    }

    const intent = this.route.snapshot.queryParams['intent'];
    const agentId = this.route.snapshot.queryParams['agent'];
    if (intent === 'hire' && agentId && this.authService.isAuthenticated()) {
      const target = this.agents().find(a => a.id === agentId || a.catalogId === agentId);
      if (target && !this.isHiredAgent(target)) {
        this.hireIntoWorkspace(target);
      }
    }
  }

  @HostListener('window:keydown', ['$event'])
  onKeyDown(event: KeyboardEvent): void {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      this.searchInputRef?.nativeElement.focus();
    }
  }

  onSearchChange(value: string): void {
    this.searchQuery.set(value);
  }

  selectCategory(category: MarketplaceCategory): void {
    this.selectedCategory.set(category);
  }

  onSortChange(value: string): void {
    this.sortBy.set(value as SortOption);
  }

  resetFilters(): void {
    this.searchQuery.set('');
    this.selectedCategory.set('all');
    this.sortBy.set('rating');
    this.notificationService.showInfo('Filters Reset', `Displaying all ${this.agents().length} autonomous roles.`);
  }

  isHired(agentId: string): boolean {
    if (!this.authService.isAuthenticated()) {
      return false;
    }
    return this.hiredAgentNames().has(agentId.toLowerCase()) || this.hiredCatalogIds().has(agentId);
  }

  isHiredAgent(agent: MarketplaceAgent): boolean {
    return !!this.agentService.findHiredAgent(agent.catalogId, agent.name);
  }

  openAgentChat(agent: MarketplaceAgent): void {
    const hired = this.agentService.findHiredAgent(agent.catalogId, agent.name);
    if (hired) {
      this.router.navigate(['/chat'], { queryParams: { agentId: hired.id } });
      return;
    }
    if (this.authService.isAuthenticated()) {
      this.router.navigate(['/chat']);
      return;
    }
    this.router.navigate(['/employees']);
  }

  toggleHire(agent: MarketplaceAgent): void {
    if (!agent.isEnabled) {
      this.notificationService.showWarning(
        `${agent.name} Temporarily Paused`,
        `${agent.name} is currently paused by the Platform Administrator.`,
        'AGENT PAUSED'
      );
      return;
    }

    if (!this.adminService.siteConfig().allow_agent_hiring) {
      this.notificationService.showWarning(
        'Hiring Paused by Admin',
        'New specialist hiring is temporarily paused in Site Controls.',
        'ADMIN POLICY'
      );
      return;
    }

    if (!this.authService.isAuthenticated()) {
      this.notificationService.showWarning(
        'Sign In Required to Hire',
        `Please sign in or register first before hiring ${agent.name} into your workspace.`,
        'AUTH GUARD'
      );
      this.router.navigate(['/auth/login'], {
        queryParams: {
          returnUrl: '/marketplace',
          intent: 'hire',
          agent: agent.catalogId,
          agentName: agent.name
        }
      });
      return;
    }

    const hired = this.agentService.findHiredAgent(agent.catalogId, agent.name);
    if (hired) {
      this.router.navigate(['/chat'], { queryParams: { agentId: hired.id } });
      return;
    }

    this.hireIntoWorkspace(agent);
  }

  private hireIntoWorkspace(agent: MarketplaceAgent): void {
    const workspaceId =
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id ||
      '';

    if (!workspaceId) {
      this.notificationService.showError('No Active Workspace', 'Please select or create a workspace first.');
      return;
    }

    this.agentService
      .hireAgent(workspaceId, {
        catalog_id: agent.catalogId,
        custom_instructions: `Operate as ${agent.role} for ${this.workspaceService.activeWorkspace()?.name || 'our company'}.`
      })
      .subscribe({
        next: () => {
          const msg = `${agent.name} (${agent.role}) has been hired and added to your active workforce.`;
          this.hiredBanner.set(msg);
          this.notificationService.showSuccess(
            `${agent.name} Hired`,
            msg,
            `WORKSPACE • ${this.workspaceService.activeWorkspace()?.name || workspaceId}`
          );
        },
        error: (err) => {
          const detail = err?.error?.detail || `Could not provision ${agent.name}. Please verify your session and retry.`;
          this.notificationService.showError('Hire Action Failed', detail);
        }
      });
  }

  deployRoster(): void {
    if (!this.authService.isAuthenticated()) {
      this.notificationService.showWarning(
        'Sign In Required to Deploy',
        'Please sign in or create an account before deploying your AI roster.',
        'AUTH GUARD'
      );
      this.router.navigate(['/auth/login'], {
        queryParams: {
          returnUrl: '/employees',
          intent: 'deploy'
        }
      });
      return;
    }

    this.notificationService.showInfo('Opening Workforce', 'Taking you to your active AI Workforce Directory.');
    this.router.navigate(['/employees']);
  }
}
