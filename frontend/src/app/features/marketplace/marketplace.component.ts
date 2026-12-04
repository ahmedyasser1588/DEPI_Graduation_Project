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
  code: string;
  name: string;
  role: string;
  category: Exclude<MarketplaceCategory, 'all'>;
  statusLabel: string;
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

  private readonly catalogMap: Record<string, string> = {
    karim: 'cat_karim_03',
    nora: 'cat_nora_02',
    salma: 'cat_salma_05',
    tarek: 'cat_tarek_04',
    youssef: 'cat_youssef_06',
    alex: 'cat_alex_01'
  };

  readonly hiredAgentIds = computed(() => {
    const workforce = this.agentService.myWorkforce();
    const ids = new Set<string>();
    for (const agent of workforce) {
      ids.add(agent.name.toLowerCase());
    }
    return ids;
  });

  readonly agents: MarketplaceAgent[] = [
    {
      id: 'karim',
      code: 'WRK-SLS-01',
      name: 'Karim',
      role: 'Sales Specialist & Deal Closer',
      category: 'sales',
      statusLabel: 'Active Deployment Ready',
      rating: '4.98',
      ratingValue: 4.98,
      runsLabel: '142 runs',
      runsCount: 142,
      bio: 'Ex-SaaS VP-level sales rigor. Crafts cold outreach sequences, handles tough price objections, drafts full enterprise playbooks, and scores inbound leads via BANT framework.',
      deliverablesLabel: 'PRIMARY DELIVERABLES',
      deliverables: ['B2B Playbooks', 'Objection Guides', 'ICP Scoring Sheet'],
      metricLabel: 'Avg Objection Win-Rate',
      metricValue: '88.4%',
      sparklinePath: 'M 2 22 L 18 19 L 34 20 L 50 13 L 66 14 L 82 7 L 98 3',
      sparklineColor: '#10B981',
      priceLabel: 'RUNTIME',
      priceValue: '$5',
      avatarUrl: 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'nora',
      code: 'WRK-MKT-02',
      name: 'Nora',
      role: 'Growth Marketing & Acquisition',
      category: 'marketing',
      statusLabel: 'Active Deployment Ready',
      rating: '4.95',
      ratingValue: 4.95,
      runsLabel: '118 runs',
      runsCount: 118,
      bio: 'Specialist in PLG funnels, viral marketing loops, LinkedIn thought-leadership architectures, and paid CAC reduction.',
      deliverablesLabel: 'PRIMARY DELIVERABLES',
      deliverables: ['Funnel Map', 'Ad Copy Matrix', 'Conversion Audit'],
      metricLabel: 'Modeled Blended CAC',
      metricValue: '-34.2%',
      sparklinePath: 'M 2 5 L 18 7 L 34 6 L 50 12 L 66 13 L 82 18 L 98 22',
      sparklineColor: '#4F46E5',
      priceLabel: 'RUNTIME',
      priceValue: '$5',
      avatarUrl: 'https://images.unsplash.com/photo-1494790108377-be9c29b29330?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'salma',
      code: 'WRK-FIN-03',
      name: 'Salma',
      role: 'Financial Modeling & Unit Economics',
      category: 'finance',
      statusLabel: 'Active Deployment Ready',
      rating: '4.99',
      ratingValue: 4.99,
      runsLabel: '231 runs',
      runsCount: 231,
      bio: 'Financial engineering trained on top-tier VC underwriting. Builds 3-statement forecast models, unit economic health checks, and cash runway alerts.',
      deliverablesLabel: 'PRIMARY DELIVERABLES',
      deliverables: ['24-Mo Forecast', 'Cap Table Sim', 'Cash Burn Ledger'],
      metricLabel: 'Variance Accuracy',
      metricValue: '99.7%',
      sparklinePath: 'M 2 14 L 22 14 L 42 13 L 62 12 L 82 11 L 98 11',
      sparklineColor: '#10B981',
      priceLabel: 'RUNTIME',
      priceValue: '$5',
      avatarUrl: 'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'tarek',
      code: 'WRK-INT-04',
      name: 'Tarek',
      role: 'Market Sizing & Competitor Researcher',
      category: 'research',
      statusLabel: 'Active Deployment Ready',
      rating: '4.92',
      ratingValue: 4.92,
      runsLabel: '89 runs',
      runsCount: 89,
      bio: 'Gathers competitive intelligence, sizes addressable markets (TAM/SAM/SOM), and tears down competitor pricing.',
      deliverablesLabel: 'PRIMARY DELIVERABLES',
      deliverables: ['Competitive Moat', 'Market Sizing', 'Pricing Teardowns'],
      metricLabel: 'Sources Synthesized / Run',
      metricValue: '42+ Citations',
      sparklinePath: 'M 2 21 L 20 18 L 38 14 L 56 15 L 74 9 L 98 4',
      sparklineColor: '#4F46E5',
      priceLabel: 'RUNTIME',
      priceValue: '$5',
      avatarUrl: 'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'youssef',
      code: 'WRK-INV-05',
      name: 'Youssef',
      role: 'Pitch Advisor & Investor Narrative',
      category: 'executive',
      statusLabel: 'Active Deployment Ready',
      rating: '4.97',
      ratingValue: 4.97,
      runsLabel: '174 runs',
      runsCount: 174,
      bio: 'Specialized in crafting institutional pitch decks, investor data rooms, and preemptive objection handling for seed and Series A.',
      deliverablesLabel: 'PRIMARY DELIVERABLES',
      deliverables: ['12-Slide Blueprint', 'Investor Q&A FAQ', 'Data Room Spec'],
      metricLabel: 'Deck Term-Sheet Pass Rate',
      metricValue: '91.8%',
      sparklinePath: 'M 2 22 L 20 20 L 38 17 L 56 15 L 74 9 L 98 3',
      sparklineColor: '#10B981',
      priceLabel: 'RUNTIME',
      priceValue: '$5',
      avatarUrl: 'https://images.unsplash.com/photo-1472099645785-5658abf4ff4e?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'alex',
      code: 'SUPERVISOR',
      name: 'Alex',
      role: 'Strategic Co-Founder & Supervisor',
      category: 'executive',
      statusLabel: 'Always-On Governor',
      rating: '5.00',
      ratingValue: 5.0,
      runsLabel: 'Core Node',
      runsCount: 999,
      bio: 'Autonomous meta-agent supervising your entire hired roster. Reviews deliverables before you see them and aligns cross-functional outputs.',
      deliverablesLabel: 'SUPERVISORY FUNCTIONS',
      deliverables: ['Pre-Execution Audit', 'Roster Synchronization', 'Autonomous QA'],
      priceLabel: 'PLATFORM LICENSE',
      priceValue: 'Included',
      avatarUrl: 'https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?auto=format&fit=crop&w=256&q=80',
      isSupervisor: true
    }
  ];

  readonly categories = computed(() => [
    { id: 'all' as MarketplaceCategory, label: 'All Roles', count: this.agents.length },
    { id: 'sales' as MarketplaceCategory, label: 'Sales & Revenue', count: this.agents.filter(a => a.category === 'sales').length },
    { id: 'marketing' as MarketplaceCategory, label: 'Growth & Marketing', count: this.agents.filter(a => a.category === 'marketing').length },
    { id: 'finance' as MarketplaceCategory, label: 'Finance & Unit Economics', count: this.agents.filter(a => a.category === 'finance').length },
    { id: 'research' as MarketplaceCategory, label: 'Research & Intelligence', count: this.agents.filter(a => a.category === 'research').length },
    { id: 'executive' as MarketplaceCategory, label: 'Executive & Strategy', count: this.agents.filter(a => a.category === 'executive').length }
  ]);

  readonly filteredAgents = computed(() => {
    const query = this.searchQuery().trim().toLowerCase();
    const category = this.selectedCategory();
    const sort = this.sortBy();

    const matches = this.agents.filter(agent => {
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
    // Exclude default Alex supervisor from paid specialist count
    return Array.from(this.hiredAgentIds()).filter(id => id !== 'alex').length;
  });

  ngOnInit(): void {
    const intent = this.route.snapshot.queryParams['intent'];
    const agentId = this.route.snapshot.queryParams['agent'];
    if (intent === 'hire' && agentId && this.authService.isAuthenticated()) {
      const target = this.agents.find(a => a.id === agentId);
      if (target && !this.isHired(target.id)) {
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
    this.notificationService.showInfo('Filters Reset', `Displaying all ${this.agents.length} autonomous roles.`);
  }

  isHired(agentId: string): boolean {
    if (!this.authService.isAuthenticated()) {
      return false;
    }
    return this.hiredAgentIds().has(agentId);
  }

  toggleHire(agent: MarketplaceAgent): void {
    const catalogId = this.catalogMap[agent.id] || '';
    if (catalogId && !this.adminService.isAgentEnabled(catalogId)) {
      this.notificationService.showWarning(
        `${agent.name} Temporarily Paused`,
        `${agent.name} is currently paused by the Platform Administrator.`,
        'AGENT PAUSED'
      );
      return;
    }

    if (!this.adminService.siteConfig().allowAgentHiring) {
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
          agent: agent.id,
          agentName: agent.name
        }
      });
      return;
    }

    if (this.isHired(agent.id)) {
      this.notificationService.showInfo(
        `${agent.name} Already Active`,
        'Opening your Workforce Directory to manage or chat with this specialist.'
      );
      this.router.navigate(['/employees']);
      return;
    }

    this.hireIntoWorkspace(agent);
  }

  private hireIntoWorkspace(agent: MarketplaceAgent): void {
    const workspaceId = this.workspaceService.activeWorkspace().id;
    const catalogId = this.catalogMap[agent.id] || 'cat_karim_03';
    this.agentService
      .hireAgent(workspaceId, {
        catalog_id: catalogId,
        custom_instructions: `Operate as ${agent.role} for ${this.workspaceService.activeWorkspace().name}.`
      })
      .subscribe({
        next: () => {
          const msg = `${agent.name} (${agent.role}) has been hired and added to your active workforce.`;
          this.hiredBanner.set(msg);
          this.notificationService.showSuccess(
            `${agent.name} Hired`,
            msg,
            `WORKSPACE • ${this.workspaceService.activeWorkspace().name}`
          );
        },
        error: () => {
          this.notificationService.showError(
            'Hire Action Failed',
            `Could not provision ${agent.name}. Please verify your session and retry.`
          );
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
          returnUrl: '/onboarding',
          intent: 'deploy'
        }
      });
      return;
    }

    const firstSelected = Array.from(this.hiredAgentIds()).find(id => id !== 'alex');
    this.notificationService.showInfo('Deploying Roster', 'Proceeding to workspace & knowledge vault deployment.');
    this.router.navigate(['/onboarding'], {
      queryParams: firstSelected ? { agent: firstSelected } : undefined
    });
  }
}
