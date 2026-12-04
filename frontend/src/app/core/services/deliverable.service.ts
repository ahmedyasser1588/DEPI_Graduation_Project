import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, of, tap, delay } from 'rxjs';
import { environment } from '../../../environments/environment';
import { Deliverable, DeliverableStatus, DeliverableType } from '../../models';

@Injectable({
  providedIn: 'root'
})
export class DeliverableService {
  private readonly baseUrl = `${environment.apiBaseUrl}/deliverables`;

  private deliverablesSignal = signal<Deliverable[]>([
    {
      id: 'del_strat_6',
      workspace_id: '67493a1f9e2b1a001c234567',
      hired_agent_id: 'hired_nora_02',
      conversation_id: 'conv_nora',
      tracking_code: 'STRAT-6',
      title: '30-Day Omnichannel Growth Sprint & GTM Blueprint',
      deliverable_type: 'MARKETING_PLAN',
      summary:
        'A multi-channel customer acquisition plan targeting DTC streetwear fashion buyers, featuring viral TikTok creator seedings, Instagram Carousels, and high-converting retargeting loops.',
      content_markdown: `### Phase 1: Foundation & Audience Resonance (Days 1-7)
- **Objective:** Establish core brand hook and pixel tracking.
- **Key Actions:**
  1. Launch 5 micro-influencer product seeding kits.
  2. Implement Meta Conversions API & TikTok Pixel.
  3. Deploy 3 high-hook short-form video reels focusing on sustainable fabric durability.

### Phase 2: Rapid Testing & Traction (Days 8-20)
- **A/B Split Test:** Hook A ("Stop buying fast fashion") vs Hook B ("Streetwear built to outlast your sneakers").
- **Target CAC:** < $18.50 per acquired customer.
- **Expected ROAS:** 3.4x on initial $500 spend.

### Phase 3: Scaling & Retention Sequence (Days 21-30)
- Activate post-purchase SMS thank-you sequence with a 15% VIP referral coupon.
- Sync final performance matrix directly to Notion Company HQ.`,
      status: 'APPROVED',
      synced_integration: 'Notion',
      synced_external_url: 'https://notion.so/mowuzzuf/strat-6-30-day-growth-sprint',
      created_at: new Date(Date.now() - 86400000 * 2).toISOString()
    },
    {
      id: 'del_fin_1',
      workspace_id: '67493a1f9e2b1a001c234567',
      hired_agent_id: 'hired_salma_05',
      conversation_id: 'conv_salma',
      tracking_code: 'FIN-1',
      title: '18-Month Runway Burn & CAC/LTV Sensitivity Matrix',
      deliverable_type: 'FINANCIAL_MODEL',
      summary:
        'Deterministic financial forecasting model factoring gross margin expansion, pay-per-hire employee savings, and cash runway projections through Q4.',
      content_markdown: `### Unit Economics Breakdown
- **Average Order Value (AOV):** $74.50
- **Cost of Goods Sold (COGS):** $22.00 (70.4% Gross Margin)
- **Blended CAC:** $16.80
- **LTV / CAC Ratio:** 4.43x (Target: > 3.0x)

### Monthly Cash Burn Forecast
| Quarter | Projected Revenue | Operating Expenses | Net Cash Burn | Runway Remaining |
| :--- | :--- | :--- | :--- | :--- |
| **Q1 2027** | $35,000 | $18,000 | -$12,000 | 17.5 Months |
| **Q2 2027** | $62,000 | $26,000 | -$8,000 | 16.2 Months |
| **Q3 2027** | $110,000 | $38,000 | +$14,000 | Cash-flow positive |`,
      status: 'DRAFT',
      created_at: new Date(Date.now() - 86400000).toISOString()
    }
  ]);

  readonly deliverables = computed(() => this.deliverablesSignal());

  constructor(private http: HttpClient) {}

  getDeliverables(): Observable<Deliverable[]> {
    return of(this.deliverablesSignal());
  }

  updateDeliverableStatus(id: string, status: DeliverableStatus, feedback?: string): Observable<Deliverable> {
    const list = this.deliverablesSignal();
    const target = list.find(d => d.id === id);
    if (!target) {
      throw new Error('Deliverable not found');
    }

    const updated: Deliverable = {
      ...target,
      status,
      user_feedback: feedback || target.user_feedback,
      updated_at: new Date().toISOString()
    };

    this.deliverablesSignal.update(all => all.map(d => (d.id === id ? updated : d)));
    return of(updated).pipe(delay(400));
  }

  syncToNotion(id: string): Observable<{ status: string; url: string }> {
    const list = this.deliverablesSignal();
    const target = list.find(d => d.id === id);
    const mockUrl = `https://notion.so/mowuzzuf/${target?.tracking_code.toLowerCase() || 'doc'}`;

    return of({ status: 'SYNCED', url: mockUrl }).pipe(
      delay(800),
      tap(() => {
        this.deliverablesSignal.update(all =>
          all.map(d =>
            d.id === id
              ? {
                  ...d,
                  status: 'SYNCED_TO_INTEGRATION',
                  synced_integration: 'Notion',
                  synced_external_url: mockUrl
                }
              : d
          )
        );
      })
    );
  }

  createMockDeliverable(
    agentName: string,
    category: string = 'marketing_specialist',
    conversationId: string,
    prompt: string
  ): Deliverable {
    const codeNum = Math.floor(Math.random() * 90) + 10;
    let type: DeliverableType = 'MARKETING_PLAN';
    let codePrefix = 'DOC';

    if (category === 'marketing_specialist') {
      type = 'MARKETING_PLAN';
      codePrefix = 'STRAT';
    } else if (category === 'financial_analyst') {
      type = 'FINANCIAL_MODEL';
      codePrefix = 'FIN';
    } else if (category === 'pitch_advisor') {
      type = 'PITCH_DECK';
      codePrefix = 'PITCH';
    } else if (category === 'sales_specialist') {
      type = 'SALES_SCRIPT';
      codePrefix = 'SALES';
    } else if (category === 'market_researcher') {
      type = 'MARKET_RESEARCH';
      codePrefix = 'RES';
    }

    const deliverable: Deliverable = {
      id: `del_${Date.now()}`,
      workspace_id: '67493a1f9e2b1a001c234567',
      hired_agent_id: `hired_${agentName.toLowerCase()}`,
      conversation_id: conversationId,
      tracking_code: `${codePrefix}-${codeNum}`,
      title: `${agentName}'s Strategy Deliverable: ${prompt.slice(0, 40)}...`,
      deliverable_type: type,
      summary: `Structured blueprint generated based on prompt: "${prompt}". Grounded with active brand parameters.`,
      content_markdown: `## Executive Overview\nThis deliverable was formulated specifically for your workspace.\n\n### Key Deliverables & Milestones\n1. **Immediate Action:** Implement high-priority findings.\n2. **Metrics:** Track engagement and weekly KPIs.\n3. **Review:** Review and iterate based on founder feedback.`,
      status: 'DRAFT',
      created_at: new Date().toISOString()
    };

    this.deliverablesSignal.update(list => [deliverable, ...list]);
    return deliverable;
  }
}
