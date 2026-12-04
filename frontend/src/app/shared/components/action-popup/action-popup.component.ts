import { CommonModule } from '@angular/common';
import { Component, inject } from '@angular/core';
import { ActionPopupStatus, NotificationService } from '../../../core/services/notification.service';

@Component({
  selector: 'app-action-popup',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './action-popup.component.html',
  styleUrl: './action-popup.component.css'
})
export class ActionPopupComponent {
  readonly notificationService = inject(NotificationService);
  readonly popup = this.notificationService.activePopup;

  dismiss(): void {
    this.notificationService.dismiss();
  }

  getIconBgClass(status: ActionPopupStatus): string {
    switch (status) {
      case 'success':
        return 'bg-emerald-50 border-emerald-200 text-emerald-600';
      case 'error':
        return 'bg-rose-50 border-rose-200 text-rose-600';
      case 'warning':
        return 'bg-amber-50 border-amber-200 text-amber-600';
      default:
        return 'bg-indigo-50 border-indigo-200 text-[#4F46E5]';
    }
  }

  getBadgeClass(status: ActionPopupStatus): string {
    switch (status) {
      case 'success':
        return 'bg-emerald-50 border-emerald-200 text-emerald-700';
      case 'error':
        return 'bg-rose-50 border-rose-200 text-rose-700';
      case 'warning':
        return 'bg-amber-50 border-amber-200 text-amber-700';
      default:
        return 'bg-indigo-50 border-indigo-200 text-[#4F46E5]';
    }
  }

  getAccentBarClass(status: ActionPopupStatus): string {
    switch (status) {
      case 'success':
        return 'bg-emerald-500';
      case 'error':
        return 'bg-rose-500';
      case 'warning':
        return 'bg-amber-500';
      default:
        return 'bg-[#4F46E5]';
    }
  }

  getCardBorderClass(status: ActionPopupStatus): string {
    switch (status) {
      case 'success':
        return 'border-emerald-200/90';
      case 'error':
        return 'border-rose-200/90';
      case 'warning':
        return 'border-amber-200/90';
      default:
        return 'border-indigo-200/90';
    }
  }
}
