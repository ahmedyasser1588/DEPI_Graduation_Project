export interface UploadedDocument {
  id: string;
  workspace_id: string;
  filename: string;
  file_size_bytes: number;
  mime_type?: string;
  chroma_collection_name?: string;
  chunks_count: number;
  summary?: string;
  created_at?: string;
}

export interface FileUploadResponse {
  signal: string;
  file_id: string;
  filename: string;
  file_size_bytes: number;
  chunks_count?: number;
  chroma_collection_name?: string;
}

export interface ProcessKnowledgeRequest {
  file_id?: string;
  chunk_size: number;
  overlap_size: number;
  do_reset: number;
}

export interface ProcessKnowledgeResponse {
  signal: string;
  processed_files: number;
  total_chunks: number;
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
