import { Component, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterModule } from '@angular/router';
import { forkJoin, of } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import {
  HELPER_COMPONENTS,
  PasswordStrength,
  calculatePasswordStrength,
  clearAutofilledFields
} from '../../shared/helper/helper';

export interface StagedVaultFile {
  id: string;
  name: string;
  sizeLabel: string;
  file?: File;
}

@Component({
  selector: 'app-workspace-onboarding',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule, ...HELPER_COMPONENTS],
  templateUrl: './workspace-onboarding.component.html',
  styleUrl: './workspace-onboarding.component.css'
})
export class WorkspaceOnboardingComponent implements OnInit {
  private authService = inject(AuthService);
  private notificationService = inject(NotificationService);
  private workspaceService = inject(WorkspaceService);
  private knowledgeService = inject(KnowledgeService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);

  fullName = '';
  workEmail = '';
  companyName = '';
  marketSector = '';
  password = '';

  readonly showPassword = signal<boolean>(false);
  readonly isDragging = signal<boolean>(false);
  readonly isSubmitting = signal<boolean>(false);
  readonly errorMessage = signal<string | null>(null);
  readonly stagedFiles = signal<StagedVaultFile[]>([]);

  readonly reservedAgent = signal({
    name: 'Karim',
    code: 'WRK-8092',
    role: 'Sales Specialist & Deal Closer • Ready for Deployment',
    price: '$5/mo RESERVED SEAT',
    avatarUrl: 'https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=256&q=80'
  });

  readonly sectorOptions = [
    'B2B SaaS / Enterprise Software',
    'Fintech & Quantitative Trading',
    'E-Commerce & Direct-to-Consumer',
    'Healthcare & Biotechnology',
    'AI & Autonomous Infrastructure',
    'Professional Services & Agency'
  ];

  get passwordStrength(): PasswordStrength | null {
    return calculatePasswordStrength(this.password);
  }

  ngOnInit(): void {
    clearAutofilledFields(() => {
      this.fullName = '';
      this.workEmail = '';
      this.companyName = '';
      this.password = '';
    });

    const agentParam = this.route.snapshot.queryParams['agent'];
    if (agentParam === 'nora') {
      this.reservedAgent.set({
        name: 'Nora',
        code: 'WRK-2041',
        role: 'Growth Marketing & Acquisition • Ready for Deployment',
        price: '$5/mo RESERVED SEAT',
        avatarUrl: 'https://images.unsplash.com/photo-1494790108377-be9c29b29330?auto=format&fit=crop&w=256&q=80'
      });
    } else if (agentParam === 'salma') {
      this.reservedAgent.set({
        name: 'Salma',
        code: 'WRK-9012',
        role: 'Financial Modeling & Unit Economics • Ready for Deployment',
        price: '$5/mo RESERVED SEAT',
        avatarUrl: 'https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&w=256&q=80'
      });
    }
  }

  togglePasswordVisibility(): void {
    this.showPassword.update(v => !v);
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(true);
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(false);
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(false);
    if (event.dataTransfer?.files?.length) {
      this.stageFileList(event.dataTransfer.files);
    }
  }

  onFilesSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files?.length) {
      this.stageFileList(input.files);
      input.value = '';
    }
  }

  private stageFileList(files: FileList): void {
    this.errorMessage.set(null);
    const maxBytes = 25 * 1024 * 1024;
    const added: StagedVaultFile[] = [];

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (!/\.(pdf|docx|txt)$/i.test(file.name)) {
        const msg = `Unsupported file type: ${file.name}. Please upload PDF, DOCX, or TXT.`;
        this.errorMessage.set(msg);
        this.notificationService.showError('Unsupported File Format', msg);
        continue;
      }
      if (file.size > maxBytes) {
        const msg = `File ${file.name} exceeds the 25MB limit.`;
        this.errorMessage.set(msg);
        this.notificationService.showError('File Too Large', msg);
        continue;
      }
      added.push({
        id: `${file.name}_${Date.now()}_${i}`,
        name: file.name,
        sizeLabel: this.formatBytes(file.size),
        file
      });
    }

    if (added.length > 0) {
      this.stagedFiles.update(list => [...list, ...added]);
      this.notificationService.showInfo(
        'Document Staged',
        `${added.length} file(s) queued for ChromaDB vector ingestion.`
      );
    }
  }

  removeFile(id: string): void {
    this.stagedFiles.update(list => list.filter(f => f.id !== id));
  }

  private formatBytes(bytes: number): string {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  skipForNow(): void {
    if (!this.authService.isAuthenticated()) {
      this.authService.setDevFallbackSession(
        this.workEmail || 'founder@mowuzzuf.ai',
        this.fullName || undefined
      );
    }
    this.notificationService.showInfo(
      'Workspace Opened',
      'You can upload Knowledge Vault documents anytime from the Knowledge Base tab.'
    );
    this.router.navigate(['/employees']);
  }

  onSubmit(): void {
    if (!this.fullName || !this.workEmail || !this.companyName || !this.password) {
      const msg = 'Please complete all required credentials & workspace fields.';
      this.errorMessage.set(msg);
      this.notificationService.showError('Setup Incomplete', msg);
      return;
    }

    this.isSubmitting.set(true);
    this.errorMessage.set(null);

    this.workspaceService.updateActiveWorkspaceDetails({
      name: this.companyName.trim(),
      industry: this.marketSector || 'B2B SaaS / Enterprise Software'
    });

    const workspaceId = this.workspaceService.activeWorkspace().id;
    const filesToUpload = this.stagedFiles().filter(f => !!f.file).map(f => f.file!);

    const upload$ = filesToUpload.length
      ? forkJoin(filesToUpload.map(f => this.knowledgeService.uploadDocument(workspaceId, f)))
      : of([]);

    upload$.subscribe({
      next: () => {
        this.authService.setDevFallbackSession(this.workEmail, this.fullName, this.password);
        this.isSubmitting.set(false);
        this.notificationService.showSuccess(
          'Workspace Launched',
          `"${this.companyName.trim()}" is configured with your knowledge vault ready.`,
          `OWNER • ${this.workEmail}`
        );
        this.router.navigate(['/employees']);
      },
      error: () => {
        this.authService.setDevFallbackSession(this.workEmail, this.fullName, this.password);
        this.isSubmitting.set(false);
        this.notificationService.showSuccess(
          'Workspace Launched',
          `"${this.companyName.trim()}" is live and ready in your directory.`,
          `OWNER • ${this.workEmail}`
        );
        this.router.navigate(['/employees']);
      }
    });
  }
}
