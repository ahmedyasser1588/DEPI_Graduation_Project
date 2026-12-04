import { Component, Input, Output, EventEmitter, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { NotificationService } from '../../../core/services/notification.service';
import { Deliverable, DeliverableStatus, DeliverableType } from '../../../models';

const DELIVERABLE_TYPE_CLASSES: Record<DeliverableType, string> = {
  SALES_SCRIPT: 'bg-blue-50 text-blue-700 border border-blue-200',
  FINANCIAL_MODEL: 'bg-amber-50 text-amber-700 border border-amber-200',
  MARKETING_PLAN: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
  MARKET_RESEARCH: 'bg-purple-50 text-purple-700 border border-purple-200',
  PITCH_DECK: 'bg-indigo-50 text-indigo-700 border border-indigo-200',
  GENERAL_DOCUMENT: 'bg-slate-100 text-slate-700 border border-slate-200'
};

const DELIVERABLE_STATUS_CLASSES: Record<DeliverableStatus, string> = {
  APPROVED: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
  DRAFT: 'bg-slate-100 text-slate-700 border border-slate-200',
  NEEDS_WORK: 'bg-amber-50 text-amber-700 border border-amber-200',
  SYNCED_TO_INTEGRATION: 'bg-blue-50 text-blue-700 border border-blue-200'
};

const DELIVERABLE_DOT_CLASSES: Record<DeliverableStatus, string> = {
  APPROVED: 'bg-emerald-500',
  DRAFT: 'bg-slate-400',
  NEEDS_WORK: 'bg-amber-500',
  SYNCED_TO_INTEGRATION: 'bg-blue-500'
};

const DEFAULT_BADGE_CLASS = 'bg-slate-100 text-slate-700 border border-slate-200';

@Component({
  selector: 'app-deliverable-card',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './deliverable-card.component.html',
  styleUrl: './deliverable-card.component.css'
})
export class DeliverableCardComponent {
  private notificationService = inject(NotificationService);

  @Input({ required: true }) deliverable!: Deliverable;
  @Output() approve = new EventEmitter<string>();
  @Output() requestRevision = new EventEmitter<{ id: string; notes: string }>();

  showFullContent = signal<boolean>(false);
  isRequestingRevision = signal<boolean>(false);
  revisionNotes = '';

  toggleFullContent(): void {
    this.showFullContent.update(v => !v);
  }

  openRevisionForm(): void {
    this.isRequestingRevision.set(true);
  }

  cancelRevision(): void {
    this.isRequestingRevision.set(false);
    this.revisionNotes = '';
  }

  submitRevision(): void {
    if (this.revisionNotes.trim()) {
      this.requestRevision.emit({
        id: this.deliverable.id,
        notes: this.revisionNotes.trim()
      });
      this.cancelRevision();
    } else {
      this.notificationService.showError('Revision Notes Missing', 'Please describe the requested changes before sending.');
    }
  }

  onApprove(): void {
    this.approve.emit(this.deliverable.id);
  }

  getTypeClass(type: DeliverableType | string): string {
    return DELIVERABLE_TYPE_CLASSES[type as DeliverableType] ?? DEFAULT_BADGE_CLASS;
  }

  getStatusClass(status: DeliverableStatus): string {
    return DELIVERABLE_STATUS_CLASSES[status] ?? DEFAULT_BADGE_CLASS;
  }

  getStatusDotClass(status: DeliverableStatus): string {
    return DELIVERABLE_DOT_CLASSES[status] ?? 'bg-slate-400';
  }
}
