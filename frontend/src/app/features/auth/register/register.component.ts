import { Component, signal, inject, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { AdminService } from '../../../core/services/admin.service';
import { NotificationService } from '../../../core/services/notification.service';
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
    if (!this.adminService.siteConfig().allow_public_signup) {
      const msg = 'Public registration is currently paused by the site administrator.';
      this.errorMessage.set(msg);
      this.notificationService.showWarning('Registration Paused', msg, 'ADMIN POLICY');
      return;
    }

    if (!this.fullName.trim() || !this.workEmail.trim() || !this.password || !this.companyName.trim()) {
      const msg = 'Please fill out all required fields marked with *.';
      this.errorMessage.set(msg);
      this.notificationService.showError('Registration Failed', msg);
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);

    const teamMeta = this.teamSizeOptions.find(t => t.id === this.selectedTeamSize());
    const wsName = this.companyName.trim();

    this.authService
      .register({
        email: this.workEmail.trim(),
        password: this.password,
        full_name: this.fullName.trim(),
        workspace_name: wsName,
        industry: this.industrySector || 'B2B SaaS / Enterprise Software',
        brand_description: teamMeta
          ? `${wsName} (${teamMeta.label} — ${teamMeta.subtitle})`
          : `${wsName} autonomous workspace`
      })
      .subscribe({
        next: (res) => {
          this.isLoading.set(false);
          this.notificationService.showSuccess(
            'Account & Workspace Created',
            `Welcome ${res.user.full_name}! "${wsName}" and your AI Co-Founder Alex are ready.`,
            `EMAIL • ${res.user.email}`
          );
          this.navigateAfterRegister();
        },
        error: (err) => {
          this.isLoading.set(false);
          const msg =
            err?.error?.detail ||
            (err?.status === 0
              ? 'Unable to connect to server. Please check your internet connection.'
              : 'Unable to complete registration. This email may already be in use.');
          this.errorMessage.set(msg);
          this.notificationService.showError('Registration Rejected', msg);
        }
      });
  }

  continueWithGoogle(): void {
    if (!this.adminService.siteConfig().allow_public_signup) {
      const msg = 'Public registration is currently paused by the site administrator.';
      this.errorMessage.set(msg);
      this.notificationService.showWarning('Registration Paused', msg, 'ADMIN POLICY');
      return;
    }

    this.isLoading.set(true);
    this.errorMessage.set(null);
    const params = this.queryParams();
    if (params['returnUrl']) {
      sessionStorage.setItem('mwz_google_return_url', params['returnUrl']);
    } else {
      sessionStorage.removeItem('mwz_google_return_url');
    }
    sessionStorage.setItem('mwz_google_auth_mode', 'register');

    const redirectUri = `${window.location.origin}/auth/google/callback`;
    this.authService.getGoogleAuthUrl(redirectUri).subscribe({
      next: (res) => {
        window.location.href = res.authorization_url;
      },
      error: (err) => {
        this.isLoading.set(false);
        const msg = err?.error?.detail || 'Google OAuth registration is unavailable right now.';
        this.errorMessage.set(msg);
        this.notificationService.showError('Google Sign-Up Unavailable', msg);
      }
    });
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
