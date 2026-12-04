import { CommonModule } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { AgentService } from '../../core/services/agent.service';
import { DeliverableService } from '../../core/services/deliverable.service';
import { NotificationService } from '../../core/services/notification.service';
import { Deliverable, DeliverableStatus } from '../../models/deliverable.model';
import { DeliverableCardComponent } from '../../shared/components/deliverable-card/deliverable-card.component';
import { copyTextToClipboard } from '../../shared/helper/helper';

type CategoryTab = 'ALL' | 'SALES' | 'MARKETING' | 'FINANCIAL' | 'RESEARCH';

@Component({
  selector: 'app-deliverables-hub',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, DeliverableCardComponent],
  templateUrl: './deliverables-hub.component.html',
  styleUrl: './deliverables-hub.component.css'
})
export class DeliverablesHubComponent {
  readonly deliverableService = inject(DeliverableService);
  readonly agentService = inject(AgentService);
  private readonly notificationService = inject(NotificationService);
  private readonly router = inject(Router);

  searchQuery = signal('');
  activeCategory = signal<CategoryTab>('ALL');
  statusFilter = signal<'ALL' | DeliverableStatus>('ALL');
  selectedDeliverable = signal<Deliverable | null>(null);
  isBulkSyncing = signal(false);
  toastMessage = signal('');

  readonly deliverables = this.deliverableService.deliverables;
  readonly workforce = this.agentService.myWorkforce;

  readonly syncedCount = computed(
    () => this.deliverables().filter((d) => d.status === 'SYNCED_TO_INTEGRATION').length
  );

  readonly reviewPendingCount = computed(
    () => this.deliverables().filter((d) => d.status === 'DRAFT' || d.status === 'NEEDS_WORK').length
  );

  readonly categoryCounts = computed(() => {
    const list = this.deliverables();
    return {
      ALL: list.length,
      SALES: list.filter((d) => this.resolveCategory(d) === 'SALES').length,
      MARKETING: list.filter((d) => this.resolveCategory(d) === 'MARKETING').length,
      FINANCIAL: list.filter((d) => this.resolveCategory(d) === 'FINANCIAL').length,
      RESEARCH: list.filter((d) => this.resolveCategory(d) === 'RESEARCH').length
    };
  });

  readonly filteredDeliverables = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const cat = this.activeCategory();
    const status = this.statusFilter();

    return this.deliverables().filter((deliv) => {
      const matchesCat = cat === 'ALL' || this.resolveCategory(deliv) === cat;
      const matchesStatus = status === 'ALL' || deliv.status === status;
      const author = this.getAuthorInfo(deliv.hired_agent_id).name.toLowerCase();
      const matchesQuery =
        !q ||
        deliv.title.toLowerCase().includes(q) ||
        deliv.tracking_code.toLowerCase().includes(q) ||
        deliv.id.toLowerCase().includes(q) ||
        author.includes(q);
      return matchesCat && matchesStatus && matchesQuery;
    });
  });

  readonly categoryTabs: { id: CategoryTab; label: string }[] = [
    { id: 'ALL', label: 'All Deliverables' },
    { id: 'SALES', label: 'Sales Playbooks' },
    { id: 'MARKETING', label: 'Marketing & Growth Plans' },
    { id: 'FINANCIAL', label: 'Financial Models' },
    { id: 'RESEARCH', label: 'Market Research' }
  ];

  resolveCategory(deliv: Deliverable): Exclude<CategoryTab, 'ALL'> {
    const raw = `${deliv.deliverable_type || ''} ${deliv.title || ''}`.toUpperCase();
    if (raw.includes('FIN') || raw.includes('RUNWAY') || raw.includes('CAP') || raw.includes('BURN')) {
      return 'FINANCIAL';
    }
    if (raw.includes('MKT') || raw.includes('GROWTH') || raw.includes('FUNNEL') || raw.includes('CAMPAIGN')) {
      return 'MARKETING';
    }
    if (raw.includes('RESEARCH') || raw.includes('COMPETIT') || raw.includes('MARKET')) {
      return 'RESEARCH';
    }
    return 'SALES';
  }

  getCategoryLabel(deliv: Deliverable): string {
    const cat = this.resolveCategory(deliv);
    switch (cat) {
      case 'FINANCIAL':
        return 'Financial Model';
      case 'MARKETING':
        return 'Growth Plan';
      case 'RESEARCH':
        return 'Market Research';
      default:
        return 'Sales Playbook';
    }
  }

  getAuthorInfo(agentId: string): { name: string; role: string; avatar: string } {
    const match = this.workforce().find((a) => a.id === agentId);
    if (match) {
      return { name: match.name, role: match.title, avatar: match.avatar_url };
    }
    return {
      name: 'Alex',
      role: 'Strategic Supervisor',
      avatar: this.workforce()[0]?.avatar_url || 'assets/agents/alex.jpg'
    };
  }

  getStatusBadgeClass(status: DeliverableStatus): string {
    switch (status) {
      case 'APPROVED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'SYNCED_TO_INTEGRATION':
        return 'bg-indigo-50 text-indigo-700 border-indigo-200';
      case 'NEEDS_WORK':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-amber-50 text-amber-700 border-amber-200';
    }
  }

  getStatusLabel(status: DeliverableStatus): string {
    switch (status) {
      case 'APPROVED':
        return 'Approved';
      case 'SYNCED_TO_INTEGRATION':
        return 'Synced to Notion';
      case 'NEEDS_WORK':
        return 'Needs Revision';
      default:
        return 'Needs Review';
    }
  }

  openInspector(deliv: Deliverable): void {
    this.selectedDeliverable.set(deliv);
  }

  closeInspector(): void {
    this.selectedDeliverable.set(null);
  }

  approveDeliverable(id: string): void {
    this.deliverableService.updateDeliverableStatus(id, 'APPROVED').subscribe((updated) => {
      if (this.selectedDeliverable()?.id === id) {
        this.selectedDeliverable.set(updated);
      }
      this.notify(`Deliverable ${id} approved and ready for external sync.`);
    });
  }

  reviseDeliverable(event: { id: string; notes: string }): void {
    this.deliverableService
      .updateDeliverableStatus(event.id, 'NEEDS_WORK', event.notes)
      .subscribe((updated) => {
        if (this.selectedDeliverable()?.id === event.id) {
          this.selectedDeliverable.set(updated);
        }
        this.notify(`Revision request logged for ${event.id}.`);
      });
  }

  syncToNotion(deliv: Deliverable): void {
    this.deliverableService.syncToNotion(deliv.id).subscribe(() => {
      const refreshed = this.deliverables().find((d) => d.id === deliv.id) || null;
      if (this.selectedDeliverable()?.id === deliv.id) {
        this.selectedDeliverable.set(refreshed);
      }
      this.notify(`Synchronized "${deliv.title}" to Notion workspace.`);
    });
  }

  bulkSyncApproved(): void {
    const targets = this.deliverables().filter((d) => d.status === 'APPROVED');
    if (targets.length === 0) {
      const ledger = this.deliverables()
        .map((d) => `[${d.id}] ${d.title} (${d.status})`)
        .join('\n');
      copyTextToClipboard(ledger);
      this.notify('Copied deliverables ledger manifest to clipboard.');
      return;
    }

    this.isBulkSyncing.set(true);
    targets.forEach((item) => this.deliverableService.syncToNotion(item.id).subscribe());
    setTimeout(() => {
      this.isBulkSyncing.set(false);
      this.notify(`Bulk-synced ${targets.length} approved deliverables to external connectors.`);
    }, 500);
  }

  openInChatStudio(deliv: Deliverable): void {
    this.router.navigate(['/chat'], {
      queryParams: { agentId: deliv.hired_agent_id, deliverableId: deliv.id }
    });
  }

  copyDeliverable(deliv: Deliverable): void {
    copyTextToClipboard(`${deliv.title}\n\n${deliv.content_markdown}`);
    this.notify(`Copied ${deliv.tracking_code} content to clipboard.`);
  }

  formatDate(iso?: string): string {
    if (!iso) return 'Just now';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' }) + ' · ' +
      dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  private notify(msg: string): void {
    this.toastMessage.set(msg);
    this.notificationService.showSuccess('Deliverable Action Completed', msg);
    setTimeout(() => {
      if (this.toastMessage() === msg) {
        this.toastMessage.set('');
      }
    }, 3200);
  }
}
