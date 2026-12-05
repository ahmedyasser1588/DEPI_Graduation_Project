import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { NotificationService } from '../../../core/services/notification.service';
import { AuthLogEventType } from '../../../models';
import { copyTextToClipboard } from '../../../shared/helper/helper';

type LogFilterTab = 'ALL' | 'SIGN_IN' | 'REGISTER' | 'BLOCKED' | 'SIGN_OUT';

@Component({
  selector: 'app-admin-logs',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './admin-logs.component.html',
  styleUrl: './admin-logs.component.css'
})
export class AdminLogsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  private readonly notificationService = inject(NotificationService);

  searchQuery = signal('');
  activeTab = signal<LogFilterTab>('ALL');

  readonly overview = this.adminService.overview;
  readonly pageTraffic = this.adminService.pageTraffic;
  readonly authLogs = this.adminService.authLogs;

  readonly totalSignInsCount = computed(() =>
    this.authLogs().filter(l => (l.event_type === 'SIGN_IN' || l.event_type === 'GOOGLE_AUTH') && l.status === 'SUCCESS').length
  );
  readonly totalRegistrationsCount = computed(() =>
    this.authLogs().filter(l => l.event_type === 'REGISTER' && l.status === 'SUCCESS').length
  );
  readonly blockedLoginCount = computed(() =>
    this.authLogs().filter(l => l.status === 'BLOCKED' || l.event_type === 'BLOCKED_LOGIN').length
  );

  readonly filteredLogs = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const tab = this.activeTab();

    return this.authLogs().filter(log => {
      const tabMatch =
        tab === 'ALL' ||
        (tab === 'BLOCKED' && log.status === 'BLOCKED') ||
        (tab === 'SIGN_IN' && (log.event_type === 'SIGN_IN' || log.event_type === 'GOOGLE_AUTH')) ||
        (tab === 'REGISTER' && log.event_type === 'REGISTER') ||
        (tab === 'SIGN_OUT' && log.event_type === 'SIGN_OUT');

      if (!tabMatch) return false;
      if (!q) return true;
      return `${log.email} ${log.detail || ''} ${log.ip_address || ''}`.toLowerCase().includes(q);
    });
  });

  readonly maxViews = computed(() =>
    Math.max(...this.pageTraffic().map(r => r.visits_count || 0), 1)
  );

  ngOnInit(): void {
    this.adminService.loadLogs().subscribe({ error: () => {} });
    this.adminService.loadOverview().subscribe({ error: () => {} });
  }

  getBadgeClass(type: AuthLogEventType, status: 'SUCCESS' | 'BLOCKED'): string {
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
    const header = 'Timestamp,Event,Status,Email,IP,Detail';
    const rows = this.filteredLogs().map(l =>
      `"${l.created_at}","${l.event_type}","${l.status}","${l.email}","${l.ip_address || ''}","${(l.detail || '').replace(/"/g, '""')}"`
    );
    await copyTextToClipboard([header, ...rows].join('\n'));
    this.notificationService.showSuccess(
      'Auth Logs Exported',
      `Copied ${this.filteredLogs().length} log entries in CSV format to clipboard.`
    );
  }

  clearHistory(): void {
    this.adminService.clearAuthLogs().subscribe({
      next: () => {
        this.notificationService.showInfo('Auth Ledger Cleared', 'Cleared authentication logs on server.');
      },
      error: (err) => {
        this.notificationService.showError('Clear Failed', err?.error?.detail || 'Could not clear auth logs.');
      }
    });
  }

  formatTimestamp(iso?: string): string {
    if (!iso) return 'Recent';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' }) + ' · ' +
      dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }
}
