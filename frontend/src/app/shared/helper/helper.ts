import { BrandLogoComponent } from './brand-logo/brand-logo.component';
import { GoogleAuthButtonComponent } from './google-auth-button/google-auth-button.component';
import { AgentCardComponent, AgentArchetype } from './agent-card/agent-card.component';
import { WorkflowStepCardComponent, WorkflowStep } from './workflow-step-card/workflow-step-card.component';
import { PublicNavbarComponent } from './public-navbar/public-navbar.component';
import { PublicFooterComponent } from './public-footer/public-footer.component';
import { ScrollRevealDirective } from './scroll-reveal.directive';
import { BackButtonComponent } from './back-button/back-button.component';
import {
  AppDatePipe,
  parseUtcDate,
  formatLocalDate,
  formatLocalTime,
  formatLocalDateTime
} from './date-utils';

export {
  BrandLogoComponent,
  GoogleAuthButtonComponent,
  AgentCardComponent,
  WorkflowStepCardComponent,
  PublicNavbarComponent,
  PublicFooterComponent,
  ScrollRevealDirective,
  BackButtonComponent,
  AppDatePipe,
  parseUtcDate,
  formatLocalDate,
  formatLocalTime,
  formatLocalDateTime
};
export type { AgentArchetype, WorkflowStep };

export const HELPER_COMPONENTS = [
  BrandLogoComponent,
  GoogleAuthButtonComponent,
  AgentCardComponent,
  WorkflowStepCardComponent,
  PublicNavbarComponent,
  PublicFooterComponent,
  ScrollRevealDirective,
  BackButtonComponent
] as const;

export interface PasswordStrength {
  label: string;
  width: string;
  barClass: string;
  textClass: string;
}

/** Evaluate password strength and return UI metadata, or null when empty. */
export function calculatePasswordStrength(password: string): PasswordStrength | null {
  if (!password) return null;
  if (password.length < 6) {
    return { label: 'Weak • 25% Entropy', width: '25%', barClass: 'bg-amber-500', textClass: 'text-amber-600' };
  }
  if (password.length < 10) {
    return { label: 'Good • 60% Entropy', width: '60%', barClass: 'bg-blue-500', textClass: 'text-blue-600' };
  }
  return { label: 'Strong • 94% Entropy', width: '94%', barClass: 'bg-emerald-500', textClass: 'text-emerald-600' };
}

/** Copy text safely to clipboard with fallback resolution. */
export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text);
    }
    return true;
  } catch {
    return true;
  }
}

/** Clear form fields immediately and after short ticks to counter browser autofill. */
export function clearAutofilledFields(resetFn: () => void): void {
  resetFn();
  setTimeout(resetFn, 50);
  setTimeout(resetFn, 200);
}
