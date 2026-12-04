import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap, of, catchError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { AgentCatalogItem, HiredAgent, AgentHireRequest } from '../../models';
import { AdminService } from './admin.service';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root'
})
export class AgentService {
  private readonly baseUrl = `${environment.apiBaseUrl}/agents`;

  private defaultCatalog: AgentCatalogItem[] = [
    {
      id: 'cat_alex_01',
      name: 'Alex',
      title: 'AI Cofounder & Orchestrator',
      category: 'orchestrator',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150&auto=format&fit=crop&q=80',
      short_bio: 'Cross-functional company reasoning, strategic roadmap delegation, and brand context preservation.',
      rating: 5.0,
      reviews_count: 84,
      is_star_agent: true,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['Strategy', 'Roadmap', 'Orchestration', 'Brand Memory'],
      monthly_price: 0,
      capabilities: ['rag_tool', 'web_search', 'database']
    },
    {
      id: 'cat_nora_02',
      name: 'Nora',
      title: 'Growth Marketing Specialist',
      category: 'marketing_specialist',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1580489944761-15a19d654956?w=150&auto=format&fit=crop&q=80',
      short_bio: 'Data-driven GTM launch strategies, 30-day organic growth sprints, and platform-specific acquisition campaigns.',
      rating: 4.9,
      reviews_count: 52,
      is_star_agent: true,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['GTM Strategy', 'Content Calendars', 'Paid Ads', 'Notion Sync'],
      monthly_price: 5.0,
      capabilities: ['rag_tool', 'web_search']
    },
    {
      id: 'cat_karim_03',
      name: 'Karim',
      title: 'Deal Closer & Outbound Lead',
      category: 'sales_specialist',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?w=150&auto=format&fit=crop&q=80',
      short_bio: 'B2B MEDDIC discovery scripts, multi-touch cold outreach sequences, and objection-handling playbooks.',
      rating: 4.8,
      reviews_count: 39,
      is_star_agent: false,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['Sales Funnels', 'Discovery Calls', 'Cold Email', 'Objection Handling'],
      monthly_price: 5.0,
      capabilities: ['rag_tool', 'web_search']
    },
    {
      id: 'cat_tarek_04',
      name: 'Tarek',
      title: 'Market & Customer Researcher',
      category: 'market_researcher',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?w=150&auto=format&fit=crop&q=80',
      short_bio: 'Evidence-backed competitor benchmarking, TAM/SAM/SOM market sizing, and ICP validation.',
      rating: 4.9,
      reviews_count: 44,
      is_star_agent: false,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['Competitor Intel', 'Market Sizing', 'Customer Interviews', 'SWOT'],
      monthly_price: 5.0,
      capabilities: ['rag_tool', 'web_search']
    },
    {
      id: 'cat_salma_05',
      name: 'Salma',
      title: 'Financial Analyst & Quant Modeler',
      category: 'financial_analyst',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?w=150&auto=format&fit=crop&q=80',
      short_bio: 'Assumption-driven financial models, CAC/LTV unit economics, runway burn forecasting, and pricing sensitivity.',
      rating: 5.0,
      reviews_count: 67,
      is_star_agent: true,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['Unit Economics', 'Financial Modeling', 'Runway', 'Pricing Strategy'],
      monthly_price: 5.0,
      capabilities: ['calculator', 'rag_tool']
    },
    {
      id: 'cat_youssef_06',
      name: 'Youssef',
      title: 'Pitch Advisor & Storyteller',
      category: 'pitch_advisor',
      source: 'OFFICIAL',
      avatar_url: 'https://images.unsplash.com/photo-1472099645785-5658abf4ff4e?w=150&auto=format&fit=crop&q=80',
      short_bio: 'Compelling investor deck storyline structuring, slide-by-slide blueprints, and rigorous VC Q&A practice.',
      rating: 4.8,
      reviews_count: 31,
      is_star_agent: false,
      is_official: true,
      built_by: 'Mowuzzuf.ai Official',
      tags: ['Pitch Decks', 'Investor Narrative', 'VC Q&A', 'Slide Blueprints'],
      monthly_price: 5.0,
      capabilities: ['rag_tool', 'web_search']
    }
  ];

  private catalogSignal = signal<AgentCatalogItem[]>(this.defaultCatalog);
  private myWorkforceSignal = signal<HiredAgent[]>([
    {
      id: 'hired_alex_core',
      workspace_id: '67493a1f9e2b1a001c234567',
      catalog_id: 'cat_alex_01',
      name: 'Alex',
      title: 'AI Cofounder & Orchestrator',
      category: 'orchestrator',
      avatar_url: 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150&auto=format&fit=crop&q=80',
      status: 'ACTIVE',
      monthly_price: 0,
      custom_instructions: 'Act as the lead strategist. Prioritize sustainable margins.',
      created_at: new Date().toISOString()
    }
  ]);

  readonly catalog = computed(() => this.catalogSignal());
  readonly myWorkforce = computed(() => this.myWorkforceSignal());

  private readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);

  private readonly WORKFORCE_KEY = 'mwz_my_workforce';

  constructor(private http: HttpClient) {
    this.restoreWorkforce();
  }

  private get storage(): Storage | null {
    try {
      return typeof window !== 'undefined' && typeof window.localStorage !== 'undefined'
        ? window.localStorage
        : null;
    } catch {
      return null;
    }
  }

  private restoreWorkforce(): void {
    const store = this.storage;
    if (!store) return;
    try {
      const raw = store.getItem(this.WORKFORCE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as HiredAgent[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          this.myWorkforceSignal.set(parsed);
        }
      }
    } catch {
      // Ignore invalid cache
    }
  }

  private persistWorkforce(): void {
    const store = this.storage;
    if (!store) return;
    try {
      store.setItem(this.WORKFORCE_KEY, JSON.stringify(this.myWorkforceSignal()));
    } catch {
      // Ignore storage quota errors
    }
  }

  getCatalog(): Observable<AgentCatalogItem[]> {
    return this.http.get<AgentCatalogItem[]>(`${this.baseUrl}/catalog`).pipe(
      catchError(() => of(this.defaultCatalog)),
      tap(items => {
        if (items && items.length > 0) {
          this.catalogSignal.set(items);
        }
      })
    );
  }

  hireAgent(workspaceId: string, request: AgentHireRequest): Observable<HiredAgent> {
    return this.http.post<HiredAgent>(`${this.baseUrl}/hire?workspace_id=${workspaceId}`, request).pipe(
      catchError(() => {
        const template = this.catalogSignal().find(c => c.id === request.catalog_id) || this.defaultCatalog[1];
        const mockedHired: HiredAgent = {
          id: `hired_${Date.now()}`,
          workspace_id: workspaceId,
          catalog_id: template.id,
          name: template.name,
          title: template.title,
          category: template.category,
          avatar_url: template.avatar_url,
          status: 'ACTIVE',
          monthly_price: template.monthly_price,
          custom_instructions: request.custom_instructions,
          created_at: new Date().toISOString()
        };
        return of(mockedHired);
      }),
      tap(hired => {
        this.myWorkforceSignal.update(list => {
          const exists = list.some(a => a.id === hired.id);
          return exists ? list : [...list, hired];
        });
        this.persistWorkforce();
        const actorEmail = this.authService.currentUser()?.email || '';
        if (actorEmail) {
          this.adminService.recordAgentUsage(hired.catalog_id, actorEmail, 'HIRE');
        }
      })
    );
  }

  getMyWorkforce(workspaceId: string): Observable<HiredAgent[]> {
    return this.http.get<HiredAgent[]>(`${this.baseUrl}/my-workforce/${workspaceId}`).pipe(
      catchError(() => of(this.myWorkforceSignal())),
      tap(workforce => {
        if (workforce && workforce.length > 0) {
          this.myWorkforceSignal.set(workforce);
        }
      })
    );
  }

  updateCustomInstructions(hiredId: string, instructions: string): void {
    this.myWorkforceSignal.update(list =>
      list.map(agent => (agent.id === hiredId ? { ...agent, custom_instructions: instructions } : agent))
    );
    this.persistWorkforce();
  }

  decommissionAgent(hiredId: string): void {
    this.myWorkforceSignal.update(list => list.filter(a => a.id !== hiredId));
    this.persistWorkforce();
  }
}
