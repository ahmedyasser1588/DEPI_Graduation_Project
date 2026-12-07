import 'zone.js';
import '@angular/compiler';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EnvironmentInjector, createEnvironmentInjector, runInInjectionContext } from '@angular/core';
import { HttpClient, HttpHandler, HttpRequest, HttpEvent, HttpResponse } from '@angular/common/http';
import { Router, ActivatedRouteSnapshot, RouterStateSnapshot } from '@angular/router';
import { Observable, of } from 'rxjs';

import { AuthService, getInitials } from '../src/app/core/services/auth.service';
import type { HiredAgent } from '../src/app/models/agent.model';
import { AdminService } from '../src/app/core/services/admin.service';
import { AgentService } from '../src/app/core/services/agent.service';
import { ApprovalService } from '../src/app/core/services/approval.service';
import { ChatService } from '../src/app/core/services/chat.service';
import { DeliverableService } from '../src/app/core/services/deliverable.service';
import { BillingService } from '../src/app/core/services/billing.service';
import { WorkspaceService } from '../src/app/core/services/workspace.service';
import { KnowledgeService } from '../src/app/core/services/knowledge.service';
import { IntegrationService } from '../src/app/core/services/integration.service';
import { NotificationService } from '../src/app/core/services/notification.service';
import { LayoutService } from '../src/app/core/services/layout.service';
import { adminGuard } from '../src/app/core/guards/admin.guard';
import { userGuard } from '../src/app/core/guards/user.guard';
import { authGuard } from '../src/app/core/guards/auth.guard';
import {
  AppDatePipe,
  formatLocalDate,
  formatLocalDateTime,
  formatLocalTime,
  parseUtcDate
} from '../src/app/shared/helper/date-utils';
import { renderMarkdownToHtml } from '../src/app/shared/helper/markdown-parser';

type RecordedCall = { method: string; url: string; body: unknown };

class MockHttpHandler extends HttpHandler {
  calls: RecordedCall[] = [];
  responder: (req: HttpRequest<unknown>) => unknown = () => ({});

  override handle(req: HttpRequest<unknown>): Observable<HttpEvent<unknown>> {
    this.calls.push({ method: req.method, url: req.urlWithParams, body: req.body });
    const body = this.responder(req);
    return of(new HttpResponse({ status: 200, body }));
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
  const handler = new MockHttpHandler();
  const mockRouter = new MockRouter();

  const injector = createEnvironmentInjector(
    [
      { provide: HttpHandler, useValue: handler },
      {
        provide: HttpClient,
        useFactory: (h: HttpHandler) => new HttpClient(h),
        deps: [HttpHandler]
      },
      { provide: Router, useValue: mockRouter },
      { provide: NotificationService, useFactory: () => new NotificationService() },
      {
        provide: AdminService,
        useFactory: (http: HttpClient) => new AdminService(http),
        deps: [HttpClient]
      },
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
        provide: WorkspaceService,
        useFactory: (http: HttpClient, auth: AuthService) => new WorkspaceService(http, auth),
        deps: [HttpClient, AuthService]
      },
      {
        provide: AgentService,
        useFactory: (http: HttpClient) => new AgentService(http),
        deps: [HttpClient]
      },
      {
        provide: ApprovalService,
        useFactory: (http: HttpClient) => new ApprovalService(http),
        deps: [HttpClient]
      },
      {
        provide: ChatService,
        useFactory: (http: HttpClient, deliv: DeliverableService) => new ChatService(http, deliv),
        deps: [HttpClient, DeliverableService]
      },
      {
        provide: KnowledgeService,
        useFactory: (http: HttpClient) => new KnowledgeService(http),
        deps: [HttpClient]
      },
      {
        provide: IntegrationService,
        useFactory: (http: HttpClient) => new IntegrationService(http),
        deps: [HttpClient]
      },
      {
        provide: BillingService,
        useFactory: (http: HttpClient, agents: AgentService) => new BillingService(http, agents),
        deps: [HttpClient, AgentService]
      },
      { provide: LayoutService, useFactory: () => new LayoutService() }
    ],
    null as unknown as EnvironmentInjector
  );

  return {
    injector,
    handler,
    mockRouter,
    auth: injector.get(AuthService),
    admin: injector.get(AdminService),
    agents: injector.get(AgentService),
    approvals: injector.get(ApprovalService),
    chat: injector.get(ChatService),
    deliverables: injector.get(DeliverableService),
    workspaces: injector.get(WorkspaceService),
    knowledge: injector.get(KnowledgeService),
    integrations: injector.get(IntegrationService),
    billing: injector.get(BillingService),
    layout: injector.get(LayoutService),
    notifications: injector.get(NotificationService)
  };
}

const dummyRoute = {} as ActivatedRouteSnapshot;
const dummyState = (url: string) => ({ url }) as RouterStateSnapshot;

test('1. AuthService API Contracts (Register, Login, Switch Workspace, Logout)', () => {
  const { handler, auth } = setupContainer();

  assert.equal(auth.isAuthenticated(), false);

  handler.responder = (req) => {
    if (req.url.endsWith('/auth/register')) {
      return {
        access_token: 'jwt_real_reg',
        token_type: 'bearer',
        user: {
          id: 'u_1',
          email: 'layla@startup.io',
          full_name: 'Layla Ahmed',
          role: 'USER',
          is_active: true,
          current_active_workspace_id: 'ws_100'
        }
      };
    }
    if (req.url.endsWith('/auth/login')) {
      return {
        access_token: 'jwt_real_admin',
        token_type: 'bearer',
        user: {
          id: 'u_admin',
          email: 'admin@mowuzzuf.ai',
          full_name: 'Root Admin',
          role: 'ADMIN',
          is_active: true,
          current_active_workspace_id: 'ws_admin'
        }
      };
    }
    return {};
  };

  auth
    .register({
      email: 'layla@startup.io',
      password: 'Password123!',
      full_name: 'Layla Ahmed',
      workspace_name: 'TechLabs'
    })
    .subscribe();

  assert.equal(auth.isAuthenticated(), true);
  assert.equal(auth.token(), 'jwt_real_reg');
  assert.equal(auth.isAdmin(), false);
  assert.equal(auth.userInitials(), 'LA');
  assert.equal(getInitials('Layla Ahmed'), 'LA');
  assert.equal(auth.currentUser()?.current_active_workspace_id, 'ws_100');
  assert.ok(handler.calls.some(c => c.method === 'POST' && c.url.endsWith('/api/v1/auth/register')));

  auth.logout();
  assert.equal(auth.isAuthenticated(), false);
  assert.ok(handler.calls.some(c => c.method === 'POST' && c.url.endsWith('/api/v1/auth/logout')));

  auth.login({ email: 'admin@mowuzzuf.ai', password: 'AdminPassword' }).subscribe();
  assert.equal(auth.isAuthenticated(), true);
  assert.equal(auth.isAdmin(), true);
  assert.ok(handler.calls.some(c => c.method === 'POST' && c.url.endsWith('/api/v1/auth/login')));
});

test('2. Guards Enforce USER vs ADMIN Route Isolation', () => {
  const { injector, handler, mockRouter, auth, notifications } = setupContainer();

  runInInjectionContext(injector, () => {
    assert.equal(authGuard(dummyRoute, dummyState('/employees')), false);
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), false);
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), false);
  });

  handler.responder = () => ({
    access_token: 'jwt_user',
    token_type: 'bearer',
    user: { id: 'u1', email: 'u@x.io', full_name: 'User X', role: 'USER', is_active: true }
  });
  auth.login({ email: 'u@x.io', password: 'pw' }).subscribe();

  runInInjectionContext(injector, () => {
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), true);
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), false);
  });
  assert.equal(notifications.activePopup()?.status, 'error');

  handler.responder = () => ({
    access_token: 'jwt_admin',
    token_type: 'bearer',
    user: { id: 'a1', email: 'admin@x.io', full_name: 'Admin X', role: 'ADMIN', is_active: true }
  });
  auth.login({ email: 'admin@x.io', password: 'pw' }).subscribe();
  mockRouter.navigations = [];

  runInInjectionContext(injector, () => {
    assert.equal(adminGuard(dummyRoute, dummyState('/admin')), true);
    assert.equal(userGuard(dummyRoute, dummyState('/employees')), false);
  });
  assert.deepEqual(mockRouter.navigations[0].commands, ['/admin']);
});

test('3. Core Workspace, Agent, Chat, Approvals, Deliverables, Billing APIs Use Guide Endpoints', () => {
  const {
    injector,
    handler,
    agents,
    approvals,
    chat,
    deliverables,
    workspaces,
    integrations,
    billing
  } = setupContainer();

  handler.responder = (req) => {
    if (req.url.includes('/agents/hire')) {
      return {
        id: 'h_karim',
        workspace_id: 'ws_1',
        catalog_id: 'cat_karim_03',
        name: 'Karim',
        title: 'Sales Closer',
        category: 'sales_specialist',
        avatar_url: '',
        status: 'active',
        monthly_price: 5
      };
    }
    if (req.url.endsWith('/chat/ws_1/conversations')) {
      return {
        id: 'conv_1',
        workspace_id: 'ws_1',
        hired_agent_id: 'h_karim',
        title: 'Chat with Karim',
        is_pinned: false
      };
    }
    if (req.url.includes('/ops/billing/ws_1')) {
      return {
        workspace_id: 'ws_1',
        plan: 'pay_as_you_hire',
        hired_agents_count: 2,
        monthly_amount: 5,
        is_active: true,
        line_items: []
      };
    }
    if (req.url.includes('/approvals/ws_1/apr_1/review')) {
      return {
        id: 'apr_1',
        workspace_id: 'ws_1',
        proposed_by_employee_id: 'h_karim',
        proposed_by_name: 'Karim',
        action_type: 'email_outreach',
        destination_platform: 'gmail',
        proposed_payload: {},
        status: 'executed',
        created_at: new Date().toISOString()
      };
    }
    if (req.url.includes('/sync-notion')) {
      return { synced: true, mode: 'live', url: 'https://notion.so/page1' };
    }
    return [];
  };

  runInInjectionContext(injector, () => {
    agents.hireAgent('ws_1', { catalog_id: 'cat_karim_03' }).subscribe();
    billing.getBilling('ws_1').subscribe();
    chat.createConversation('ws_1', { hired_agent_id: 'h_karim', title: 'Sales Sprint' }).subscribe();
    approvals.reviewApproval('ws_1', 'apr_1', { decision: 'approve' }).subscribe();
    deliverables.syncToNotion('ws_1', 'deliv_1').subscribe();
    integrations.connect('ws_1', { provider: 'notion', account_name: 'Product Ops' }).subscribe();
    workspaces.updateWorkspace('ws_1', { brand_tone: 'Bold & Founder-Led' }).subscribe();
  });

  const urls = handler.calls.map(c => `${c.method} ${c.url}`);
  assert.ok(urls.some(u => u.includes('POST') && u.includes('/api/v1/agents/hire?workspace_id=ws_1')));
  assert.ok(urls.some(u => u.includes('GET') && u.includes('/api/v1/ops/billing/ws_1')));
  assert.ok(urls.some(u => u.includes('POST') && u.includes('/api/v1/chat/ws_1/conversations')));
  assert.ok(urls.some(u => u.includes('POST') && u.includes('/api/v1/approvals/ws_1/apr_1/review')));
  assert.ok(urls.some(u => u.includes('POST') && u.includes('/api/v1/deliverables/ws_1/deliv_1/sync-notion')));
  assert.ok(urls.some(u => u.includes('POST') && u.includes('/api/v1/ops/integrations/ws_1/connect')));
  assert.ok(urls.some(u => u.includes('PATCH') && u.includes('/api/v1/workspaces/ws_1')));
  assert.equal(billing.calculatedBurn(), 5);
});

test('4. AdminService Hits Real Admin API Endpoints', () => {
  const { handler, admin } = setupContainer();

  handler.responder = (req) => {
    if (req.url.endsWith('/admin/settings/rotate-key')) {
      return {
        master_api_key: 'mwz_live_full_secret_once',
        master_api_key_masked: 'mwz_live_••••once',
        rotated_at: new Date().toISOString()
      };
    }
    if (req.url.endsWith('/admin/logs')) {
      return { auth_logs: [], page_traffic: [], audit_logs: [] };
    }
    return {};
  };

  admin.loadOverview().subscribe();
  admin.toggleAgentEnabled('cat_karim_03', false).subscribe();
  admin.loadLogs().subscribe();
  admin.updateControls({ maintenance_mode: true }).subscribe();
  admin.rotateMasterApiKey().subscribe();

  const urls = handler.calls.map(c => `${c.method} ${c.url}`);
  assert.ok(urls.some(u => u.includes('GET') && u.endsWith('/api/v1/admin/overview')));
  assert.ok(urls.some(u => u.includes('PATCH') && u.endsWith('/api/v1/admin/agents/cat_karim_03/toggle')));
  assert.ok(urls.some(u => u.includes('GET') && u.endsWith('/api/v1/admin/logs')));
  assert.ok(urls.some(u => u.includes('PUT') && u.endsWith('/api/v1/admin/controls')));
  assert.ok(urls.some(u => u.includes('POST') && u.endsWith('/api/v1/admin/settings/rotate-key')));
  assert.equal(admin.systemSettings().master_api_key_masked, 'mwz_live_••••once');

  // Verify telemetry skips /admin routes and duplicate route visits in the same session
  (globalThis as any).window = { localStorage: undefined };
  try {
    admin.trackPageVisit('/admin');
    admin.trackPageVisit('/admin/logs');
    admin.trackPageVisit('/marketplace');
    admin.trackPageVisit('/marketplace');
    admin.trackPageVisit('/');
    const visitCalls = handler.calls.filter(c => c.url.endsWith('/api/v1/admin/telemetry/visit'));
    assert.equal(visitCalls.length, 2);
  } finally {
    delete (globalThis as any).window;
  }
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

test('6. UTC Date Parsing and Local Formatting Consistency', () => {
  const naiveUtc = parseUtcDate('2026-12-05T23:24:32.123456');
  const explicitUtc = parseUtcDate('2026-12-05T23:24:32.123456Z');
  const spaceNaiveUtc = parseUtcDate('2026-12-05 23:24:32');
  const expectedSpaceUtc = parseUtcDate('2026-12-05T23:24:32Z');

  assert.ok(naiveUtc && explicitUtc);
  assert.equal(naiveUtc.getTime(), explicitUtc.getTime());
  assert.ok(spaceNaiveUtc && expectedSpaceUtc);
  assert.equal(spaceNaiveUtc.getTime(), expectedSpaceUtc.getTime());

  // Date-only strings stay local calendar dates without shifting day across offsets
  const localCalendarDate = parseUtcDate('2026-12-05');
  assert.ok(localCalendarDate);
  assert.equal(localCalendarDate.getFullYear(), 2026);
  assert.equal(localCalendarDate.getMonth(), 11);
  assert.equal(localCalendarDate.getDate(), 5);

  // Invalid or empty inputs return safe fallbacks
  assert.equal(parseUtcDate(''), null);
  assert.equal(parseUtcDate('not-a-date'), null);
  assert.equal(formatLocalDate(undefined, 'N/A'), 'N/A');
  assert.equal(formatLocalTime(undefined, 'Just now'), 'Just now');
  assert.equal(formatLocalDateTime(undefined, 'Recent'), 'Recent');

  const pipe = new AppDatePipe();
  assert.equal(pipe.transform('2026-12-05T23:24:32', 'datetime'), formatLocalDateTime('2026-12-05T23:24:32Z'));
  assert.equal(pipe.transform('2026-12-05T23:24:32', 'date'), formatLocalDate('2026-12-05T23:24:32Z'));
  assert.equal(pipe.transform('2026-12-05T23:24:32', 'time'), formatLocalTime('2026-12-05T23:24:32Z'));
  assert.equal(pipe.transform(null, 'datetime', 'Never'), 'Never');
});

test('7. Markdown Parser Formatting, Arabic RTL Mix & XSS Escaping', () => {
  const md = [
    '### 1. خطة **السوشيال**',
    '',
    '* **السعر:** `$5/month` [اضغط هنا](https://notion.so/page?a=1&b=2)',
    '  * نقطة فرعية *مائلة*',
    '1. الخطوة الأولى',
    '2. الخطوة الثانية',
    '',
    '> نصيحة مهمة',
    '',
    '| البند | القيمة |',
    '| :--- | :---: |',
    '| ACV | $120,000 |',
    '',
    '<script>alert(1)</script> [bad](javascript:alert(1))'
  ].join('\n');

  const html = renderMarkdownToHtml(md);
  assert.match(html, /<h3[^>]*>1\. خطة <strong>السوشيال<\/strong><\/h3>/);
  assert.match(html, /<code class="md-inline-code">\$5\/month<\/code>/);
  assert.match(html, /<a class="md-link" href="https:\/\/notion\.so\/page\?a=1&amp;b=2"/);
  assert.match(html, /<li class="md-li-nested"/);
  assert.match(html, /<ol class="md-ol">/);
  assert.match(html, /<blockquote class="md-quote"/);
  assert.match(html, /<table class="md-table"/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.doesNotMatch(html, /href="javascript:/);
});

test('8. KnowledgeService Crawl, Connectors, Structured Tables & Collapsible Sidebar State', () => {
  const { knowledge, handler, layout } = setupContainer();
  const wsId = 'ws_test_01';

  handler.responder = (req: HttpRequest<unknown>) => {
    if (req.url.endsWith(`/api/v1/data/crawl/${wsId}`)) {
      return {
        status: 'ok',
        website_url: 'https://example.com',
        pages_crawled: 4,
        pages_indexed: 3,
        pages_skipped_unchanged: 1,
        total_chunks: 18,
        crawled_urls: ['https://example.com/pricing'],
        errors: []
      };
    }
    if (req.url.endsWith(`/api/v1/data/connectors/${wsId}`) && req.method === 'POST') {
      return {
        id: 'conn_01',
        workspace_id: wsId,
        provider: 'notion',
        name: 'Product Docs',
        sync_interval_minutes: 60,
        enabled: true,
        last_sync_status: 'synced',
        synced_items_count: 5,
        created_at: new Date().toISOString()
      };
    }
    if (req.url.endsWith(`/api/v1/data/connectors/${wsId}`) && req.method === 'GET') {
      return [
        {
          id: 'conn_01',
          workspace_id: wsId,
          provider: 'notion',
          name: 'Product Docs',
          sync_interval_minutes: 60,
          enabled: true,
          last_sync_status: 'synced',
          synced_items_count: 5,
          created_at: new Date().toISOString()
        }
      ];
    }
    if (req.url.endsWith(`/api/v1/data/structured/${wsId}`) && req.method === 'GET') {
      return [
        {
          id: 'ds_01',
          workspace_id: wsId,
          name: 'Q4 Sales',
          filename: 'q4_sales.csv',
          columns: ['region', 'revenue'],
          numeric_columns: ['revenue'],
          row_count: 12,
          summary_markdown: 'Rows: 12',
          source_type: 'structured_dataset',
          created_at: new Date().toISOString()
        }
      ];
    }
    if (req.url.endsWith(`/api/v1/data/structured/${wsId}/query`)) {
      return {
        status: 'ok',
        dataset_id: 'ds_01',
        filename: 'q4_sales.csv',
        operation: 'sum',
        column: 'revenue',
        value: 45000,
        row_count: 12
      };
    }
    if (req.method === 'DELETE' && req.url.endsWith(`/api/v1/data/connectors/${wsId}/conn_01`)) {
      return { message: 'Deleted', deleted_chunks: 12 };
    }
    return [];
  };

  knowledge.crawlWebsite(wsId, { website_url: 'https://example.com', max_pages: 6 }).subscribe();
  knowledge
    .createConnector(wsId, {
      provider: 'notion',
      name: 'Product Docs',
      sync_interval_minutes: 60,
      sync_immediately: true
    })
    .subscribe();
  assert.equal(knowledge.connectors().length, 1);

  knowledge.syncConnector(wsId, 'conn_01').subscribe();
  knowledge.getStructuredDatasets(wsId).subscribe();
  assert.equal(knowledge.structuredDatasets().length, 1);
  knowledge.queryStructuredDataset(wsId, { dataset_id: 'ds_01', operation: 'sum', column: 'revenue' }).subscribe();
  knowledge.deleteConnector(wsId, 'conn_01').subscribe();
  assert.equal(knowledge.connectors().length, 0);

  const urls = handler.calls.map(c => `${c.method} ${c.url}`);
  assert.ok(urls.some(u => u.startsWith('POST ') && u.endsWith(`/api/v1/data/crawl/${wsId}`)));
  assert.ok(urls.some(u => u.startsWith('POST ') && u.endsWith(`/api/v1/data/connectors/${wsId}`)));
  assert.ok(urls.some(u => u.startsWith('POST ') && u.endsWith(`/api/v1/data/connectors/${wsId}/conn_01/sync`)));
  assert.ok(urls.some(u => u.startsWith('DELETE ') && u.endsWith(`/api/v1/data/connectors/${wsId}/conn_01`)));
  assert.ok(urls.some(u => u.startsWith('GET ') && u.endsWith(`/api/v1/data/structured/${wsId}`)));
  assert.ok(urls.some(u => u.startsWith('POST ') && u.endsWith(`/api/v1/data/structured/${wsId}/query`)));

  assert.equal(layout.isUserSidebarCollapsed(), false);
  layout.toggleUserSidebar();
  assert.equal(layout.isUserSidebarCollapsed(), true);
  layout.toggleUserSidebar();
  assert.equal(layout.isUserSidebarCollapsed(), false);

  assert.equal(layout.isAdminSidebarCollapsed(), false);
  layout.toggleAdminSidebar();
  assert.equal(layout.isAdminSidebarCollapsed(), true);

  assert.equal(layout.isChatHistoryCollapsed(), false);
  layout.toggleChatHistory();
  assert.equal(layout.isChatHistoryCollapsed(), true);

  assert.equal(layout.isChatCanvasCollapsed(), false);
  layout.toggleChatCanvas();
  assert.equal(layout.isChatCanvasCollapsed(), true);
});

test('9. ChatService 24h Auto-Thread, + New Chat, Title Update & Patch Conversation', () => {
  const { handler, chat } = setupContainer();
  const wsId = 'ws_chat';
  const nowIso = new Date().toISOString();
  const staleIso = new Date(Date.now() - 48 * 60 * 60 * 1000).toISOString();

  const agentFresh: HiredAgent = {
    id: 'ha_1',
    workspace_id: wsId,
    catalog_id: 'cat_1',
    name: 'Nadia',
    title: 'Growth Strategist',
    category: 'marketing_specialist',
    avatar_url: 'https://example.com/nadia.png',
    status: 'active',
    monthly_price: 29,
    created_at: nowIso
  };

  const agentStale: HiredAgent = {
    ...agentFresh,
    id: 'ha_2',
    name: 'Karim'
  };

  handler.responder = (req) => {
    if (req.method === 'GET' && req.url.endsWith(`/api/v1/chat/${wsId}/conversations`)) {
      return [
        {
          id: 'conv_fresh',
          workspace_id: wsId,
          hired_agent_id: 'ha_1',
          title: 'Recent Thread',
          is_pinned: false,
          created_at: nowIso,
          updated_at: nowIso
        },
        {
          id: 'conv_stale',
          workspace_id: wsId,
          hired_agent_id: 'ha_2',
          title: 'Old Thread',
          is_pinned: false,
          created_at: staleIso,
          updated_at: staleIso
        }
      ];
    }
    if (req.method === 'GET' && req.url.includes('/messages')) {
      return [
        {
          id: 'm1',
          conversation_id: 'conv_fresh',
          sender: 'user',
          sender_name: 'Founder',
          content: 'Hello',
          created_at: nowIso
        }
      ];
    }
    if (req.method === 'POST' && req.url.endsWith(`/api/v1/chat/${wsId}/conversations`)) {
      return {
        id: 'conv_new_ha2',
        workspace_id: wsId,
        hired_agent_id: 'ha_2',
        title: 'New Chat with Karim',
        is_pinned: false,
        created_at: nowIso,
        updated_at: nowIso
      };
    }
    if (req.method === 'POST' && req.url.endsWith(`/api/v1/chat/${wsId}/conversations/conv_fresh/send`)) {
      return {
        user_message: { id: 'um1', conversation_id: 'conv_fresh', sender: 'user', content: 'Plan Q1', created_at: nowIso },
        assistant_message: {
          id: 'am1',
          conversation_id: 'conv_fresh',
          sender: 'agent',
          content: 'Here is the plan.',
          created_at: nowIso
        },
        conversation_title: 'Q1 Launch Plan'
      };
    }
    if (req.method === 'PATCH' && req.url.endsWith(`/api/v1/chat/${wsId}/conversations/conv_fresh`)) {
      return {
        id: 'conv_fresh',
        workspace_id: wsId,
        hired_agent_id: 'ha_1',
        title: 'Renamed Pinned Plan',
        is_pinned: true,
        created_at: nowIso,
        updated_at: nowIso
      };
    }
    return {};
  };

  chat.loadConversations(wsId).subscribe();
  assert.equal(chat.conversations().length, 2);

  // < 24h conversation is reused without creating a new thread
  chat.openChatWithAgent(agentFresh).subscribe();
  assert.equal(chat.activeConversationId(), 'conv_fresh');
  assert.equal(
    handler.calls.some(c => c.method === 'POST' && c.url.endsWith(`/api/v1/chat/${wsId}/conversations`)),
    false
  );

  // Send message updates conversation title from conversation_title
  chat.sendMessageSync(wsId, 'conv_fresh', 'Plan Q1').subscribe();
  assert.equal(chat.conversations().find(c => c.id === 'conv_fresh')?.title, 'Q1 Launch Plan');

  // PATCH updates title and pin state
  chat.updateConversation(wsId, 'conv_fresh', { title: 'Renamed Pinned Plan', is_pinned: true }).subscribe();
  const updated = chat.conversations().find(c => c.id === 'conv_fresh');
  assert.equal(updated?.title, 'Renamed Pinned Plan');
  assert.equal(updated?.is_pinned, true);

  // > 24h stale conversation starts a fresh thread
  chat.openChatWithAgent(agentStale).subscribe();
  assert.equal(chat.activeConversationId(), 'conv_new_ha2');
  assert.ok(handler.calls.some(c => c.method === 'POST' && c.url.endsWith(`/api/v1/chat/${wsId}/conversations`)));
});

test('10. WorkspaceService Falls Back to getWorkspace When List Is Empty', () => {
  const { handler, auth, workspaces } = setupContainer();

  handler.responder = (req) => {
    if (req.url.endsWith('/auth/login')) {
      return {
        access_token: 'jwt_ws',
        token_type: 'bearer',
        user: {
          id: 'u_ws',
          email: 'founder@daz.io',
          full_name: 'Founder',
          role: 'USER',
          is_active: true,
          current_active_workspace_id: 'ws_pref'
        }
      };
    }
    if (req.method === 'GET' && req.url.endsWith('/api/v1/workspaces/')) {
      return [];
    }
    if (req.method === 'GET' && req.url.endsWith('/api/v1/workspaces/ws_pref')) {
      return {
        id: 'ws_pref',
        name: 'Daz Store',
        slug: 'daz-store',
        owner_id: 'u_ws',
        website_url: 'https://www.daz-eg.net/',
        industry: 'E-Commerce',
        brand_tone: 'Modern',
        created_at: new Date().toISOString()
      };
    }
    return {};
  };

  auth.login({ email: 'founder@daz.io', password: 'pw' }).subscribe();
  workspaces.loadWorkspaces().subscribe();

  assert.equal(workspaces.activeWorkspace().id, 'ws_pref');
  assert.equal(workspaces.activeWorkspace().website_url, 'https://www.daz-eg.net/');
  assert.ok(handler.calls.some(c => c.method === 'GET' && c.url.endsWith('/api/v1/workspaces/ws_pref')));
});

test('11. AgentService.findHiredAgent Requires Auth and Matches by Catalog ID or Name', () => {
  const { handler, auth, agents } = setupContainer();
  const wsId = 'ws_agents';

  handler.responder = (req) => {
    if (req.url.endsWith('/auth/login')) {
      return {
        access_token: 'jwt_ag',
        token_type: 'bearer',
        user: {
          id: 'u_ag',
          email: 'founder@ola.io',
          full_name: 'Founder',
          role: 'USER',
          is_active: true,
          current_active_workspace_id: wsId
        }
      };
    }
    if (req.method === 'GET' && req.url.endsWith(`/api/v1/agents/my-workforce/${wsId}`)) {
      return [
        {
          id: 'hired_karim_1',
          workspace_id: wsId,
          catalog_id: 'cat_karim_03',
          name: 'Karim',
          title: 'Sales Specialist',
          category: 'sales_specialist',
          avatar_url: 'assets/agents/karim.jpg',
          status: 'active',
          monthly_price: 5
        }
      ];
    }
    return {};
  };

  // Logged out -> always returns undefined
  assert.equal(agents.findHiredAgent('cat_karim_03', 'Karim'), undefined);

  // Logged in & workforce loaded -> finds Karim by catalog_id or name (case-insensitive)
  auth.login({ email: 'founder@ola.io', password: 'pw' }).subscribe();
  agents.getMyWorkforce(wsId).subscribe();

  assert.equal(agents.findHiredAgent('cat_karim_03')?.id, 'hired_karim_1');
  assert.equal(agents.findHiredAgent(undefined, 'karim')?.id, 'hired_karim_1');
  assert.equal(agents.findHiredAgent('cat_other', 'Nora'), undefined);
});
