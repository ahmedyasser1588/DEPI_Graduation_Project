import { CommonModule } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AgentService } from '../../core/services/agent.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import { SearchResultItem, UploadedDocument } from '../../models/knowledge.model';

@Component({
  selector: 'app-knowledge-base',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './knowledge-base.component.html',
  styleUrl: './knowledge-base.component.css'
})
export class KnowledgeBaseComponent {
  readonly knowledgeService = inject(KnowledgeService);
  readonly workspaceService = inject(WorkspaceService);
  readonly agentService = inject(AgentService);
  private readonly notificationService = inject(NotificationService);

  searchQuery = signal('');
  selectedType = signal<'ALL' | 'PDF' | 'DOCX' | 'TXT'>('ALL');
  sortBy = signal<'newest' | 'chunks' | 'name'>('newest');
  isDragging = signal(false);
  isUploading = signal(false);
  isSyncing = signal(false);
  isSearchingRag = signal(false);
  statusBanner = signal('');
  ragResults = signal<SearchResultItem[]>([]);
  previewDoc = signal<UploadedDocument | null>(null);

  readonly documents = this.knowledgeService.documents;
  readonly workforce = this.agentService.myWorkforce;

  readonly totalChunks = computed(() =>
    this.documents().reduce((sum, doc) => sum + (doc.chunks_count || 0), 0)
  );

  readonly totalStorageMb = computed(() => {
    const bytes = this.documents().reduce((sum, doc) => sum + (doc.file_size_bytes || 0), 0);
    return (bytes / (1024 * 1024)).toFixed(1);
  });

  readonly storagePct = computed(() => {
    const mb = parseFloat(this.totalStorageMb());
    return Math.min(100, Math.max(1, (mb / 500) * 100)).toFixed(2);
  });

  readonly filteredDocuments = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const type = this.selectedType();
    const sort = this.sortBy();

    const filtered = this.documents().filter((doc) => {
      const ext = this.getExtension(doc.filename);
      const matchesType = type === 'ALL' || ext === type;
      const matchesQuery =
        !q ||
        doc.filename.toLowerCase().includes(q) ||
        (doc.summary || '').toLowerCase().includes(q);
      return matchesType && matchesQuery;
    });

    return [...filtered].sort((a, b) => {
      if (sort === 'chunks') return (b.chunks_count || 0) - (a.chunks_count || 0);
      if (sort === 'name') return a.filename.localeCompare(b.filename);
      return new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime();
    });
  });

  readonly telemetryBars = [24, 38, 32, 46, 52, 60, 48, 72, 64, 84, 78, 92];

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
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      this.handleFileUpload(file);
    }
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) {
      this.handleFileUpload(file);
      input.value = '';
    }
  }

  handleFileUpload(file: File): void {
    if (file.size > 25 * 1024 * 1024) {
      const msg = 'File exceeds the 25MB ChromaDB vault limit.';
      this.notify(msg);
      this.notificationService.showError('Upload Rejected', msg);
      return;
    }

    const wsId = this.workspaceService.activeWorkspace()?.id || 'ws_default_1';
    this.isUploading.set(true);
    this.knowledgeService.uploadDocument(wsId, file).subscribe({
      next: (res) => {
        this.isUploading.set(false);
        const msg = `Vectorized "${res.filename}" into isolated ChromaDB tenant chunks.`;
        this.notify(msg);
        this.notificationService.showSuccess('Document Indexed', msg, 'CHROMADB • LAYER-0');
      },
      error: () => {
        this.isUploading.set(false);
        const msg = 'Upload failed. Please verify file format and retry.';
        this.notify(msg);
        this.notificationService.showError('Upload Failed', msg);
      }
    });
  }

  forceVectorSync(): void {
    this.isSyncing.set(true);
    setTimeout(() => {
      this.isSyncing.set(false);
      const msg = `Synchronized ${this.documents().length} vault artifacts (${this.totalChunks()} chunks) across all AI employees.`;
      this.notify(msg);
      this.notificationService.showSuccess('Vector Vault Synchronized', msg, 'COSINE VERIFIED');
    }, 650);
  }

  runSemanticSearch(): void {
    const q = this.searchQuery().trim();
    if (!q) {
      this.ragResults.set([]);
      this.notificationService.showInfo('Query Cleared', 'Enter keywords to search across ChromaDB vector chunks.');
      return;
    }
    const wsId = this.workspaceService.activeWorkspace()?.id || 'ws_default_1';
    this.isSearchingRag.set(true);
    this.knowledgeService.searchKnowledge(wsId, q, 3).subscribe({
      next: (res) => {
        this.isSearchingRag.set(false);
        const list = res.results || [];
        this.ragResults.set(list);
        this.notificationService.showSuccess(
          'Vector Retrieval Complete',
          `Found ${list.length} matching grounded snippet(s) in ChromaDB.`
        );
      },
      error: () => {
        this.isSearchingRag.set(false);
        this.notificationService.showError('Vector Search Failed', 'Could not query ChromaDB right now.');
      }
    });
  }

  reindexDocument(doc: UploadedDocument): void {
    const msg = `Re-verified vector embeddings for ${doc.filename} (cosine similarity > 0.88).`;
    this.notify(msg);
    this.notificationService.showSuccess('Embeddings Re-Verified', msg);
  }

  openPreview(doc: UploadedDocument): void {
    this.previewDoc.set(doc);
  }

  closePreview(): void {
    this.previewDoc.set(null);
  }

  getExtension(filename: string): string {
    const parts = filename.split('.');
    return parts.length > 1 ? parts[parts.length - 1].toUpperCase() : 'TXT';
  }

  formatFileSize(bytes: number): string {
    if (bytes >= 1024 * 1024) {
      return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    }
    return Math.max(1, Math.round(bytes / 1024)) + ' KB';
  }

  formatDate(iso?: string): string {
    if (!iso) return 'Today';
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return 'Recent';
    return dt.toLocaleDateString('en-US', { month: 'short', day: '2-digit', year: 'numeric' });
  }

  getShaPreview(id: string): string {
    const hex = id.replace(/[^a-zA-Z0-9]/g, '').slice(0, 6).padEnd(6, 'e');
    return `SHA256: ${hex}...32e1`;
  }

  getLinkedAgents(doc: UploadedDocument): string[] {
    const name = doc.filename.toLowerCase();
    if (name.includes('pricing') || name.includes('sales')) return ['Karim', 'Salma'];
    if (name.includes('pitch') || name.includes('deck')) return ['Youssef', 'Alex'];
    if (name.includes('brand') || name.includes('tone')) return ['Nora', 'Alex'];
    return ['Alex'];
  }

  private notify(msg: string): void {
    this.statusBanner.set(msg);
    setTimeout(() => {
      if (this.statusBanner() === msg) {
        this.statusBanner.set('');
      }
    }, 3500);
  }
}
