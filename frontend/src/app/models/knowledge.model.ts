export interface UploadedDocument {
  id: string;
  workspace_id: string;
  filename: string;
  file_size_bytes: number;
  mime_type: string;
  chroma_collection_name: string;
  chunks_count: number;
  summary?: string;
  created_at?: string;
}

export interface FileUploadResponse {
  signal: string;
  file_id: string;
  filename: string;
  file_size_bytes: number;
}

export interface SearchResultItem {
  content: string;
  metadata: Record<string, any>;
}

export interface SearchResponse {
  signal: string;
  workspace_id: string;
  results: SearchResultItem[];
}

export interface RAGAnswerResponse {
  signal: string;
  answer: string;
  sources: string[];
  total_sources: number;
}
