import { Component, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { HELPER_COMPONENTS } from '../../shared/helper/helper';

interface ComparisonRow {
  criterion: string;
  subtitle: string;
  generic: string;
  mowuzzuf: string;
}

@Component({
  selector: 'app-how-it-works',
  standalone: true,
  imports: [CommonModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './how-it-works.component.html',
  styleUrl: './how-it-works.component.css'
})
export class HowItWorksComponent {
  readonly isDeliverableApproved = signal<boolean>(false);
  readonly isSyncedToNotion = signal<boolean>(false);

  readonly heroTrustPills = [
    '100% Deterministic Grounding',
    'Zero LLM Retention',
    'Air-Gapped ChromaDB Vaults'
  ];

  readonly comparisonRows: ComparisonRow[] = [
    {
      criterion: 'Corporate Memory',
      subtitle: 'Context retention & recall',
      generic: 'Disposable session resets; context lost when thread closes',
      mowuzzuf: 'Persistent tenant-isolated ChromaDB vault with verified recall'
    },
    {
      criterion: 'Commercial Model',
      subtitle: 'Cost predictability',
      generic: '$20–$200/mo arbitrary metered token surcharges',
      mowuzzuf: 'Flat $5/seat per specialized autonomous employee'
    },
    {
      criterion: 'Deliverable Output',
      subtitle: 'Production usability',
      generic: 'Ephemeral conversational text needing manual reformatting',
      mowuzzuf: 'Versioned, structured playbooks, financial models, & Notion pages'
    },
    {
      criterion: 'Action Safeguards',
      subtitle: 'Execution governance',
      generic: 'Hallucinates actions without sign-off or audit capability',
      mowuzzuf: 'Strict Human-in-the-Loop approval before any external trigger'
    },
    {
      criterion: 'Multi-Agent Synergy',
      subtitle: 'Cross-functional handoffs',
      generic: 'Isolated single-prompt windows with no inter-agent routing',
      mowuzzuf: 'Autonomous Supervisor Alex orchestrates specialized team pipelines'
    }
  ];

  toggleDeliverableApproval(): void {
    this.isDeliverableApproved.update(v => !v);
  }

  syncToNotion(): void {
    this.isSyncedToNotion.set(true);
    setTimeout(() => this.isSyncedToNotion.set(false), 2500);
  }
}
