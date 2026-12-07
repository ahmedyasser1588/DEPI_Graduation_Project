import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';
import { environment } from '../../../environments/environment';
import {
  UploadedDocument,
  FileUploadResponse,
  ProcessKnowledgeRequest,
  ProcessKnowledgeResponse,
  SearchResponse,
  RAGAnswerResponse,
  WebsiteCrawlRequest,
  WebsiteCrawlResponse,
  KnowledgeConnector,
  KnowledgeConnectorCreateRequest,
  StructuredDataset,
  StructuredQueryRequest,
  StructuredQueryResponse
} from '../../models';

@Injectable({
  providedIn: 'root'
})
export class KnowledgeService {
  private readonly dataUrl = `${environment.apiBaseUrl}/data`;
  private readonly nlpUrl = `${environment.apiBaseUrl}/nlp`;

  private documentsSignal = signal<UploadedDocument[]>([]);
  private connectorsSignal = signal<KnowledgeConnector[]>([]);
  private structuredDatasetsSignal = signal<StructuredDataset[]>([]);

  readonly documents = computed(() => this.documentsSignal());
  readonly connectors = computed(() => this.connectorsSignal());
  readonly structuredDatasets = computed(() => this.structuredDatasetsSignal());

  constructor(private http: HttpClient) {}

  getDocuments(workspaceId: string): Observable<UploadedDocument[]> {
    return this.http.get<UploadedDocument[]>(`${this.dataUrl}/documents/${workspaceId}`).pipe(
      tap(docs => {
        this.documentsSignal.set(Array.isArray(docs) ? docs : []);
      })
    );
  }

  uploadDocument(workspaceId: string, file: File): Observable<FileUploadResponse> {
    const formData = new FormData();
    formData.append('file', file);

    return this.http.post<FileUploadResponse>(`${this.dataUrl}/upload/${workspaceId}`, formData).pipe(
      tap(res => {
        const newDoc: UploadedDocument = {
          id: res.file_id,
          workspace_id: workspaceId,
          filename: res.filename,
          file_size_bytes: res.file_size_bytes,
          mime_type: file.type || 'application/octet-stream',
          chroma_collection_name: res.chroma_collection_name || `workspace_${workspaceId}`,
          chunks_count: res.chunks_count ?? 0,
          source_type: res.source_type || 'file_upload',
          created_at: new Date().toISOString()
        };
        this.documentsSignal.update(list => [newDoc, ...list.filter(d => d.id !== newDoc.id)]);
        if (res.source_type === 'structured_dataset') {
          this.getStructuredDatasets(workspaceId).subscribe({ error: () => {} });
        }
      })
    );
  }

  processDocuments(
    workspaceId: string,
    payload: ProcessKnowledgeRequest
  ): Observable<ProcessKnowledgeResponse> {
    return this.http
      .post<ProcessKnowledgeResponse>(`${this.dataUrl}/process/${workspaceId}`, payload)
      .pipe(
        tap(() => {
          this.getDocuments(workspaceId).subscribe({ error: () => {} });
        })
      );
  }

  deleteDocument(
    workspaceId: string,
    fileId: string
  ): Observable<{ message?: string; deleted_chunks?: number }> {
    return this.http
      .delete<{ message?: string; deleted_chunks?: number }>(
        `${this.dataUrl}/documents/${workspaceId}/${fileId}`
      )
      .pipe(
        tap(() => {
          this.documentsSignal.update(list => list.filter(d => d.id !== fileId));
          this.structuredDatasetsSignal.update(list => list.filter(ds => ds.id !== fileId));
        })
      );
  }

  crawlWebsite(
    workspaceId: string,
    payload: WebsiteCrawlRequest = {}
  ): Observable<WebsiteCrawlResponse> {
    return this.http
      .post<WebsiteCrawlResponse>(`${this.dataUrl}/crawl/${workspaceId}`, payload)
      .pipe(
        tap(() => {
          this.getDocuments(workspaceId).subscribe({ error: () => {} });
          this.getStructuredDatasets(workspaceId).subscribe({ error: () => {} });
        })
      );
  }

  getConnectors(workspaceId: string): Observable<KnowledgeConnector[]> {
    return this.http.get<KnowledgeConnector[]>(`${this.dataUrl}/connectors/${workspaceId}`).pipe(
      tap(items => {
        this.connectorsSignal.set(Array.isArray(items) ? items : []);
      })
    );
  }

  createConnector(
    workspaceId: string,
    payload: KnowledgeConnectorCreateRequest
  ): Observable<KnowledgeConnector> {
    return this.http
      .post<KnowledgeConnector>(`${this.dataUrl}/connectors/${workspaceId}`, payload)
      .pipe(
        tap(conn => {
          this.connectorsSignal.update(list => [conn, ...list.filter(c => c.id !== conn.id)]);
          if (payload.sync_immediately !== false && payload.provider !== 'webhook_feed') {
            this.getDocuments(workspaceId).subscribe({ error: () => {} });
            this.getStructuredDatasets(workspaceId).subscribe({ error: () => {} });
          }
        })
      );
  }

  syncConnector(workspaceId: string, connectorId: string): Observable<Record<string, any>> {
    return this.http
      .post<Record<string, any>>(`${this.dataUrl}/connectors/${workspaceId}/${connectorId}/sync`, {})
      .pipe(
        tap(() => {
          this.getConnectors(workspaceId).subscribe({ error: () => {} });
          this.getDocuments(workspaceId).subscribe({ error: () => {} });
          this.getStructuredDatasets(workspaceId).subscribe({ error: () => {} });
        })
      );
  }

  deleteConnector(
    workspaceId: string,
    connectorId: string
  ): Observable<{ message?: string; deleted_chunks?: number }> {
    return this.http
      .delete<{ message?: string; deleted_chunks?: number }>(
        `${this.dataUrl}/connectors/${workspaceId}/${connectorId}`
      )
      .pipe(
        tap(() => {
          this.connectorsSignal.update(list => list.filter(c => c.id !== connectorId));
          this.getDocuments(workspaceId).subscribe({ error: () => {} });
          this.getStructuredDatasets(workspaceId).subscribe({ error: () => {} });
        })
      );
  }

  getStructuredDatasets(workspaceId: string): Observable<StructuredDataset[]> {
    return this.http.get<StructuredDataset[]>(`${this.dataUrl}/structured/${workspaceId}`).pipe(
      tap(datasets => {
        this.structuredDatasetsSignal.set(Array.isArray(datasets) ? datasets : []);
      })
    );
  }

  queryStructuredDataset(
    workspaceId: string,
    payload: StructuredQueryRequest
  ): Observable<StructuredQueryResponse> {
    return this.http.post<StructuredQueryResponse>(
      `${this.dataUrl}/structured/${workspaceId}/query`,
      payload
    );
  }

  searchKnowledge(
    workspaceId: string,
    query: string,
    limit: number = 4,
    strategy: string = 'hybrid'
  ): Observable<SearchResponse> {
    return this.http.post<SearchResponse>(`${this.nlpUrl}/index/search/${workspaceId}`, {
      query,
      limit,
      strategy
    });
  }

  askRAGQuestion(
    workspaceId: string,
    question: string,
    limit: number = 4,
    strategy: string = 'hybrid'
  ): Observable<RAGAnswerResponse> {
    return this.http.post<RAGAnswerResponse>(`${this.nlpUrl}/index/answer/${workspaceId}`, {
      question,
      limit,
      strategy
    });
  }
}
