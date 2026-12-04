import { Component, Input, Output, EventEmitter } from '@angular/core';
import { CommonModule } from '@angular/common';

/** Reusable Google OAuth button shared across Sign In and Sign Up pages. */
@Component({
  selector: 'app-google-auth-button',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './google-auth-button.component.html',
  styleUrl: './google-auth-button.component.css'
})
export class GoogleAuthButtonComponent {
  @Input() label = 'Continue with Google';
  @Output() clicked = new EventEmitter<void>();
}
