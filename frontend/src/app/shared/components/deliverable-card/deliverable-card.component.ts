import { Component, Input, Output, EventEmitter, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { NotificationService } from '../../../core/services/notification.service';
import { Deliverable, DeliverableStatus, DeliverableType } from '../../../models';

const DELIVERABLE_TYPE_CLASSES: Record<DeliverableType, string> = {
  sales_playbook: 'bg-blue-50 text-blue-700 border border-blue-200',
  financial_model: 'bg-amber-50 text-amber-700 border border-amber-200',
  marketing_plan: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
  social_posts: 'bg-pink-50 text-pink-700 border border-pink-200',
  competitor_research: 'bg-purple-50 text-purple-700 border border-purple-200',
  pitch_deck: 'bg-indigo-50 text-indigo-700 border border-indigo-200',
  document: 'bg-slate-100 text-slate-700 border border-slate-200'
};

const DELIVERABLE_STATUS_CLASSES: Record<DeliverableStatus, string> = {
  approved: 'bg-emerald-50 text-emerald-700 border border-emerald-200',
  draft: 'bg-slate-100 text-slate-700 border border-slate-200',
  needs_work: 'bg-amber-50 text-amber-700 border border-amber-200',
  synced_to_integration: 'bg-blue-50 text-blue-700 border border-blue-200'
};

const DELIVERABLE_DOT_CLASSES: Record<DeliverableStatus, string> = {
  approved: 'bg-emerald-500',
  draft: 'bg-slate-400',
  needs_work: 'bg-amber-500',
  synced_to_integration: 'bg-blue-500'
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
