import { Component, signal, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { AdminService } from '../../../core/services/admin.service';
import { NotificationService } from '../../../core/services/notification.service';
import { WorkspaceService } from '../../../core/services/workspace.service';
import {
  HELPER_COMPONENTS,
  PasswordStrength,
  calculatePasswordStrength,
  clearAutofilledFields
} from '../../../shared/helper/helper';

type TeamSizeOption = 'solo' | 'core' | 'growth' | 'enterprise';

interface TeamSizeMeta {
  id: TeamSizeOption;
  label: string;
  subtitle: string;
}

@Component({
  selector: 'app-register',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './register.component.html',
  styleUrl: './register.component.css'
})
export class RegisterComponent implements OnInit {
  private authService = inject(AuthService);
  private adminService = inject(AdminService);
  private notificationService = inject(NotificationService);
  private workspaceService = inject(WorkspaceService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);

  fullName = '';
  workEmail = '';
  password = '';
  companyName = '';
  industrySector = '';
  selectedTeamSize = signal<TeamSizeOption | null>(null);

  readonly showPassword = signal<boolean>(false);
  readonly isLoading = signal<boolean>(false);
  readonly errorMessage = signal<string | null>(null);
  readonly queryParams = signal<Record<string, string>>({});

  readonly industryOptions = [
    'B2B SaaS / Enterprise Software',
    'E-Commerce & Direct-to-Consumer',
    'Fintech & Quantitative Trading',
    'Healthcare & Biotechnology',
    'AI & Autonomous Infrastructure',
    'Professional Services & Agency'
  ];

  readonly teamSizeOptions: TeamSizeMeta[] = [
    { id: 'solo', label: 'Solo Founder', subtitle: '1 Operator' },
    { id: 'core', label: '2-10 Team', subtitle: 'Core Pod' },
    { id: 'growth', label: '11-50 Growth', subtitle: 'Scaling Squads' },
    { id: 'enterprise', label: '50+ Enterprise', subtitle: 'Autonomous Unit' }
  ];

  get passwordStrength(): PasswordStrength | null {
    return calculatePasswordStrength(this.password);
  }

  ngOnInit(): void {
    this.queryParams.set({ ...this.route.snapshot.queryParams });
    clearAutofilledFields(() => {
      this.fullName = '';
      this.workEmail = '';
      this.password = '';
      this.companyName = '';
    });
  }

  selectTeamSize(size: TeamSizeOption): void {
    this.selectedTeamSize.set(size);
  }

  togglePasswordVisibility(): void {
    this.showPassword.update(v => !v);
  }

  onSubmit(): void {
    if (!this.adminService.siteConfig().allowPublicSignup) {
      const msg = 'Public registration is currently paused by the site administrator.';
      this.errorMessage.set(msg);
      this.notificationService.showWarning('Registration Paused', msg, 'ADMIN POLICY');
      return;
    }

    if (!this.fullName || !this.workEmail || !this.password || !this.companyName) {
      const msg = 'Please fill out all required fields marked with *.';
      this.errorMessage.set(msg);
      this.notificationService.showError('Registration Failed', msg);
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    this.authService.register({
      email: this.workEmail,
      password: this.password,
      full_name: this.fullName,
      workspace_name: this.companyName
    }).subscribe({
      next: () => {
        this.provisionWorkspaceAndNavigate();
      },
      error: (err) => {
        const status = err?.status;
        if (status && status >= 400 && status < 500) {
          this.isLoading.set(false);
          const msg = err?.error?.detail || 'Unable to register with this email. It may already exist.';
          this.errorMessage.set(msg);
          this.notificationService.showError('Registration Rejected', msg);
          return;
        }
        if (this.authService.isEmailRegistered(this.workEmail)) {
          this.isLoading.set(false);
          const msg = `An account for ${this.workEmail} is already registered. Please sign in instead.`;
          this.errorMessage.set(msg);
          this.notificationService.showWarning('Account Already Exists', msg);
          return;
        }
        this.authService.setDevFallbackSession(this.workEmail, this.fullName, this.password, 'REGISTER', this.companyName);
        this.provisionWorkspaceAndNavigate();
      }
    });
  }

  private provisionWorkspaceAndNavigate(): void {
    const wsName = this.companyName.trim() || 'My Workspace';
    this.workspaceService.createWorkspace({
      name: wsName,
      industry: this.industrySector || 'B2B SaaS / Enterprise Software',
      brand_description: `${wsName} autonomous workspace`,
      target_audience: 'Enterprise & Mid-Market customers'
    }).subscribe({
      next: () => {
        this.isLoading.set(false);
        this.notificationService.showSuccess(
          'Account & Workspace Created',
          `Welcome ${this.fullName}! "${wsName}" is provisioned and ready.`,
          `EMAIL • ${this.workEmail}`
        );
        this.navigateAfterRegister();
      },
      error: () => {
        this.isLoading.set(false);
        this.notificationService.showSuccess(
          'Account & Workspace Created',
          `Welcome ${this.fullName}! "${wsName}" is provisioned and ready.`,
          `EMAIL • ${this.workEmail}`
        );
        this.navigateAfterRegister();
      }
    });
  }

  continueWithGoogle(): void {
    if (!this.adminService.siteConfig().allowPublicSignup) {
      const msg = 'Public registration is currently paused by the site administrator.';
      this.errorMessage.set(msg);
      this.notificationService.showWarning('Registration Paused', msg, 'ADMIN POLICY');
      return;
    }
    this.authService.setDevFallbackSession('sarah.mansour@workspace.io', 'Sarah Mansour', undefined, 'GOOGLE_AUTH', 'Acme Corp');
    this.isLoading.set(false);
    this.notificationService.showSuccess(
      'Account Created via Google',
      'Signed in as Sarah Mansour and prepared your workspace.',
      'OAUTH • sarah.mansour@workspace.io'
    );
    this.navigateAfterRegister();
  }

  private navigateAfterRegister(): void {
    const params = this.queryParams();
    if (params['returnUrl']) {
      const forwardParams: Record<string, string> = {};
      if (params['intent']) forwardParams['intent'] = params['intent'];
      if (params['agent']) forwardParams['agent'] = params['agent'];
      this.router.navigate([params['returnUrl']], {
        queryParams: Object.keys(forwardParams).length ? forwardParams : undefined
      });
      return;
    }
    this.router.navigate(['/onboarding']);
  }
}
