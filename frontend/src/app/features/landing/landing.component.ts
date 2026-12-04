import { Component, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import {
  AgentArchetype,
  WorkflowStep,
  HELPER_COMPONENTS,
  copyTextToClipboard
} from '../../shared/helper/helper';

@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [CommonModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.css'
})
export class LandingComponent {
  readonly isCopied = signal<boolean>(false);
  readonly isApproved = signal<boolean>(false);

  readonly partners = [
    { name: 'VALO', color: '#D97706' },
    { name: 'ASTRALIS', color: '#4F46E5' },
    { name: 'NEXUS LABS', color: '#0D9488' },
    { name: 'KRONOS BIO', color: '#6366F1' },
    { name: 'PARAGON SYS', color: '#475569' }
  ];

  readonly agents: AgentArchetype[] = [
    {
      id: 'karim',
      name: 'Karim',
      code: 'SLS-401',
      role: 'Sales Specialist & Deal Closer',
      price: '$5/mo',
      rating: '4.98',
      runs: '142 runs',
      bio: 'Analyzes deal objections, crafts multi-touch hyper-personalized outbound cadences, and orchestrates CRM stages autonomously.',
      skills: ['B2B Cold Outreach', 'Objection Handling', 'Enterprise CRM Sync'],
      avatarUrl: 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'nora',
      name: 'Nora',
      code: 'MKT-204',
      role: 'Growth Marketing & Acquisition',
      price: '$5/mo',
      rating: '4.95',
      runs: '118 runs',
      bio: 'Engineers viral conversion loops, crafts high-intent search and landing-page copy, and optimizes paid ad creative iterations.',
      skills: ['CAC Optimization', 'Content Loops', 'Copywriting'],
      avatarUrl: 'https://images.unsplash.com/photo-1494790108377-be9c29b29330?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'salma',
      name: 'Salma',
      code: 'FIN-901',
      role: 'Financial Modeling & Unit Economics',
      price: '$5/mo',
      rating: '4.99',
      runs: '231 runs',
      bio: 'Simulates dynamic cash burn scenarios, calculates cohort LTV/CAC ratios, and outputs audit-ready pro-forma spreadsheets.',
      skills: ['Runway Forecasting', 'Cap Table', 'LTV/CAC Math'],
      avatarUrl: 'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'tarek',
      name: 'Tarek',
      code: 'RES-105',
      role: 'Market Sizing & Competitor Intelligence',
      price: '$5/mo',
      rating: '4.92',
      runs: '89 runs',
      bio: 'Monitors public SEC 10-K filings, parses competitor pricing changes, and formulates rigorous bottom-up TAM/SAM/SOM boundaries.',
      skills: ['TAM/SAM/SOM', 'Moat Analysis', 'SEC Filings'],
      avatarUrl: 'https://images.unsplash.com/photo-1500648767791-00dcc994a43e?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'youssef',
      name: 'Youssef',
      code: 'PITCH-012',
      role: 'Pitch Advisor & Narrative Architect',
      price: '$5/mo',
      rating: '4.97',
      runs: '174 runs',
      bio: 'Stress-tests investor thesis decks, structures data room information architecture, and simulates partner-level memo-diligence Q&A.',
      skills: ['Series A Pitch Deck', 'Data Room Prep', 'Investor Q&A'],
      avatarUrl: 'https://images.unsplash.com/photo-1472099645785-5658abf4ff4e?auto=format&fit=crop&w=256&q=80'
    },
    {
      id: 'alex',
      name: 'Alex',
      code: 'SUPERVISOR',
      role: 'Strategic Co-Founder & Supervisor',
      price: 'Free',
      rating: '5.00',
      runs: 'Core Node',
      bio: 'Coordinates multi-agent workflows, reviews deliverables against founder OKRs before delivery, and manages autonomous task handoffs.',
      skills: ['Cross-Agent Orchestration', 'OKR Tracking', 'Autonomous QA'],
      avatarUrl: 'https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?auto=format&fit=crop&w=256&q=80',
      isSupervisor: true
    }
  ];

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
