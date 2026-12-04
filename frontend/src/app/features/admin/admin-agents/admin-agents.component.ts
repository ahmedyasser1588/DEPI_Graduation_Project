import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, RouterModule } from '@angular/router';
import { AdminService, AgentRagFile, AgentUsageMetrics } from '../../../core/services/admin.service';
import { AgentService } from '../../../core/services/agent.service';
import { AuthService } from '../../../core/services/auth.service';
import { NotificationService } from '../../../core/services/notification.service';
import { AgentCatalogItem } from '../../../models';

@Component({
  selector: 'app-admin-agents',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './admin-agents.component.html',
  styleUrl: './admin-agents.component.css'
})
export class AdminAgentsComponent implements OnInit {
  readonly adminService = inject(AdminService);
  readonly agentService = inject(AgentService);
  private readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);
  private readonly route = inject(ActivatedRoute);

  readonly catalog = this.agentService.catalog;
  readonly selectedCatalogId = signal<string>('cat_alex_01');
  readonly isDragging = signal<boolean>(false);

  readonly selectedAgent = computed<AgentCatalogItem>(() => {
    const id = this.selectedCatalogId();
    return this.catalog().find(a => a.id === id) || this.catalog()[0];
  });

  readonly selectedAgentRagFiles = computed<AgentRagFile[]>(() => {
    const id = this.selectedAgent()?.id;
    return id ? this.adminService.getRagFilesForAgent(id) : [];
  });

  readonly selectedAgentUsage = computed<AgentUsageMetrics>(() => {
    const id = this.selectedAgent()?.id;
    return id
      ? this.adminService.getUsageForAgent(id)
      : { catalogId: '', usedByEmails: [], hiredByEmails: [], totalInteractions: 0 };
  });

  readonly totalAgentsEnabled = computed(
    () => this.catalog().filter(a => this.adminService.isAgentEnabled(a.id)).length
  );

  ngOnInit(): void {
    const queryAgent = this.route.snapshot.queryParamMap.get('agent');
    if (queryAgent && this.catalog().some(a => a.id === queryAgent)) {
      this.selectedCatalogId.set(queryAgent);
    }
  }

  selectAgent(agent: AgentCatalogItem): void {
    this.selectedCatalogId.set(agent.id);
  }

  isEnabled(catalogId: string): boolean {
    return this.adminService.isAgentEnabled(catalogId);
  }

  getRagCount(catalogId: string): number {
    return this.adminService.getRagFilesForAgent(catalogId).length;
  }

  getRagChunks(catalogId: string): number {
    return this.adminService.getRagFilesForAgent(catalogId).reduce((sum, f) => sum + f.chunksCount, 0);
  }

  getUsage(catalogId: string): AgentUsageMetrics {
    return this.adminService.getUsageForAgent(catalogId);
  }

  toggleAgentStatus(agent: AgentCatalogItem, event?: Event): void {
    event?.stopPropagation();
    const actor = this.authService.currentUser()?.email || 'admin';
    const nextEnabled = this.adminService.toggleAgentEnabled(agent.id, agent.name, actor);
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
    const files = event.dataTransfer?.files;
    if (files?.length) {
      this.processFiles(this.selectedAgent(), files);
    }
  }

  onFilesSelectedForAgent(agent: AgentCatalogItem, event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files?.length) {
      this.selectedCatalogId.set(agent.id);
      this.processFiles(agent, input.files);
      input.value = '';
    }
  }

  private processFiles(agent: AgentCatalogItem, files: FileList): void {
    const maxBytes = 25 * 1024 * 1024;
    const actor = this.authService.currentUser()?.email || 'admin';
    let uploadedCount = 0;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      if (!/\.(pdf|docx|txt|csv)$/i.test(file.name)) {
        this.notificationService.showError(
          'Unsupported RAG File',
          `"${file.name}" is not supported. Upload PDF, DOCX, TXT, or CSV.`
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
      this.adminService.uploadRagFileForAgent(agent.id, agent.name, file, actor);
      uploadedCount++;
    }

    if (uploadedCount > 0) {
      this.notificationService.showSuccess(
        `RAG Knowledge Updated for ${agent.name}`,
        `Uploaded and indexed ${uploadedCount} file(s) into ${agent.name}'s isolated vector store.`,
        `AGENT • ${agent.name.toUpperCase()}`
      );
    }
  }

  removeRagFile(file: AgentRagFile): void {
    const actor = this.authService.currentUser()?.email || 'admin';
    const removed = this.adminService.removeAgentRagFile(file.id, actor);
    if (removed) {
      this.notificationService.showInfo(
        'RAG File Removed',
        `Removed "${removed.filename}" from ${this.selectedAgent().name}'s knowledge base.`
      );
    }
  }

  formatFileSize(bytes: number): string {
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
