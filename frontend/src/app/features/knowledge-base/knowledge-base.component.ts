import { CommonModule } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AgentService } from '../../core/services/agent.service';
import { AuthService } from '../../core/services/auth.service';
import { KnowledgeService } from '../../core/services/knowledge.service';
import { NotificationService } from '../../core/services/notification.service';
import { WorkspaceService } from '../../core/services/workspace.service';
import {
  ConnectorProvider,
  KnowledgeConnector,
  RAGAnswerResponse,
  SearchResultItem,
  StructuredDataset,
  StructuredQueryOperation,
  StructuredQueryResponse,
  UploadedDocument,
  WebsiteCrawlResponse
} from '../../models/knowledge.model';
import { formatLocalDate, formatLocalDateTime, parseUtcDate } from '../../shared/helper/date-utils';
import { MarkdownPipe } from '../../shared/pipes/markdown.pipe';
import { environment } from '../../../environments/environment';

export type KnowledgeTab = 'documents' | 'connectors' | 'tables';
export type DocumentTypeFilter = 'ALL' | 'PDF' | 'DOCX' | 'TXT' | 'MD' | 'CSV' | 'XLSX' | 'XLS';
export type SourceTypeFilter = 'ALL' | 'file_upload' | 'website_crawl' | 'connector_sync' | 'structured_dataset';

@Component({
  selector: 'app-knowledge-base',
  standalone: true,
  imports: [CommonModule, FormsModule, MarkdownPipe],
  templateUrl: './knowledge-base.component.html',
  styleUrl: './knowledge-base.component.css'
})
export class KnowledgeBaseComponent {
  readonly knowledgeService = inject(KnowledgeService);
  readonly workspaceService = inject(WorkspaceService);
  readonly agentService = inject(AgentService);
  private readonly authService = inject(AuthService);
  private readonly notificationService = inject(NotificationService);

  readonly activeTab = signal<KnowledgeTab>('documents');

  searchQuery = signal('');
  selectedType = signal<DocumentTypeFilter>('ALL');
  selectedSource = signal<SourceTypeFilter>('ALL');
  sortBy = signal<'newest' | 'chunks' | 'name'>('newest');
  isDragging = signal(false);
  isUploading = signal(false);
  isSyncing = signal(false);
  isSearchingRag = signal(false);
  statusBanner = signal('');
  ragResults = signal<SearchResultItem[]>([]);
  ragAnswer = signal<RAGAnswerResponse | null>(null);
  previewDoc = signal<UploadedDocument | null>(null);

  // Website Crawl state
  crawlUrlInput = signal('');
  crawlUrlTouched = signal(false);
  crawlMaxPages = signal(6);
  isCrawlingWebsite = signal(false);
  lastCrawlResult = signal<WebsiteCrawlResponse | null>(null);

  // Live Connectors & Modals state
  showConnectModal = signal(false);
  showCrawlModal = signal(false);
  createdWebhookConnector = signal<KnowledgeConnector | null>(null);
  isCreatingConnector = signal(false);
  syncingConnectorId = signal<string | null>(null);
  deletingConnectorId = signal<string | null>(null);
  connectorProvider = signal<ConnectorProvider>('notion');
  connectorName = signal('');
  connectorSourceUrl = signal('');
  connectorTargetId = signal('');
  connectorAccessToken = signal('');
  connectorWebhookSecret = signal('');
  connectorInterval = signal(60);
  connectorSyncImmediately = signal(true);

  // Structured Tables state
  selectedDatasetId = signal<string>('');
  queryOperation = signal<StructuredQueryOperation>('summary');
  queryColumn = signal<string>('');
  queryFilterColumn = signal<string>('');
  queryFilterValue = signal<string>('');
  queryGroupBy = signal<string>('');
  queryLimit = signal<number>(20);
  isQueryingDataset = signal(false);
  queryResult = signal<StructuredQueryResponse | null>(null);

  readonly documents = this.knowledgeService.documents;
  readonly connectors = this.knowledgeService.connectors;
  readonly structuredDatasets = this.knowledgeService.structuredDatasets;
  readonly workforce = this.agentService.myWorkforce;

  readonly typeFilters: DocumentTypeFilter[] = ['ALL', 'PDF', 'DOCX', 'TXT', 'MD', 'CSV', 'XLSX', 'XLS'];

  readonly providerOptions: Array<{
    id: ConnectorProvider;
    label: string;
    urlPlaceholder: string;
    idLabel: string;
    idPlaceholder: string;
    hint: string;
  }> = [
    {
      id: 'notion',
      label: 'Notion Workspace',
      urlPlaceholder: 'https://www.notion.so/...',
      idLabel: 'Notion Page / Database ID (Optional)',
      idPlaceholder: 'Optional Notion page or database ID',
      hint: 'Uses your connected Notion OAuth token automatically, or provide an internal integration token for private pages.'
    },
    {
      id: 'google_drive',
      label: 'Google Drive',
      urlPlaceholder: 'https://drive.google.com/drive/folders/...',
      idLabel: 'Drive Folder / File ID (Optional)',
      idPlaceholder: 'Optional Drive folder or file ID',
      hint: 'Syncs Docs, PDFs, and text files from a Drive folder or shared file URL.'
    },
    {
      id: 'google_sheets',
      label: 'Google Sheets (Tabular)',
      urlPlaceholder: 'https://docs.google.com/spreadsheets/d/...',
      idLabel: 'Spreadsheet ID (Optional)',
      idPlaceholder: 'Optional Spreadsheet ID',
      hint: 'Imports sheets into both ChromaDB vectors and Structured Tables for exact math & filtering.'
    },
    {
      id: 'shopify',
      label: 'Shopify Store',
      urlPlaceholder: 'https://your-store.myshopify.com',
      idLabel: 'Collection Handle (Optional)',
      idPlaceholder: 'Optional collection or store handle',
      hint: 'Syncs products, SKUs, pricing, and store policies into your workspace knowledge base.'
    },
    {
      id: 'web_url',
      label: 'Recurring Web URL',
      urlPlaceholder: 'https://docs.example.com',
      idLabel: 'Section Slug (Optional)',
      idPlaceholder: 'Optional section slug',
      hint: 'Periodically re-crawls documentation, pricing, or FAQ URLs on your configured interval.'
    },
    {
      id: 'webhook_feed',
      label: 'Webhook Feed (Push)',
      urlPlaceholder: 'https://app.example.com/webhooks',
      idLabel: 'External Stream ID (Optional)',
      idPlaceholder: 'Optional external stream ID',
      hint: 'Creates a push endpoint (/data/webhooks/{id}) that accepts real-time JSON events via X-Webhook-Secret.'
    }
  ];

  readonly queryOperations: Array<{ id: StructuredQueryOperation; label: string }> = [
    { id: 'summary', label: 'Summary & Numeric Stats' },
    { id: 'filter', label: 'Filter Rows' },
    { id: 'count', label: 'Count Rows' },
    { id: 'sum', label: 'Sum Column' },
    { id: 'avg', label: 'Average Column' },
    { id: 'min', label: 'Min Value' },
    { id: 'max', label: 'Max Value' },
    { id: 'group_sum', label: 'Group By Sum' },
    { id: 'group_count', label: 'Group By Count' }
  ];

  readonly activeProviderMeta = computed(
    () => this.providerOptions.find(p => p.id === this.connectorProvider()) || this.providerOptions[0]
  );

  readonly selectedDataset = computed<StructuredDataset | null>(() => {
    const list = this.structuredDatasets();
    if (!list.length) return null;
    const chosen = this.selectedDatasetId();
    return list.find(d => d.id === chosen) || list[0];
  });

  readonly workspaceRegisteredWebsite = computed(
    () => this.workspaceService.activeWorkspace()?.website_url || ''
  );

  constructor() {
    effect(
      () => {
        const ws = this.workspaceService.activeWorkspace();
        const wsId = ws?.id || this.authService.currentUser()?.current_active_workspace_id || '';
        if (this.authService.isAuthenticated()) {
          if (!ws?.id && typeof this.workspaceService.loadWorkspaces === 'function') {
            this.workspaceService.loadWorkspaces().subscribe({ error: () => {} });
          }
          if (wsId) {
            this.knowledgeService.getDocuments(wsId).subscribe({ error: () => {} });
            this.knowledgeService.getConnectors(wsId).subscribe({ error: () => {} });
            this.knowledgeService.getStructuredDatasets(wsId).subscribe({ error: () => {} });
          }
        }
        if (ws?.website_url && !this.crawlUrlTouched()) {
          this.crawlUrlInput.set(ws.website_url);
        }
      },
      { allowSignalWrites: true }
    );
  }

  private get activeWsId(): string {
    return (
      this.workspaceService.activeWorkspace()?.id ||
      this.authService.currentUser()?.current_active_workspace_id ||
      ''
    );
  }

  readonly totalChunks = computed(() =>
    this.documents().reduce((sum, doc) => sum + (doc.chunks_count || 0), 0)
  );

  readonly totalStorageMb = computed(() => {
    const bytes = this.documents().reduce((sum, doc) => sum + (doc.file_size_bytes || 0), 0);
    return (bytes / (1024 * 1024)).toFixed(2);
  });

  readonly storagePct = computed(() => {
    const mb = parseFloat(this.totalStorageMb());
    return Math.min(100, Math.max(1, (mb / 500) * 100)).toFixed(2);
  });

  readonly filteredDocuments = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const type = this.selectedType();
    const source = this.selectedSource();
    const sort = this.sortBy();

    const filtered = this.documents().filter((doc) => {
      const ext = this.getExtension(doc.filename);
      const docSource = doc.source_type || 'file_upload';
      const matchesType = type === 'ALL' || ext === type;
      const matchesSource = source === 'ALL' || docSource === source;
      const matchesQuery =
        !q ||
        doc.filename.toLowerCase().includes(q) ||
        (doc.summary || '').toLowerCase().includes(q) ||
        (doc.external_id || '').toLowerCase().includes(q);
      return matchesType && matchesSource && matchesQuery;
    });

    return [...filtered].sort((a, b) => {
      if (sort === 'chunks') return (b.chunks_count || 0) - (a.chunks_count || 0);
      if (sort === 'name') return a.filename.localeCompare(b.filename);
      return (parseUtcDate(b.created_at)?.getTime() ?? 0) - (parseUtcDate(a.created_at)?.getTime() ?? 0);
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

    const wsId = this.activeWsId;
    if (!wsId) {
      this.notificationService.showError('Workspace Missing', 'Select an active workspace before uploading.');
      return;
    }

    this.isUploading.set(true);
    this.knowledgeService.uploadDocument(wsId, file).subscribe({
      next: (res) => {
        this.isUploading.set(false);
        this.knowledgeService.getDocuments(wsId).subscribe({ error: () => {} });
        if (res.source_type === 'structured_dataset') {
          this.knowledgeService.getStructuredDatasets(wsId).subscribe({ error: () => {} });
        }
        const msg =
          res.source_type === 'structured_dataset'
            ? `Uploaded tabular dataset "${res.filename}" into Structured Tables & schema index.`
            : `Vectorized "${res.filename}" into isolated ChromaDB tenant chunks.`;
        this.notify(msg);
        this.notificationService.showSuccess('Document Indexed', msg, 'CHROMADB • LAYER-0');
      },
      error: (err) => {
        this.isUploading.set(false);
        const msg = err?.error?.detail || 'Upload failed. Please verify file format and retry.';
        this.notify(msg);
        this.notificationService.showError('Upload Failed', msg);
      }
    });
  }

  forceVectorSync(): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.isSyncing.set(true);
    this.knowledgeService
      .processDocuments(wsId, {
        chunk_size: 800,
        overlap_size: 120,
        do_reset: 0
      })
      .subscribe({
        next: (res) => {
          this.isSyncing.set(false);
          const msg = `Processed ${res.processed_files} file(s) (${res.total_chunks} chunks) across ChromaDB.`;
          this.notify(msg);
          this.notificationService.showSuccess('Vector Vault Synchronized', msg, 'COSINE VERIFIED');
        },
        error: (err) => {
          this.isSyncing.set(false);
          this.notificationService.showError('Sync Failed', err?.error?.detail || 'Could not reprocess documents.');
        }
      });
  }

  onCrawlUrlChange(value: string): void {
    this.crawlUrlTouched.set(true);
    this.crawlUrlInput.set(value);
  }

  syncWorkspaceWebsite(): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    const rawCustom = this.crawlUrlInput().trim();
    const customUrl = rawCustom
      ? (/^https?:\/\//i.test(rawCustom) ? rawCustom : `https://${rawCustom}`)
      : '';
    const targetUrl = customUrl || this.workspaceRegisteredWebsite().trim();
    if (!targetUrl) {
      this.notificationService.showError(
        'Website URL Required',
        'Enter a website URL or configure website_url in Workspace Settings.'
      );
      return;
    }

    this.isCrawlingWebsite.set(true);
    this.knowledgeService
      .crawlWebsite(wsId, {
        ...(customUrl ? { website_url: customUrl } : {}),
        max_pages: Math.min(20, Math.max(1, Number(this.crawlMaxPages()) || 6))
      })
      .subscribe({
        next: (res) => {
          this.isCrawlingWebsite.set(false);
          this.lastCrawlResult.set(res);
          const msg = `Crawled ${res.pages_crawled} page(s) (${res.pages_indexed} newly indexed, ${res.total_chunks} chunks) from ${res.website_url}.`;
          this.notify(msg);
          this.notificationService.showSuccess('Website Synced to Vault', msg, 'WEB CRAWL');
        },
        error: (err) => {
          this.isCrawlingWebsite.set(false);
          this.notificationService.showError(
            'Website Sync Failed',
            err?.error?.detail || 'Could not crawl the specified website URL.'
          );
        }
      });
  }

  openConnectModal(provider?: ConnectorProvider): void {
    if (provider) {
      this.connectorProvider.set(provider);
    }
    this.createdWebhookConnector.set(null);
    this.showConnectModal.set(true);
  }

  closeConnectModal(): void {
    this.showConnectModal.set(false);
    this.createdWebhookConnector.set(null);
  }

  openCrawlModal(): void {
    this.showCrawlModal.set(true);
  }

  closeCrawlModal(): void {
    this.showCrawlModal.set(false);
  }

  getWebhookEndpointUrl(connectorId: string): string {
    const base = environment.apiBaseUrl || '/api/v1';
    if (/^https?:\/\//i.test(base)) {
      return `${base.replace(/\/$/, '')}/data/webhooks/${connectorId}`;
    }
    const origin = typeof window !== 'undefined' && window.location?.origin ? window.location.origin : '';
    return `${origin}${base.startsWith('/') ? '' : '/'}${base.replace(/\/$/, '')}/data/webhooks/${connectorId}`;
  }

  copyWebhookUrl(connectorId: string): void {
    const url = this.getWebhookEndpointUrl(connectorId);
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      navigator.clipboard
        .writeText(url)
        .then(() => {
          this.notificationService.showSuccess('Copied', 'Webhook push endpoint copied to clipboard.');
        })
        .catch(() => {
          this.notificationService.showInfo('Webhook Endpoint', url);
        });
      return;
    }
    this.notificationService.showInfo('Webhook Endpoint', url);
  }

  createConnector(): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    const name = this.connectorName().trim();
    if (name.length < 2) {
      this.notificationService.showError('Validation Error', 'Connector name must be at least 2 characters.');
      return;
    }

    const provider = this.connectorProvider();
    this.isCreatingConnector.set(true);

    this.knowledgeService
      .createConnector(wsId, {
        provider,
        name,
        ...(this.connectorSourceUrl().trim() ? { source_url: this.connectorSourceUrl().trim() } : {}),
        ...(this.connectorTargetId().trim() ? { target_id: this.connectorTargetId().trim() } : {}),
        ...(this.connectorAccessToken().trim() ? { access_token: this.connectorAccessToken().trim() } : {}),
        ...(this.connectorWebhookSecret().trim() ? { webhook_secret: this.connectorWebhookSecret().trim() } : {}),
        sync_interval_minutes: Math.max(5, Number(this.connectorInterval()) || 60),
        sync_immediately: provider === 'webhook_feed' ? false : this.connectorSyncImmediately()
      })
      .subscribe({
        next: (conn) => {
          this.isCreatingConnector.set(false);
          this.connectorName.set('');
          this.connectorSourceUrl.set('');
          this.connectorTargetId.set('');
          this.connectorAccessToken.set('');
          this.connectorWebhookSecret.set('');
          this.activeTab.set('connectors');
          if (conn.provider === 'webhook_feed') {
            this.createdWebhookConnector.set(conn);
          } else if (this.showConnectModal()) {
            this.showConnectModal.set(false);
          }
          const msg = `Connected "${conn.name}" (${conn.provider}).`;
          this.notify(msg);
          this.notificationService.showSuccess('Connector Saved', msg, 'LIVE CONNECTOR');
        },
        error: (err) => {
          this.isCreatingConnector.set(false);
          this.notificationService.showError(
            'Connector Failed',
            err?.error?.detail || 'Could not create knowledge connector.'
          );
        }
      });
  }

  syncConnectorNow(conn: KnowledgeConnector): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.syncingConnectorId.set(conn.id);
    this.knowledgeService.syncConnector(wsId, conn.id).subscribe({
      next: (res) => {
        this.syncingConnectorId.set(null);
        const parts: string[] = [];
        if (typeof res?.['added_or_updated'] === 'number') parts.push(`${res['added_or_updated']} updated`);
        if (typeof res?.['skipped_unchanged'] === 'number') parts.push(`${res['skipped_unchanged']} unchanged`);
        if (typeof res?.['deleted'] === 'number' && res['deleted'] > 0) parts.push(`${res['deleted']} removed`);
        if (typeof res?.['total_chunks_indexed'] === 'number') {
          parts.push(`${res['total_chunks_indexed']} chunks indexed`);
        }
        const detail = parts.length ? ` (${parts.join(', ')})` : '';
        const msg = `Synced "${conn.name}"${detail}.`;
        this.notify(msg);
        this.notificationService.showSuccess('Connector Synced', msg);
      },
      error: (err) => {
        this.syncingConnectorId.set(null);
        this.notificationService.showError(
          'Sync Failed',
          err?.error?.detail || `Could not sync connector "${conn.name}".`
        );
      }
    });
  }

  removeConnector(conn: KnowledgeConnector): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.deletingConnectorId.set(conn.id);
    this.knowledgeService.deleteConnector(wsId, conn.id).subscribe({
      next: (res) => {
        this.deletingConnectorId.set(null);
        const msg = res?.message || `Disconnected "${conn.name}" and purged synced chunks.`;
        this.notify(msg);
        this.notificationService.showInfo('Connector Removed', msg);
      },
      error: (err) => {
        this.deletingConnectorId.set(null);
        this.notificationService.showError(
          'Delete Failed',
          err?.error?.detail || `Could not remove connector "${conn.name}".`
        );
      }
    });
  }

  selectDatasetForQuery(ds: StructuredDataset): void {
    this.selectedDatasetId.set(ds.id);
    this.queryColumn.set(ds.numeric_columns?.[0] || ds.columns?.[0] || '');
    this.queryFilterColumn.set('');
    this.queryFilterValue.set('');
    this.queryGroupBy.set(ds.columns?.[0] || '');
    this.runDatasetQuery();
  }

  runDatasetQuery(): void {
    const wsId = this.activeWsId;
    const ds = this.selectedDataset();
    if (!wsId || !ds) return;

    const op = this.queryOperation();
    this.isQueryingDataset.set(true);
    this.knowledgeService
      .queryStructuredDataset(wsId, {
        dataset_id: ds.id,
        operation: op,
        ...(this.queryColumn().trim() ? { column: this.queryColumn().trim() } : {}),
        ...(this.queryFilterColumn().trim() && this.queryFilterValue().trim()
          ? {
              filter_column: this.queryFilterColumn().trim(),
              filter_value: this.queryFilterValue().trim()
            }
          : {}),
        ...(this.queryGroupBy().trim() && (op === 'group_sum' || op === 'group_count')
          ? { group_by: this.queryGroupBy().trim() }
          : {}),
        limit: Math.min(100, Math.max(1, Number(this.queryLimit()) || 20))
      })
      .subscribe({
        next: (res) => {
          this.isQueryingDataset.set(false);
          this.queryResult.set(res);
        },
        error: (err) => {
          this.isQueryingDataset.set(false);
          this.notificationService.showError(
            'Dataset Query Failed',
            err?.error?.detail || 'Could not query structured dataset.'
          );
        }
      });
  }

  runSemanticSearch(): void {
    const q = this.searchQuery().trim();
    if (!q) {
      this.ragResults.set([]);
      this.ragAnswer.set(null);
      this.notificationService.showInfo('Query Cleared', 'Enter keywords to search across ChromaDB vector chunks.');
      return;
    }
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.isSearchingRag.set(true);
    this.knowledgeService.searchKnowledge(wsId, q, 4, 'hybrid').subscribe({
      next: (res) => {
        this.isSearchingRag.set(false);
        const list = res.results || [];
        this.ragResults.set(list);
        this.notificationService.showSuccess(
          'Vector Retrieval Complete',
          `Found ${list.length} matching grounded snippet(s) in ChromaDB.`
        );
      },
      error: (err) => {
        this.isSearchingRag.set(false);
        this.notificationService.showError('Vector Search Failed', err?.error?.detail || 'Could not query ChromaDB right now.');
      }
    });
  }

  askKnowledgeQuestion(): void {
    const q = this.searchQuery().trim();
    const wsId = this.activeWsId;
    if (!q || !wsId) return;

    this.isSearchingRag.set(true);
    this.knowledgeService.askRAGQuestion(wsId, q, 4, 'hybrid').subscribe({
      next: (res) => {
        this.isSearchingRag.set(false);
        this.ragAnswer.set(res);
      },
      error: (err) => {
        this.isSearchingRag.set(false);
        this.notificationService.showError('RAG Answer Failed', err?.error?.detail || 'Could not synthesize answer.');
      }
    });
  }

  reindexDocument(doc: UploadedDocument): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.knowledgeService
      .processDocuments(wsId, {
        file_id: doc.id,
        chunk_size: 800,
        overlap_size: 120,
        do_reset: 0
      })
      .subscribe({
        next: (res) => {
          const msg = `Re-indexed ${doc.filename} (${res.total_chunks} chunks verified).`;
          this.notify(msg);
          this.notificationService.showSuccess('Embeddings Re-Indexed', msg);
        },
        error: (err) => {
          this.notificationService.showError('Re-Index Failed', err?.error?.detail || 'Could not re-process document.');
        }
      });
  }

  deleteDocument(doc: UploadedDocument): void {
    const wsId = this.activeWsId;
    if (!wsId) return;

    this.knowledgeService.deleteDocument(wsId, doc.id).subscribe({
      next: () => {
        if (this.previewDoc()?.id === doc.id) {
          this.previewDoc.set(null);
        }
        const msg = `Deleted "${doc.filename}" and removed its vector chunks.`;
        this.notify(msg);
        this.notificationService.showInfo('Document Deleted', msg);
      },
      error: (err) => {
        this.notificationService.showError('Delete Failed', err?.error?.detail || 'Could not delete document.');
      }
    });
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

  getSourceBadge(sourceType?: string): { label: string; classes: string } {
    switch (sourceType) {
      case 'website_crawl':
        return {
          label: 'Website Crawl',
          classes: 'bg-sky-50 border-sky-200 text-sky-700'
        };
      case 'connector_sync':
        return {
          label: 'Connector Sync',
          classes: 'bg-emerald-50 border-emerald-200 text-emerald-700'
        };
      case 'structured_dataset':
        return {
          label: 'Structured Table',
          classes: 'bg-amber-50 border-amber-200 text-amber-800'
        };
      default:
        return {
          label: 'Uploaded File',
          classes: 'bg-indigo-50 border-indigo-200 text-indigo-700'
        };
    }
  }

  isHttpUrl(value?: string | null): boolean {
    return !!value && /^https?:\/\//i.test(value.trim());
  }

  getProviderLabel(provider: ConnectorProvider): string {
    return this.providerOptions.find(p => p.id === provider)?.label || provider.replace('_', ' ');
  }

  getConnectorStatusClass(status: string): string {
    const s = (status || '').toLowerCase();
    if (s === 'synced' || s === 'ok' || s === 'success') {
      return 'bg-emerald-50 border-emerald-200 text-emerald-700';
    }
    if (s === 'error' || s === 'failed') {
      return 'bg-rose-50 border-rose-200 text-rose-700';
    }
    return 'bg-amber-50 border-amber-200 text-amber-800';
  }

  getResultRows(res: StructuredQueryResponse): Record<string, any>[] {
    return res.rows || res.sample_rows || res.groups || [];
  }

  getRowColumns(rows: Record<string, any>[]): string[] {
    if (!rows.length) return [];
    return Object.keys(rows[0]);
  }

  getSummaryEntries(
    summary?: Record<string, { sum: number; avg: number; min: number; max: number }>
  ): Array<{ column: string; sum: number; avg: number; min: number; max: number }> {
    if (!summary) return [];
    return Object.entries(summary).map(([column, stats]) => ({
      column,
      ...stats
    }));
  }

  formatFileSize(bytes: number): string {
    if (bytes >= 1024 * 1024) {
      return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    }
    return Math.max(1, Math.round(bytes / 1024)) + ' KB';
  }

  formatDate(iso?: string): string {
    return formatLocalDate(iso, 'Today');
  }

  formatDateTime(iso?: string | null): string {
    return formatLocalDateTime(iso, 'Never synced');
  }

  getShaPreview(id: string): string {
    const hex = id.replace(/[^a-zA-Z0-9]/g, '').slice(0, 8);
    return `ID: ${hex}`;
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
    }, 4500);
  }
}
