export type DocumentSourceType =
  | 'file_upload'
  | 'website_crawl'
  | 'connector_sync'
  | 'structured_dataset';

export interface UploadedDocument {
  id: string;
  workspace_id: string;
  filename: string;
  file_size_bytes: number;
  mime_type?: string;
  chroma_collection_name?: string;
  chunks_count: number;
  summary?: string;
  source_type?: DocumentSourceType | string;
  external_id?: string | null;
  created_at?: string;
}

export interface FileUploadResponse {
  signal: string;
  file_id: string;
  filename: string;
  file_size_bytes: number;
  chunks_count?: number;
  chroma_collection_name?: string;
  source_type?: DocumentSourceType | string;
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

export interface WebsiteCrawlRequest {
  website_url?: string;
  max_pages?: number;
}

export interface WebsiteCrawlResponse {
  status: string;
  website_url: string;
  pages_crawled: number;
  pages_indexed: number;
  pages_skipped_unchanged: number;
  total_chunks: number;
  crawled_urls: string[];
  errors: string[];
}

export type ConnectorProvider =
  | 'notion'
  | 'google_drive'
  | 'google_sheets'
  | 'shopify'
  | 'web_url'
  | 'webhook_feed';

export interface KnowledgeConnector {
  id: string;
  workspace_id: string;
  provider: ConnectorProvider;
  name: string;
  source_url?: string | null;
  target_id?: string | null;
  sync_interval_minutes: number;
  enabled: boolean;
  last_synced_at?: string | null;
  last_sync_status: string;
  last_sync_error?: string | null;
  synced_items_count: number;
  created_at: string;
}

export interface KnowledgeConnectorCreateRequest {
  provider: ConnectorProvider;
  name: string;
  source_url?: string;
  target_id?: string;
  access_token?: string;
  webhook_secret?: string;
  sync_interval_minutes?: number;
  sync_immediately?: boolean;
}

export interface StructuredDataset {
  id: string;
  workspace_id: string;
  name: string;
  filename: string;
  columns: string[];
  numeric_columns: string[];
  row_count: number;
  summary_markdown: string;
  source_type?: string;
  created_at?: string;
}

export type StructuredQueryOperation =
  | 'list'
  | 'summary'
  | 'filter'
  | 'count'
  | 'sum'
  | 'avg'
  | 'min'
  | 'max'
  | 'group_sum'
  | 'group_count';

export interface StructuredQueryRequest {
  dataset_id?: string;
  dataset_name?: string;
  operation: StructuredQueryOperation;
  column?: string;
  filter_column?: string;
  filter_value?: string;
  group_by?: string;
  limit?: number;
}

export interface StructuredQueryResponse {
  status: string;
  message?: string;
  dataset_id?: string;
  filename?: string;
  operation?: string;
  column?: string;
  row_count?: number;
  filtered_row_count?: number;
  matched_rows?: number;
  count?: number;
  value?: number;
  columns?: string[];
  numeric_summary?: Record<string, { sum: number; avg: number; min: number; max: number }>;
  sample_rows?: Record<string, any>[];
  rows?: Record<string, any>[];
  groups?: Record<string, any>[];
  datasets?: Array<{
    dataset_id: string;
    filename: string;
    row_count: number;
    columns: string[];
    numeric_columns: string[];
  }>;
}
