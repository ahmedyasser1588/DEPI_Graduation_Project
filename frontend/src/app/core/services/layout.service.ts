import { Injectable, signal } from '@angular/core';

@Injectable({
  providedIn: 'root'
})
export class LayoutService {
  readonly isUserSidebarCollapsed = signal(false);
  readonly isAdminSidebarCollapsed = signal(false);

  toggleUserSidebar(): void {
    this.isUserSidebarCollapsed.update(v => !v);
  }

  toggleAdminSidebar(): void {
    this.isAdminSidebarCollapsed.update(v => !v);
  }
}
