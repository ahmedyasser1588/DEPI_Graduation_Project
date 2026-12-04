import 'zone.js';
import '@angular/compiler';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EnvironmentInjector, createEnvironmentInjector, runInInjectionContext } from '@angular/core';
import { HttpClient, HttpHandler, HttpRequest, HttpEvent } from '@angular/common/http';
import { Router, ActivatedRouteSnapshot, RouterStateSnapshot } from '@angular/router';
import { Observable, throwError } from 'rxjs';

import {
  AuthService,
  DEDICATED_ADMIN_EMAIL,
  DEDICATED_ADMIN_PASSWORD,
  getInitials
} from '../src/app/core/services/auth.service';
import { AdminService } from '../src/app/core/services/admin.service';
import { AgentService } from '../src/app/core/services/agent.service';
import { ChatService } from '../src/app/core/services/chat.service';
import { DeliverableService } from '../src/app/core/services/deliverable.service';
import { BillingService } from '../src/app/core/services/billing.service';
import { NotificationService } from '../src/app/core/services/notification.service';
import { adminGuard } from '../src/app/core/guards/admin.guard';
import { userGuard } from '../src/app/core/guards/user.guard';
import { authGuard } from '../src/app/core/guards/auth.guard';

class OfflineHttpHandler extends HttpHandler {
  override handle(_req: HttpRequest<unknown>): Observable<HttpEvent<unknown>> {
    return throwError(() => ({ status: 0, message: 'Offline test environment' }));
  }
}

class MockRouter {
  navigations: Array<{ commands: unknown[]; extras?: unknown }> = [];
  navigate(commands: unknown[], extras?: unknown): Promise<boolean> {
    this.navigations.push({ commands, extras });
    return Promise.resolve(true);
  }
}

function setupContainer() {
  const mockRouter = new MockRouter();
  const injector = createEnvironmentInjector(
    [
      { provide: HttpHandler, useClass: OfflineHttpHandler },
      {
        provide: HttpClient,
        useFactory: (handler: HttpHandler) => new HttpClient(handler),
        deps: [HttpHandler]
      },
      { provide: Router, useValue: mockRouter },
      { provide: AdminService, useFactory: () => new AdminService() },
      { provide: NotificationService, useFactory: () => new NotificationService() },
      {
        provide: AuthService,
        useFactory: (http: HttpClient) => new AuthService(http),
        deps: [HttpClient]
      },
      {
        provide: DeliverableService,
        useFactory: (http: HttpClient) => new DeliverableService(http),
        deps: [HttpClient]
      },
      {
        provide: AgentService,
        useFactory: (http: HttpClient) => new AgentService(http),
        deps: [HttpClient]
      },
      {
        provide: ChatService,
        useFactory: (http: HttpClient, deliv: DeliverableService) => new ChatService(http, deliv),
        deps: [HttpClient, DeliverableService]
      },
      {
        provide: BillingService,
        useFactory: (agents: AgentService) => new BillingService(agents),
        deps: [AgentService]
      }
    ],
    null as unknown as EnvironmentInjector
  );

  return {
    injector,
    mockRouter,
    auth: injector.get(AuthService),
    admin: injector.get(AdminService),
    agents: injector.get(AgentService),
    chat: injector.get(ChatService),
    billing: injector.get(BillingService),
    notifications: injector.get(NotificationService)
  };
}

const dummyRoute = {} as ActivatedRouteSnapshot;
const dummyState = (url: string) => ({ url }) as RouterStateSnapshot;

test('1. Dedicated Admin Credentials & Unregistered Sign-In Blocking', () => {
  const { auth, admin } = setupContainer();

  assert.equal(DEDICATED_ADMIN_EMAIL, 'admin');
  assert.equal(DEDICATED_ADMIN_PASSWORD, 'Admin@123');
  assert.equal(auth.isAuthenticated(), false);

  // Unregistered email must be rejected
  const failUnreg = auth.attemptOfflineLogin('stranger@fake.com', 'Pass123');
  assert.equal(failUnreg.ok, false);
  if (!failUnreg.ok) assert.equal(failUnreg.reason, 'NOT_REGISTERED');
  assert.equal(auth.isAuthenticated(), false);
  assert.equal(admin.blockedLoginCount(), 1);

  // Valid dedicated Admin login succeeds
  const adminOk = auth.attemptOfflineLogin('admin', 'Admin@123');
  assert.equal(adminOk.ok, true);
  assert.equal(auth.isAuthenticated(), true);
  assert.equal(auth.isAdmin(), true);
  assert.equal(auth.currentUser()?.email, 'admin');
});

test('2. Guards Strictly Separate User Dashboard & Admin Dashboard', () => {
  const { injector, mockRouter, auth, notifications } = setupContainer();

  // Guest blocked from authGuard, userGuard, adminGuard
  runInInjectionContext(injector, () => {
    assert.equal(authGuard(dummyRoute, dummyState('/employees')), false);
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), false);
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), false);
  });

  // Register a regular USER
  auth.setDevFallbackSession('layla@startup.io', 'Layla Ahmed', 'Layla@2025', 'REGISTER', 'TechLabs');
  assert.equal(auth.isAdmin(), false);
  assert.equal(auth.userInitials(), 'LA');
  assert.equal(getInitials('Layla Ahmed'), 'LA');

  // Regular USER allowed in User Dashboard, blocked from Admin Dashboard
  runInInjectionContext(injector, () => {
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), true);
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), false);
  });
  assert.equal(notifications.activePopup()?.status, 'error');

  // Admin login allowed in Admin Dashboard, redirected out of User Dashboard
  auth.logout();
  auth.attemptOfflineLogin('admin', 'Admin@123');
  mockRouter.navigations = [];

  runInInjectionContext(injector, () => {
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), true);
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), false);
  });
  assert.deepEqual(mockRouter.navigations[0].commands, ['/admin']);
});

test('3. Managed Users Registry, Suspension Enforcement & Password Update', () => {
  const { auth, admin } = setupContainer();

  // Starts with ONLY Root Admin (no fake dummy users)
  assert.equal(admin.managedUsers().length, 1);
  assert.equal(admin.managedUsers()[0].email, 'admin');

  // Registering Layla adds her automatically
  auth.setDevFallbackSession('layla@startup.io', 'Layla Ahmed', 'Layla@2025', 'REGISTER', 'TechLabs');
  assert.equal(admin.managedUsers().length, 2);

  // Wrong password rejected
  auth.logout();
  const wrongPwd = auth.attemptOfflineLogin('layla@startup.io', 'WrongPass');
  assert.equal(wrongPwd.ok, false);
  if (!wrongPwd.ok) assert.equal(wrongPwd.reason, 'INVALID_PASSWORD');

  // Admin suspends Layla -> sign-in is blocked even with right password
  const laylaRec = admin.managedUsers().find(u => u.email === 'layla@startup.io')!;
  admin.toggleUserStatus(laylaRec.id, 'admin');
  const suspendedTry = auth.attemptOfflineLogin('layla@startup.io', 'Layla@2025');
  assert.equal(suspendedTry.ok, false);
  if (!suspendedTry.ok) assert.equal(suspendedTry.reason, 'SUSPENDED');

  // Admin activates Layla -> sign-in works again
  admin.toggleUserStatus(laylaRec.id, 'admin');
  const restoredTry = auth.attemptOfflineLogin('layla@startup.io', 'Layla@2025');
  assert.equal(restoredTry.ok, true);

  // Root Admin account cannot be demoted to USER
  const rootAttempt = admin.toggleUserRole('usr_admin_root', 'admin');
  assert.equal(rootAttempt, null);
  assert.equal(admin.managedUsers().find(u => u.email === 'admin')?.role, 'ADMIN');

  // Admin password rotation in Admin Settings updates login credentials cleanly
  auth.logout();
  auth.attemptOfflineLogin('admin', 'Admin@123');
  const badChange = auth.updateAdminAccountCredentials({
    fullName: 'Root Ops',
    email: 'admin',
    currentPassword: 'Wrong',
    newPassword: 'NewAdmin@456'
  });
  assert.equal(badChange.ok, false);

  const okChange = auth.updateAdminAccountCredentials({
    fullName: 'Root Ops',
    email: 'admin',
    currentPassword: 'Admin@123',
    newPassword: 'NewAdmin@456'
  });
  assert.equal(okChange.ok, true);
  auth.logout();
  assert.equal(auth.attemptOfflineLogin('admin', 'NewAdmin@456').ok, true);
});

test('4. Non-Inflating Visitor Counter, 6 Agents Control, Per-Agent RAG & Real Usage Tracking', () => {
  const { auth, admin, agents, chat, billing } = setupContainer();

  // Visiting /marketplace twice and /admin routes must NOT inflate counts
  admin.trackPageVisit('/');
  admin.trackPageVisit('/marketplace');
  admin.trackPageVisit('/marketplace');
  admin.trackPageVisit('/');
  admin.trackPageVisit('/admin');
  admin.trackPageVisit('/admin/agents');

  assert.equal(admin.totalVisitors(), 1);
  assert.equal(admin.totalPageViews(), 2); // Only '/' and '/marketplace' once each
  assert.equal(admin.routeStats().some(r => r.route.startsWith('/admin')), false);

  // 6 Agents exist in catalog
  assert.equal(agents.catalog().length, 6);
  assert.equal(billing.calculatedBurn(), 0); // Only default Alex

  // Admin uploads RAG file for Karim only
  const mockFile = { name: 'Karim_Playbook.pdf', size: 14000, type: 'application/pdf' } as File;
  const ragEntry = admin.uploadRagFileForAgent('cat_karim_03', 'Karim', mockFile, 'admin');
  assert.equal(admin.getRagFilesForAgent('cat_karim_03').length, 1);
  assert.equal(admin.getRagFilesForAgent('cat_alex_01').length, 0);
  assert.equal(admin.totalRagFilesCount(), 1);

  // Admin removes RAG file
  admin.removeAgentRagFile(ragEntry.id, 'admin');
  assert.equal(admin.totalRagFilesCount(), 0);

  // Real user registers, hires Karim & sends a chat message -> real usage updates
  auth.setDevFallbackSession('founder@acme.io', 'Sara Ali', 'Pass@123', 'REGISTER', 'Acme');
  assert.equal(admin.totalVisitors(), 1); // Anonymous session upgraded cleanly to founder@acme.io!

  let hiredKarim: any;
  agents.hireAgent('ws_1', { catalog_id: 'cat_karim_03' }).subscribe(h => (hiredKarim = h));
  assert.equal(billing.calculatedBurn(), 5); // Alex ($0) + Karim ($5)

  chat.sendMessage('Draft enterprise sales email', hiredKarim).subscribe();

  const karimUsage = admin.getUsageForAgent('cat_karim_03');
  assert.deepEqual(karimUsage.usedByEmails, ['founder@acme.io']);
  assert.deepEqual(karimUsage.hiredByEmails, ['founder@acme.io']);
  assert.equal(karimUsage.totalInteractions, 2); // 1 HIRE + 1 CHAT
  assert.equal(admin.totalAgentUsersCount(), 1);
});

test('5. Global Action Popup Service States', () => {
  const { notifications } = setupContainer();

  assert.equal(notifications.activePopup(), null);
  notifications.showSuccess('Saved', 'Settings applied');
  assert.equal(notifications.activePopup()?.badge, 'CONFIRMED');
  assert.equal(notifications.activePopup()?.status, 'success');

  notifications.showError('Failed', 'Invalid credentials');
  assert.equal(notifications.activePopup()?.badge, 'ACTION FAILED');
  assert.equal(notifications.activePopup()?.status, 'error');

  notifications.dismiss();
  assert.equal(notifications.activePopup(), null);
});
