import { Component, Input, computed, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterModule } from '@angular/router';
import { AgentService } from '../../../core/services/agent.service';
import { AuthService } from '../../../core/services/auth.service';
import { HiredAgent } from '../../../models';

export interface AgentArchetype {
  id: string;
  catalogId?: string;
  name: string;
  code: string;
  role: string;
  price: string;
  rating: string;
  runs: string;
  bio: string;
  skills: string[];
  avatarUrl: string;
  isSupervisor?: boolean;
}

/** Reusable Executive AI Specialist Card with interactive hover animation & login-gated hiring. */
@Component({
  selector: 'app-agent-card',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './agent-card.component.html',
  styleUrl: './agent-card.component.css'
})
export class AgentCardComponent {
  @Input({ required: true }) agent!: AgentArchetype;

  private agentService = inject(AgentService);
  private authService = inject(AuthService);
  private router = inject(Router);

  readonly isAuthenticated = this.authService.isAuthenticated;

  hiredRecord(): HiredAgent | undefined {
    return this.agentService.findHiredAgent(this.agent?.catalogId, this.agent?.name);
  }

  isHired(): boolean {
    return !!this.hiredRecord();
  }

  handleActionClick(event: Event): void {
    event.preventDefault();
    event.stopPropagation();

    if (!this.authService.isAuthenticated()) {
      this.router.navigate(['/auth/login'], {
        queryParams: {
          returnUrl: this.agent.isSupervisor ? '/chat' : '/marketplace',
          intent: this.agent.isSupervisor ? 'access' : 'hire',
          agent: this.agent.catalogId || this.agent.id,
          agentName: this.agent.name
        }
      });
      return;
    }

    const hired = this.hiredRecord();
    if (hired) {
      this.router.navigate(['/chat'], {
        queryParams: { agentId: hired.id }
      });
      return;
    }

    if (this.agent.isSupervisor) {
      this.router.navigate(['/chat']);
    } else {
      this.router.navigate(['/marketplace'], {
        queryParams: { intent: 'hire', agent: this.agent.catalogId || this.agent.id }
      });
    }
  }
}
