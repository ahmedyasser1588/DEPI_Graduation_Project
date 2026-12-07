import { Component, OnInit, inject, signal, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { forkJoin, Observable, of } from 'rxjs';
import { AuthService } from '../../core/services/auth.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { HELPER_COMPONENTS } from '../../shared/helper/helper';

export interface StagedVaultFile {
  id: string;
  name: string;
  sizeLabel: string;
  file: File;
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
  private router = inject(Router);

  brandDescription = '';
  targetAudience = '';
  websiteUrl = '';
  brandTone = 'Professional & Direct';

  readonly currentUser = this.authService.currentUser;
  readonly activeWorkspaceId = computed(
    () => this.currentUser()?.current_active_workspace_id || this.workspaceService.activeWorkspace()?.id || ''
  );
  readonly activeWorkspaceName = computed(
    () => this.workspaceService.activeWorkspace()?.name || 'Your New Workspace'
  );

  readonly isDragging = signal<boolean>(false);
  readonly isSubmitting = signal<boolean>(false);
  readonly errorMessage = signal<string | null>(null);
  readonly stagedFiles = signal<StagedVaultFile[]>([]);

  readonly toneOptions = [
    'Professional & Direct',
    'Bold & Founder-Led',
    'Consultative & Analytical',
    'Friendly & Approachable',
    'Executive Enterprise'
  ];

  ngOnInit(): void {
    const wsId = this.activeWorkspaceId();
    if (wsId && typeof this.workspaceService.loadWorkspaces === 'function') {
      this.workspaceService.loadWorkspaces().subscribe({
        next: () => {
          const ws = this.workspaceService.activeWorkspace();
          if (ws) {
            this.brandDescription = ws.brand_description || '';
            this.targetAudience = ws.target_audience || '';
            this.websiteUrl = ws.website_url || '';
            this.brandTone = ws.brand_tone || ws.settings?.brand_tone || this.brandTone;
          }
        },
        error: () => {}
      });
    }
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
      if (!/\.(pdf|docx|txt|md)$/i.test(file.name)) {
        const msg = `Unsupported file type: ${file.name}. Please upload PDF, DOCX, TXT, or MD.`;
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
    this.notificationService.showInfo(
      'Workspace Opened',
      'You can complete your brand profile and Knowledge Vault anytime.'
    );
    this.router.navigate(['/employees']);
  }

  onSubmit(): void {
    const workspaceId = this.activeWorkspaceId();
    if (!workspaceId) {
      this.router.navigate(['/employees']);
      return;
    }

    this.isSubmitting.set(true);
    this.errorMessage.set(null);

    const hasBrandDetails =
      !!this.brandDescription.trim() ||
      !!this.targetAudience.trim() ||
      !!this.websiteUrl.trim() ||
      !!this.brandTone.trim();

    const filesToUpload = this.stagedFiles().map(f => f.file);
    const operations: Observable<unknown>[] = [];

    const rawUrl = this.websiteUrl.trim();
    const normalizedUrl = rawUrl
      ? (/^https?:\/\//i.test(rawUrl) ? rawUrl : `https://${rawUrl}`)
      : undefined;

    if (hasBrandDetails) {
      operations.push(
        this.workspaceService.updateWorkspace(workspaceId, {
          brand_description: this.brandDescription.trim() || undefined,
          target_audience: this.targetAudience.trim() || undefined,
          website_url: normalizedUrl,
          brand_tone: this.brandTone || undefined
        })
      );
    }

    for (const file of filesToUpload) {
      operations.push(this.knowledgeService.uploadDocument(workspaceId, file));
    }

    const run$: Observable<unknown> = operations.length > 0 ? forkJoin(operations) : of([]);

    run$.subscribe({
        next: () => {
          this.isSubmitting.set(false);
          this.notificationService.showSuccess(
            'Brand Profile & Vault Saved',
            'Your AI workforce now has your brand context and uploaded knowledge.',
            `WORKSPACE • ${this.activeWorkspaceName()}`
          );
          this.router.navigate(['/employees']);
        },
        error: (err) => {
          this.isSubmitting.set(false);
          const msg = err?.error?.detail || 'Failed to save workspace details or upload files.';
          this.errorMessage.set(msg);
          this.notificationService.showError('Onboarding Update Failed', msg);
        }
      });
  }
}
