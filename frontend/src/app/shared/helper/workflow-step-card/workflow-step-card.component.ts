import { Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';

export interface WorkflowStep {
  step: string;
  title: string;
  description: string;
  tag: string;
  icon: string;
}

/** Reusable Operational Workflow Step Card. */
@Component({
  selector: 'app-workflow-step-card',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './workflow-step-card.component.html',
  styleUrl: './workflow-step-card.component.css'
})
export class WorkflowStepCardComponent {
  @Input({ required: true }) step!: WorkflowStep;
}
