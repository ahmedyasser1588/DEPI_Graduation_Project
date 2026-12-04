import { Injectable, signal } from '@angular/core';

export type ActionPopupStatus = 'success' | 'error' | 'warning' | 'info';

export interface ActionPopup {
  id: string;
  status: ActionPopupStatus;
  badge: string;
  title: string;
  message: string;
  meta?: string;
  durationMs: number;
}

@Injectable({
  providedIn: 'root'
})
export class NotificationService {
  private readonly popupSignal = signal<ActionPopup | null>(null);
  private dismissTimer: ReturnType<typeof setTimeout> | null = null;

  readonly activePopup = this.popupSignal.asReadonly();

  showSuccess(title: string, message: string, meta?: string, durationMs = 4500): void {
    this.open({ status: 'success', badge: 'CONFIRMED', title, message, meta, durationMs });
  }

  showError(title: string, message: string, meta?: string, durationMs = 5500): void {
    this.open({ status: 'error', badge: 'ACTION FAILED', title, message, meta, durationMs });
  }

  showWarning(title: string, message: string, meta?: string, durationMs = 4800): void {
    this.open({ status: 'warning', badge: 'ATTENTION REQUIRED', title, message, meta, durationMs });
  }

  showInfo(title: string, message: string, meta?: string, durationMs = 4000): void {
    this.open({ status: 'info', badge: 'UPDATED', title, message, meta, durationMs });
  }

  dismiss(): void {
    if (this.dismissTimer) {
      clearTimeout(this.dismissTimer);
      this.dismissTimer = null;
    }
    this.popupSignal.set(null);
  }

  private open(config: Omit<ActionPopup, 'id'>): void {
    if (this.dismissTimer) {
      clearTimeout(this.dismissTimer);
      this.dismissTimer = null;
    }

    const id = `pop_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    this.popupSignal.set({ ...config, id });

    if (config.durationMs > 0) {
      this.dismissTimer = setTimeout(() => {
        if (this.popupSignal()?.id === id) {
          this.popupSignal.set(null);
        }
      }, config.durationMs);
    }
  }
}
