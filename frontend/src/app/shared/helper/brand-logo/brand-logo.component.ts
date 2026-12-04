import { Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterModule } from '@angular/router';

/** Unified Mowuzzuf.ai typographic brand logo. */
@Component({
  selector: 'app-brand-logo',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './brand-logo.component.html',
  styleUrl: './brand-logo.component.css'
})
export class BrandLogoComponent {
  @Input() linkTo = '/';
  @Input() size: 'sm' | 'md' | 'lg' | 'xl' = 'lg';

  get sizeClass(): string {
    switch (this.size) {
      case 'sm': return 'text-base';
      case 'md':
      case 'lg': return 'text-lg';
      case 'xl': return 'text-2xl';
    }
  }
}
