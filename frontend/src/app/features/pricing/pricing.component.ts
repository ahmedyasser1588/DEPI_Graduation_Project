import { Component, computed, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';
import { HELPER_COMPONENTS } from '../../shared/helper/helper';

interface MatrixRow {
  capability: string;
  starter: string;
  payAsYouHire: string;
  enterprise: string;
  highlightPay?: boolean;
  highlightEnterprise?: boolean;
}

interface MatrixSection {
  title: string;
  rows: MatrixRow[];
}

interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

@Component({
  selector: 'app-pricing',
  standalone: true,
  imports: [CommonModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './pricing.component.html',
  styleUrl: './pricing.component.css'
})
export class PricingComponent {
  readonly billingCycle = signal<'monthly' | 'annual'>('monthly');
  readonly openFaqId = signal<string | null>(null);

  readonly payAsYouHirePrice = computed(() =>
    this.billingCycle() === 'annual' ? '$4' : '$5'
  );

  readonly enterprisePrice = computed(() =>
    this.billingCycle() === 'annual' ? '$39' : '$49'
  );

  readonly matrixSections: MatrixSection[] = [
    {
      title: '1.0 AUTONOMOUS WORKFORCE & AGENT ROSTER',
      rows: [
        {
          capability: 'Alex (AI Co-Founder & Supervisor)',
          starter: '✓ Included',
          payAsYouHire: '✓ Included',
          enterprise: '✓ Priority Routing'
        },
        {
          capability: 'Specialist Roster (Karim, Nora, Salma, Tarek, Youssef)',
          starter: 'Preview Only',
          payAsYouHire: '$5/seat/month per agent',
          enterprise: '✓ All 5 Included',
          highlightPay: true
        },
        {
          capability: 'Dynamic Template Swapping',
          starter: '—',
          payAsYouHire: '✓ 1-Click Swap',
          enterprise: '✓ Simultaneous Full Access'
        },
        {
          capability: 'Autonomous Multi-Agent Collaboration',
          starter: '—',
          payAsYouHire: 'Between Hired Bots',
          enterprise: '✓ Full Squad Synced'
        }
      ]
    },
    {
      title: '2.0 KNOWLEDGE VAULT & CONTEXT MEMORY',
      rows: [
        {
          capability: 'Company Document Ingestion',
          starter: 'Up to 5 Docs (5MB max)',
          payAsYouHire: 'Up to 50 Docs (50MB)',
          enterprise: 'Unlimited Documents',
          highlightEnterprise: true
        },
        {
          capability: 'ChromaDB Isolated Vector Partitioning',
          starter: '—',
          payAsYouHire: '✓ AES-256 Isolated',
          enterprise: '✓ Multi-Shard Isolation'
        },
        {
          capability: 'Automated Google Drive / Cloud Sync',
          starter: '—',
          payAsYouHire: 'Daily Scheduled Sync',
          enterprise: '✓ Real-Time Webhook Push'
        }
      ]
    },
    {
      title: '3.0 DELIVERABLES & EXTERNAL CONNECTORS',
      rows: [
        {
          capability: 'Deliverable Exports',
          starter: 'Markdown Export',
          payAsYouHire: 'Notion, PDF, Markdown',
          enterprise: 'Notion, CRM, HubSpot, API',
          highlightEnterprise: true
        },
        {
          capability: 'Direct Outbound Dispatch Staging',
          starter: '—',
          payAsYouHire: '✓ 1-Click Send Approval',
          enterprise: '✓ Automated Draft Queue'
        },
        {
          capability: 'REST API & Outgoing Webhook Triggers',
          starter: '—',
          payAsYouHire: '—',
          enterprise: '✓ Full API Access'
        }
      ]
    },
    {
      title: '4.0 SECURITY & GOVERNANCE',
      rows: [
        {
          capability: 'Mandatory Human-in-the-Loop Sign-off',
          starter: '✓ Mandatory',
          payAsYouHire: '✓ Mandatory',
          enterprise: '✓ Granular Policy Engine'
        },
        {
          capability: 'Action Audit Log Retention',
          starter: '7 Days',
          payAsYouHire: '90 Days',
          enterprise: 'Unlimited / Compliance Archive',
          highlightEnterprise: true
        },
        {
          capability: 'Response Time & SLA',
          starter: 'Standard',
          payAsYouHire: 'Priority Execution',
          enterprise: 'Sub-500ms / 99.98% SLA',
          highlightEnterprise: true
        }
      ]
    }
  ];

  readonly faqs: FaqItem[] = [
    {
      id: 'pause-agents',
      question: 'Can I pause or fire an AI employee anytime?',
      answer: 'Yes. Every seat under Pay-as-you-Hire is billed month-to-month with zero lock-in. You can pause, swap, or terminate any agent directly from your Workforce Settings and charges stop immediately at the end of the current cycle.'
    },
    {
      id: 'data-privacy',
      question: 'Is my company data and knowledge vault private?',
      answer: 'Absolutely. Each workspace uses a tenant-isolated ChromaDB vector namespace encrypted at rest with AES-256. We operate under strict zero-retention agreements and never train foundation models on your proprietary files or deliverables.'
    },
    {
      id: 'coding-skills',
      question: 'Do I need coding skills to use Mowuzzuf.ai?',
      answer: 'Not at all. All agents operate through an intuitive 1-on-1 Studio interface, visual Knowledge Vault uploads, and 1-click Human-in-the-Loop approval gates. APIs and webhooks are optional for Enterprise engineering teams.'
    },
    {
      id: 'integrations',
      question: 'What integrations are supported?',
      answer: 'Out of the box, Mowuzzuf.ai supports native syncing with Notion, HubSpot, Google Drive, Gmail, and Linear, plus custom REST webhooks on the Enterprise Scale plan.'
    }
  ];

  setBillingCycle(cycle: 'monthly' | 'annual'): void {
    this.billingCycle.set(cycle);
  }

  toggleFaq(id: string): void {
    this.openFaqId.update(current => (current === id ? null : id));
  }
}
