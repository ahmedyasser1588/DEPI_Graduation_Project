import { Component, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import {
  AgentArchetype,
  WorkflowStep,
  HELPER_COMPONENTS,
  copyTextToClipboard
} from '../../shared/helper/helper';
import { AgentService } from '../../core/services/agent.service';

@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [CommonModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css'
})
export class LandingComponent {
  private agentService = inject(AgentService);

  readonly isCopied = signal<boolean>(false);
  readonly isApproved = signal<boolean>(false);

  readonly partners = [
    { name: 'VALO', color: '#D97706' },
    { name: 'ASTRALIS', color: '#4F46E5' },
    { name: 'NEXUS LABS', color: '#0D9488' },
    { name: 'KRONOS BIO', color: '#6366F1' },
    { name: 'PARAGON SYS', color: '#475569' }
  ];

  readonly agents = computed<AgentArchetype[]>(() => {
    const list = this.agentService.catalog();
    return list.map(item => ({
      id: item.name.toLowerCase(),
      catalogId: item.id,
      name: item.name,
      code: item.category.replace(/_/g, ' ').toUpperCase(),
      role: item.title,
      price: item.monthly_price === 0 ? 'Free' : `$${item.monthly_price}/mo`,
      rating: (item.rating || 4.9).toFixed(2),
      runs: `${item.reviews_count || 0} reviews`,
      bio: item.short_bio,
      skills: (item.tags?.length ? item.tags : item.capabilities || []).slice(0, 3),
      avatarUrl: item.avatar_url || 'assets/agents/alex.jpg',
      isSupervisor: item.category === 'cofounder_orchestrator'
    }));
  });

  readonly workflowSteps: WorkflowStep[] = [
    {
      step: 'STEP_01',
      title: 'Select Specialized Agents',
      description: 'Select your specialist AI employee from the public catalog based on required deliverables, tech stack integrations, and domain expertise.',
      tag: 'Latency: < 30 seconds provisioning',
      icon: 'M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4'
    },
    {
      step: 'STEP_02',
      title: 'Isolate Corporate Data Vault',
      description: 'Upload your brand documents (PDFs, pricing spreadsheets, call recordings, Notion pages) to your private, air-gapped encryption vault.',
      tag: 'Security: Zero LLM training on tenant data',
      icon: 'M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z'
    },
    {
      step: 'STEP_03',
      title: 'Approve & Native Sync',
      description: 'Approve autonomous deliverables with one click and sync execution outputs directly to Notion, HubSpot, Google Drive, or Gmail.',
      tag: 'Format: Push-clean markdown & APIs',
      icon: 'M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z'
    }
  ];

  async copyArtifact(): Promise<void> {
    const textToCopy = `// ARTIFACT STREAM: RAW AGENT OUTPUT
1.0 COLD CONVERSION OUTBOUND HOOKS
"Subject: Eliminating the 3-day close reconciliation lag before Q3 audit"
"Subject: {{First_Name}}, quick benchmark on treasury leakage at {{Company}}"

2.0 OBJECTION DEFENSE MATRIX (MANUAL SCRIPT)
> Objection: "We already use Workday for this."
> Pivot Response: "Understood. 40% of our mid-market clients maintain Workday as their core system of record; our AI worker sits purely as the autonomous reconciliation layer on top, saving your controllers 14 hours per week."`;

    await copyTextToClipboard(textToCopy);
    this.isCopied.set(true);
    setTimeout(() => this.isCopied.set(false), 2200);
  }

  toggleApprove(): void {
    this.isApproved.update(val => !val);
  }
}
