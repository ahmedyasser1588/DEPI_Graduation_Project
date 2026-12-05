import { CommonModule } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { ApprovalService } from '../../core/services/approval.service';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { ApprovalResponse, ApprovalStatus } from '../../models';
import { AppDatePipe } from '../../shared/helper/date-utils';

type ApprovalFilter = 'all' | ApprovalStatus;

@Component({
  selector: 'app-approval-center',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, AppDatePipe],
  templateUrl: './approval-center.component.html',
  styleUrl: './approval-center.component.css'
})
export class ApprovalCenterComponent {
  private readonly approvalService = inject(ApprovalService);
  private readonly workspaceService = inject(WorkspaceService);
  private readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  readonly approvals = this.approvalService.approvals;
  readonly pendingCount = this.approvalService.pendingCount;
  readonly activeFilter = signal<ApprovalFilter>('all');
  readonly isLoading = signal<boolean>(false);
  readonly processingId = signal<string | null>(null);
  readonly editingItem = signal<ApprovalResponse | null>(null);

  editedPayloadJson = '';
  reviewFeedback = '';

  readonly filterTabs: { id: ApprovalFilter; label: string }[] = [
    { id: 'all', label: 'All Actions' },
    { id: 'pending', label: 'Pending Review' },
    { id: 'executed', label: 'Executed' },
    { id: 'approved', label: 'Approved' },
    { id: 'edited_and_approved', label: 'Edited & Approved' },
    { id: 'rejected', label: 'Rejected' },
    { id: 'failed', label: 'Failed' }
  ];

  readonly filteredApprovals = computed(() => {
    const f = this.activeFilter();
    const list = this.approvals();
    if (f === 'all') return list;
    return list.filter(a => a.status === f);
  });

  constructor() {
    effect(
      () => {
        const wsId = this.wsId;
        if (wsId && this.authService.isAuthenticated()) {
          this.refreshApprovals(wsId);
        }
      },
      { allowSignalWrites: true }
    );
  }

  private get wsId(): string {
    return (
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id ||
      ''
    );
  }

  refreshApprovals(wsId: string = this.wsId): void {
    if (!wsId) return;
    this.isLoading.set(true);
    this.approvalService.getApprovals(wsId).subscribe({
      next: () => this.isLoading.set(false),
      error: () => this.isLoading.set(false)
    });
  }

  approveItem(item: ApprovalResponse): void {
    const wsId = this.wsId;
    if (!wsId) return;
    this.processingId.set(item.id);
    this.approvalService
      .reviewApproval(wsId, item.id, { decision: 'approve' })
      .subscribe({
        next: (updated) => {
          this.processingId.set(null);
          this.notificationService.showSuccess(
            'Action Approved',
            `${item.action_type.replaceAll('_', ' ')} for ${item.destination_platform} is ${updated.status}.`
          );
        },
        error: (err) => {
          this.processingId.set(null);
          this.notificationService.showError(
            'Approval Failed',
            err?.error?.detail || 'Could not approve external action.'
          );
        }
      });
  }

  openEditModal(item: ApprovalResponse): void {
    this.editingItem.set(item);
    this.editedPayloadJson = JSON.stringify(item.proposed_payload || {}, null, 2);
    this.reviewFeedback = '';
  }

  closeEditModal(): void {
    this.editingItem.set(null);
  }

  submitEditAndApprove(): void {
    const item = this.editingItem();
    const wsId = this.wsId;
    if (!item || !wsId) return;

    let parsedPayload: Record<string, any>;
    try {
      parsedPayload = JSON.parse(this.editedPayloadJson);
    } catch {
      this.notificationService.showError('Invalid JSON Payload', 'Please fix JSON syntax before approving.');
      return;
    }

    this.processingId.set(item.id);
    this.approvalService
      .reviewApproval(wsId, item.id, {
        decision: 'edit_and_approve',
        modified_payload: parsedPayload,
        feedback: this.reviewFeedback.trim() || undefined
      })
      .subscribe({
        next: (updated) => {
          this.processingId.set(null);
          this.editingItem.set(null);
          this.notificationService.showSuccess(
            'Edited & Approved',
            `Modified payload submitted (${updated.status}).`
          );
        },
        error: (err) => {
          this.processingId.set(null);
          this.notificationService.showError('Submit Failed', err?.error?.detail || 'Could not update approval.');
        }
      });
  }

  rejectItem(item: ApprovalResponse, feedback?: string): void {
    const wsId = this.wsId;
    if (!wsId) return;
    this.processingId.set(item.id);
    this.approvalService
      .reviewApproval(wsId, item.id, {
        decision: 'reject',
        feedback: feedback || 'Rejected by founder'
      })
      .subscribe({
        next: () => {
          this.processingId.set(null);
          this.notificationService.showInfo(
            'Action Rejected',
            `${item.action_type.replaceAll('_', ' ')} cancelled safely.`
          );
        },
        error: (err) => {
          this.processingId.set(null);
          this.notificationService.showError('Reject Failed', err?.error?.detail || 'Could not reject action.');
        }
      });
  }

  getStatusBadgeClass(status: ApprovalStatus): string {
    switch (status) {
      case 'pending':
        return 'bg-amber-50 border-amber-200 text-amber-800';
      case 'executed':
      case 'approved':
      case 'edited_and_approved':
        return 'bg-emerald-50 border-emerald-200 text-emerald-700';
      case 'rejected':
      case 'failed':
        return 'bg-rose-50 border-rose-200 text-rose-700';
      default:
        return 'bg-slate-100 border-slate-200 text-slate-700';
    }
  }
}
