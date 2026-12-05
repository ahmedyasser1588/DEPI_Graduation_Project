import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterModule } from '@angular/router';
import { AdminService } from '../../../core/services/admin.service';
import { NotificationService } from '../../../core/services/notification.service';
import { AdminAgentCatalogItem, AdminAgentRagDoc } from '../../../models';

@Component({
  selector: 'app-admin-agents',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './admin-agents.component.html',
  styleUrl: './admin-agents.component.css'
})
export class AdminAgentsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  private readonly notificationService = inject(NotificationService);
  private readonly route = inject(ActivatedRoute);

  readonly agents = this.adminService.adminAgents;
  readonly agentRagDocsMap = this.adminService.agentRagDocs;
  readonly selectedCatalogId = signal<string>('');
  readonly isDragging = signal<boolean>(false);

  readonly selectedAgent = computed<AdminAgentCatalogItem | null>(() => {
    const id = this.selectedCatalogId();
    const list = this.agents();
    return list.find(a => a.id === id) || list[0] || null;
  });

  readonly selectedAgentRagFiles = computed<AdminAgentRagDoc[]>(() => {
    const id = this.selectedAgent()?.id;
    return id ? (this.agentRagDocsMap()[id] || []) : [];
  });

  readonly totalAgentsEnabled = computed(
    () => this.agents().filter(a => a.is_enabled !== false).length
  );

  readonly totalRagFilesCount = computed(() =>
    this.agents().reduce((acc, a) => acc + (a.rag_docs_count || 0), 0)
  );

  ngOnInit(): void {
    const queryAgent = this.route.snapshot.queryParamMap.get('agent');
    this.adminService.loadAgents().subscribe({
      next: list => {
        if (queryAgent && list.some(a => a.id === queryAgent)) {
          this.selectedCatalogId.set(queryAgent);
          this.adminService.getAgentRagDocs(queryAgent).subscribe({ error: () => {} });
        } else if (list.length > 0) {
          this.selectedCatalogId.set(list[0].id);
          this.adminService.getAgentRagDocs(list[0].id).subscribe({ error: () => {} });
        }
      },
      error: () => {}
    });
  }

  selectAgent(agent: AdminAgentCatalogItem): void {
    this.selectedCatalogId.set(agent.id);
    this.adminService.getAgentRagDocs(agent.id).subscribe({ error: () => {} });
  }

  toggleAgentStatus(agent: AdminAgentCatalogItem, event?: Event): void {
    event?.stopPropagation();
    const nextEnabled = !(agent.is_enabled !== false);
    this.adminService.toggleAgentEnabled(agent.id, nextEnabled).subscribe({
      next: () => {
        if (nextEnabled) {
          this.notificationService.showSuccess(
            `${agent.name} Activated`,
            `${agent.name} is now live in the Marketplace and available for user teams.`
          );
        } else {
          this.notificationService.showWarning(
            `${agent.name} Paused`,
            `${agent.name} has been paused by Admin and cannot be newly hired.`
          );
        }
      },
      error: (err) => {
        this.notificationService.showError('Toggle Failed', err?.error?.detail || 'Could not update agent.');
      }
    });
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(true);
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(false);
  }

  onDropForSelected(event: DragEvent): void {
    event.preventDefault();
    this.isDragging.set(false);
    const agent = this.selectedAgent();
    const files = event.dataTransfer?.files;
    if (agent && files?.length) {
      this.processFiles(agent, files);
    }
  }

  onFilesSelectedForAgent(agent: AdminAgentCatalogItem, event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files?.length) {
      this.selectedCatalogId.set(agent.id);
      this.processFiles(agent, input.files);
      input.value = '';
    }
  }

  private processFiles(agent: AdminAgentCatalogItem, files: FileList): void {
    const maxBytes = 25 * 1024 * 1024;
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (!/\.(pdf|docx|txt|csv|md)$/i.test(file.name)) {
        this.notificationService.showError(
          'Unsupported RAG File',
          `"${file.name}" is not supported. Upload PDF, DOCX, TXT, MD, or CSV.`
        );
        continue;
      }
      if (file.size > maxBytes) {
        this.notificationService.showError(
          'File Exceeds 25MB Limit',
          `"${file.name}" exceeds the 25MB ChromaDB ingestion limit.`
        );
        continue;
      }

      this.adminService.uploadAgentRagDoc(agent.id, file).subscribe({
        next: () => {
          this.notificationService.showSuccess(
            `RAG Knowledge Updated for ${agent.name}`,
            `Uploaded "${file.name}" into ${agent.name}'s vector store.`
          );
          this.adminService.loadAgents().subscribe({ error: () => {} });
        },
        error: (err) => {
          this.notificationService.showError(
            'Upload Failed',
            err?.error?.detail || `Could not upload "${file.name}".`
          );
        }
      });
    }
  }

  removeRagFile(file: AdminAgentRagDoc): void {
    const agent = this.selectedAgent();
    if (!agent) return;
    this.adminService.deleteAgentRagDoc(agent.id, file.id).subscribe({
      next: () => {
        this.notificationService.showInfo(
          'RAG File Removed',
          `Removed "${file.filename}" from ${agent.name}'s knowledge base.`
        );
        this.adminService.loadAgents().subscribe({ error: () => {} });
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not remove RAG file.');
      }
    });
  }

  formatFileSize(bytes?: number): string {
    if (!bytes) return '0 KB';
    if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    return Math.max(1, Math.round(bytes / 1024)) + ' KB';
  }

  formatTime(iso?: string): string {
    if (!iso) return 'Just now';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit' }) + ' · ' +
      dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
}
