import { CommonModule } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { NavigationEnd, Router, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { AdminService } from './core/services/admin.service';
import { ActionPopupComponent } from './shared/components/action-popup/action-popup.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, RouterOutlet, ActionPopupComponent],
  template: `
    <div *ngIf="siteConfig().maintenanceMode" class="bg-amber-500 text-slate-950 px-4 py-1.5 text-center text-xs font-mono font-semibold flex items-center justify-center gap-2 z-[90] relative">
      <span>MAINTENANCE MODE ACTIVE</span>
      <span class="hidden sm:inline">&bull; Managed by Site Administrator</span>
    </div>
    <div *ngIf="siteConfig().announcementEnabled && siteConfig().announcementMessage" class="bg-[#4F46E5] text-white px-4 py-1.5 text-center text-xs font-medium z-[85] relative">
      {{ siteConfig().announcementMessage }}
    </div>
    <app-action-popup></app-action-popup>
    <router-outlet></router-outlet>
  `
})
export class AppComponent implements OnInit {
  private readonly router = inject(Router);
  private readonly adminService = inject(AdminService);
  readonly siteConfig = this.adminService.siteConfig;

  ngOnInit(): void {
    this.adminService.trackPageVisit(this.router.url);
    this.router.events
      .pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd))
      .subscribe(event => {
        this.adminService.trackPageVisit(event.urlAfterRedirects);
      });
  }
}
