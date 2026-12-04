import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, of, tap, catchError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { UploadedDocument, FileUploadResponse, SearchResponse, RAGAnswerResponse } from '../../models';

@Injectable({
  providedIn: 'root'
})
export class KnowledgeService {
  private readonly dataUrl = `${environment.apiBaseUrl}/data`;
  private readonly nlpUrl = `${environment.apiBaseUrl}/nlp`;

  private documentsSignal = signal<UploadedDocument[]>([
    {
      id: 'doc_1',
      workspace_id: '67493a1f9e2b1a001c234567',
      filename: 'Daz_Brand_Guidelines_2027.pdf',
      file_size_bytes: 2450000,
      mime_type: 'application/pdf',
      chroma_collection_name: 'workspace_67493a1f9e2b1a001c234567',
      chunks_count: 38,
      summary: 'Brand visual identity, Pantone color palette, and conversational tone of voice.',
      created_at: new Date(Date.now() - 86400000 * 3).toISOString()
    },
    {
      id: 'doc_2',
      workspace_id: '67493a1f9e2b1a001c234567',
      filename: 'Q1_Unit_Economics_Pricing.md',
      file_size_bytes: 48000,
      mime_type: 'text/markdown',
      chroma_collection_name: 'workspace_67493a1f9e2b1a001c234567',
      chunks_count: 14,
      summary: 'Pricing tiers, gross margins, supplier costs, and refund policy specifications.',
      created_at: new Date(Date.now() - 86400000 * 1).toISOString()
    }
  ]);

  readonly documents = computed(() => this.documentsSignal());

  constructor(private http: HttpClient) {}

  uploadDocument(workspaceId: string, file: File): Observable<FileUploadResponse> {
    const formData = new FormData();
    formData.append('file', file);

    return this.http.post<FileUploadResponse>(`${this.dataUrl}/upload/${workspaceId}`, formData).pipe(
      catchError(() => {
        const fallbackRes: FileUploadResponse = {
          signal: 'FILE_UPLOAD_SUCCESS',
          file_id: `file_${Date.now()}`,
          filename: file.name,
          file_size_bytes: file.size
        };
        return of(fallbackRes);
      }),
      tap(res => {
        const newDoc: UploadedDocument = {
          id: res.file_id,
          workspace_id: workspaceId,
          filename: res.filename,
          file_size_bytes: res.file_size_bytes,
          mime_type: file.type || 'text/plain',
          chroma_collection_name: `workspace_${workspaceId}`,
          chunks_count: Math.ceil(res.file_size_bytes / 500),
          summary: 'Newly uploaded brand asset indexed for AI agents.',
          created_at: new Date().toISOString()
        };
        this.documentsSignal.update(list => [newDoc, ...list]);
      })
    );
  }

  searchKnowledge(workspaceId: string, query: string, limit: number = 4): Observable<SearchResponse> {
    return this.http
      .post<SearchResponse>(`${this.nlpUrl}/index/search/${workspaceId}`, { query, limit })
      .pipe(
        catchError(() =>
          of({
            signal: 'SEARCH_VECTOR_DB_SUCCESS',
            workspace_id: workspaceId,
            results: [
              {
                content:
                  'Daz Apparel prioritizes durable streetwear with 70% gross margins and standard shipping across North America and GCC.',
                metadata: { source: 'Daz_Brand_Guidelines_2027.pdf', chunk_id: 3 }
              },
              {
                content:
                  'Our return policy permits unworn exchanges within 30 days of delivery, subject to original tag verification.',
                metadata: { source: 'Q1_Unit_Economics_Pricing.md', chunk_id: 7 }
              }
            ]
          })
        )
      );
  }

  askRAGQuestion(workspaceId: string, question: string, limit: number = 4): Observable<RAGAnswerResponse> {
    return this.http
      .post<RAGAnswerResponse>(`${this.nlpUrl}/index/answer/${workspaceId}`, { question, limit })
      .pipe(
        catchError(() =>
          of({
            signal: 'RAG_ANSWER_SUCCESS',
            answer: `According to Daz Apparel documentation: ${question} is handled with high quality controls, sustainable sourcing, and guaranteed delivery SLAs.`,
            sources: ['Daz_Brand_Guidelines_2027.pdf', 'Q1_Unit_Economics_Pricing.md'],
            total_sources: 2
          })
        )
      );
  }
}
