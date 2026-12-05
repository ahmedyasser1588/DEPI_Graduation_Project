import { Routes } from '@angular/router';
import { MainLayoutComponent } from './layout/main-layout.component';
import { AdminLayoutComponent } from './layout/admin-layout/admin-layout.component';
import { adminGuard } from './core/guards/admin.guard';
import { userGuard } from './core/guards/user.guard';

export const routes: Routes = [
  // Public Marketing & Informational Routes
  {
    path: '',
    pathMatch: 'full',
    loadComponent: () =>
      import('./features/landing/landing.component').then(m => m.LandingComponent)
  },
  {
    path: 'landing',
    loadComponent: () =>
      import('./features/landing/landing.component').then(m => m.LandingComponent)
  },
  {
    path: 'marketplace',
    loadComponent: () =>
      import('./features/marketplace/marketplace.component').then(m => m.MarketplaceComponent)
  },
  {
    path: 'how-it-works',
    loadComponent: () =>
      import('./features/how-it-works/how-it-works.component').then(m => m.HowItWorksComponent)
  },
  {
    path: 'pricing',
    loadComponent: () =>
      import('./features/pricing/pricing.component').then(m => m.PricingComponent)
  },

  // Public Auth Routes
  {
    path: 'auth/login',
    loadComponent: () =>
      import('./features/auth/login/login.component').then(m => m.LoginComponent)
  },
  {
    path: 'auth/register',
    loadComponent: () =>
      import('./features/auth/register/register.component').then(m => m.RegisterComponent)
  },
  {
    path: 'auth/google/callback',
    loadComponent: () =>
      import('./features/auth/google-callback/google-callback.component').then(m => m.GoogleCallbackComponent)
  },
  {
    path: 'onboarding',
    canActivate: [userGuard],
    loadComponent: () =>
      import('./features/workspaces/workspace-onboarding.component').then(m => m.WorkspaceOnboardingComponent)
  },

  // Dedicated Admin Control Plane (Completely Isolated from User Dashboard)
  {
    path: 'admin',
    component: AdminLayoutComponent,
    canActivate: [adminGuard],
    children: [
      {
        path: '',
        pathMatch: 'full',
        loadComponent: () =>
          import('./features/admin/admin-overview/admin-overview.component').then(m => m.AdminOverviewComponent)
      },
      {
        path: 'agents',
        loadComponent: () =>
          import('./features/admin/admin-agents/admin-agents.component').then(m => m.AdminAgentsComponent)
      },
      {
        path: 'logs',
        loadComponent: () =>
          import('./features/admin/admin-logs/admin-logs.component').then(m => m.AdminLogsComponent)
      },
      {
        path: 'users',
        loadComponent: () =>
          import('./features/admin/admin-users/admin-users.component').then(m => m.AdminUsersComponent)
      },
      {
        path: 'controls',
        loadComponent: () =>
          import('./features/admin/admin-controls/admin-controls.component').then(m => m.AdminControlsComponent)
      },
      {
        path: 'settings',
        loadComponent: () =>
          import('./features/admin/admin-settings/admin-settings.component').then(m => m.AdminSettingsComponent)
      }
    ]
  },

  // User Workspace Dashboard wrapped in MainLayout (Users Only)
  {
    path: '',
    component: MainLayoutComponent,
    canActivate: [userGuard],
    children: [
      {
        path: 'workspaces',
        loadComponent: () =>
          import('./features/workspaces/workspace-list.component').then(m => m.WorkspaceListComponent)
      },
      {
        path: 'workspaces/onboarding',
        loadComponent: () =>
          import('./features/workspaces/workspace-onboarding.component').then(m => m.WorkspaceOnboardingComponent)
      },
      {
        path: 'employees',
        loadComponent: () =>
          import('./features/employees/employee-list.component').then(m => m.EmployeeListComponent)
      },
      {
        path: 'chat',
        loadComponent: () =>
          import('./features/chat/chat-studio.component').then(m => m.ChatStudioComponent)
      },
      {
        path: 'chat/:conversationId',
        loadComponent: () =>
          import('./features/chat/chat-studio.component').then(m => m.ChatStudioComponent)
      },
      {
        path: 'approvals',
        loadComponent: () =>
          import('./features/approvals/approval-center.component').then(m => m.ApprovalCenterComponent)
      },
      {
        path: 'deliverables',
        loadComponent: () =>
          import('./features/deliverables/deliverables-hub.component').then(m => m.DeliverablesHubComponent)
      },
      {
        path: 'knowledge-base',
        loadComponent: () =>
          import('./features/knowledge-base/knowledge-base.component').then(m => m.KnowledgeBaseComponent)
      },
      {
        path: 'integrations',
        loadComponent: () =>
          import('./features/integrations/integrations-hub.component').then(m => m.IntegrationsHubComponent)
      },
      {
        path: 'integrations/gmail/callback',
        loadComponent: () =>
          import('./features/integrations/callbacks/gmail-callback.component').then(m => m.GmailCallbackComponent)
      },
      {
        path: 'integrations/notion/callback',
        loadComponent: () =>
          import('./features/integrations/callbacks/notion-callback.component').then(m => m.NotionCallbackComponent)
      },
      {
        path: 'billing',
        loadComponent: () =>
          import('./features/billing/billing.component').then(m => m.BillingComponent)
      }
    ]
  },

  // Fallback Wildcard
  {
    path: '**',
    redirectTo: ''
  }
];
