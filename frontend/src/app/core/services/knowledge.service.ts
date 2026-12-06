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
  RAGAnswerResponse
} from '../../models';

@Injectable({
  providedIn: 'root'
})
export class KnowledgeService {
  private readonly dataUrl = `${environment.apiBaseUrl}/data`;
  private readonly nlpUrl = `${environment.apiBaseUrl}/nlp`;

  private documentsSignal = signal<UploadedDocument[]>([]);
  readonly documents = computed(() => this.documentsSignal());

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
          created_at: new Date().toISOString()
        };
        this.documentsSignal.update(list => [newDoc, ...list.filter(d => d.id !== newDoc.id)]);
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
        })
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
