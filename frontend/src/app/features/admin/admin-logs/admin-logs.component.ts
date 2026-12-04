import { CommonModule } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService, AuthEventType } from '../../../core/services/admin.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { copyTextToClipboard } from '../../../shared/helper/helper';

type LogFilterTab = 'ALL' | 'SIGN_IN' | 'REGISTER' | 'BLOCKED' | 'SIGN_OUT';

@Component({
  selector: 'app-admin-logs',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './admin-logs.component.html',
  styleUrl: './admin-logs.component.css'
})
export class AdminLogsComponent {
  readonly adminService = inject(AdminService);
  private readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  searchQuery = signal('');
  activeTab = signal<LogFilterTab>('ALL');

  readonly totalVisitors = this.adminService.totalVisitors;
  readonly totalPageViews = this.adminService.totalPageViews;
  readonly sessionPageHits = this.adminService.sessionPageHits;
  readonly totalSignInsCount = this.adminService.totalSignInsCount;
  readonly totalRegistrationsCount = this.adminService.totalRegistrationsCount;
  readonly blockedLoginCount = this.adminService.blockedLoginCount;
  readonly routeStats = this.adminService.routeStats;
  readonly authLogs = this.adminService.authLogs;

  readonly filteredLogs = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const tab = this.activeTab();

    return this.authLogs().filter(log => {
      const tabMatch =
        tab === 'ALL' ||
        (tab === 'BLOCKED' && log.status === 'BLOCKED') ||
        (tab === 'SIGN_IN' && (log.eventType === 'SIGN_IN' || log.eventType === 'GOOGLE_AUTH')) ||
        (tab === 'REGISTER' && log.eventType === 'REGISTER') ||
        (tab === 'SIGN_OUT' && log.eventType === 'SIGN_OUT');

      if (!tabMatch) return false;
      if (!q) return true;
      return `${log.email} ${log.fullName} ${log.detail} ${log.ipAddress}`.toLowerCase().includes(q);
    });
  });

  readonly maxViews = computed(() => Math.max(...this.routeStats().map(r => r.views), 1));

  getBadgeClass(type: AuthEventType, status: 'SUCCESS' | 'BLOCKED'): string {
    if (status === 'BLOCKED') return 'bg-rose-50 text-rose-700 border-rose-200';
    switch (type) {
      case 'REGISTER':
        return 'bg-indigo-50 text-[#4F46E5] border-indigo-200';
      case 'GOOGLE_AUTH':
      case 'SIGN_IN':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      default:
        return 'bg-slate-100 text-slate-600 border-slate-200';
    }
  }

  getTrafficPct(views: number): number {
    return Math.max(6, Math.round((views / this.maxViews()) * 100));
  }

  async exportCsv(): Promise<void> {
    const header = 'Timestamp,Event,Status,Email,Name,IP,Device,Detail';
    const rows = this.filteredLogs().map(l =>
      `"${l.timestamp}","${l.eventType}","${l.status}","${l.email}","${l.fullName}","${l.ipAddress}","${l.device}","${l.detail.replace(/"/g, '""')}"`
    );
    await copyTextToClipboard([header, ...rows].join('\n'));
    this.notificationService.showSuccess(
      'Auth Logs Exported',
      `Copied ${this.filteredLogs().length} log entries in CSV format to clipboard.`
    );
  }

  clearHistory(): void {
    const actor = this.authService.currentUser()?.email || 'Admin';
    this.adminService.clearAuditLogs(actor);
    this.notificationService.showInfo('Auth Ledger Cleared', 'Cleared stored authentication events.');
  }

  formatTimestamp(iso: string): string {
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' }) + ' · ' +
      dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }
}
