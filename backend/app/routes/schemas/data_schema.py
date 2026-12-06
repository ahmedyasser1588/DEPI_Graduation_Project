from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ProcessRequest(BaseModel):
    file_id: Optional[str] = Field(default=None, description="Specific file ID to reprocess or None for all")
    chunk_size: int = Field(default=500, ge=100, le=4000, description="Character chunk size")
    overlap_size: int = Field(default=50, ge=0, le=500, description="Overlap between consecutive chunks")
    do_reset: bool = Field(default=False, description="Reset previous chunks before processing")


class FileUploadResponse(BaseModel):
    signal: str
    file_id: str
    filename: str
    file_size_bytes: int
    chunks_count: int = 0
    chroma_collection_name: str
    source_type: str = "file_upload"


class DocumentMetadataResponse(BaseModel):
    id: str
    workspace_id: str
    filename: str
    file_size_bytes: int
    mime_type: str
    chroma_collection_name: str
    chunks_count: int
    summary: Optional[str] = None
    source_type: str = "file_upload"
    external_id: Optional[str] = None
    created_at: datetime


class ProcessResponse(BaseModel):
    signal: str
    processed_files: int
    total_chunks: int


class WebsiteCrawlRequest(BaseModel):
    website_url: Optional[str] = Field(default=None, description="Override URL; defaults to Workspace.website_url")
    max_pages: int = Field(default=6, ge=1, le=20)


class WebsiteCrawlResponse(BaseModel):
    status: str
    website_url: str
    pages_crawled: int
    pages_indexed: int
    pages_skipped_unchanged: int
    total_chunks: int
    crawled_urls: List[str] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)


class StructuredDatasetResponse(BaseModel):
    id: str
    workspace_id: str
    name: str
    filename: str
    columns: List[str] = Field(default_factory=list)
    numeric_columns: List[str] = Field(default_factory=list)
    row_count: int
    summary_markdown: str
    source_type: str = "file_upload"
    created_at: datetime


class StructuredQueryRequest(BaseModel):
    dataset_id: Optional[str] = None
    dataset_name: Optional[str] = None
    operation: str = Field(default="summary")
    column: Optional[str] = None
    filter_column: Optional[str] = None
    filter_value: Optional[str] = None
    group_by: Optional[str] = None
    limit: int = Field(default=20, ge=1, le=100)


class KnowledgeConnectorCreateRequest(BaseModel):
    provider: str = Field(
        ...,
        description="notion | google_drive | google_sheets | shopify | web_url | webhook_feed",
    )
    name: str = Field(..., min_length=2, max_length=120)
    source_url: Optional[str] = None
    target_id: Optional[str] = None
    access_token: Optional[str] = None
    webhook_secret: Optional[str] = None
    sync_interval_minutes: int = Field(default=60, ge=5, le=10080)
    sync_immediately: bool = Field(default=True)


class KnowledgeConnectorResponse(BaseModel):
    id: str
    workspace_id: str
    provider: str
    name: str
    source_url: Optional[str] = None
    target_id: Optional[str] = None
    sync_interval_minutes: int
    enabled: bool
    last_synced_at: Optional[datetime] = None
    last_sync_status: str
    last_sync_error: Optional[str] = None
    synced_items_count: int = 0
    created_at: datetime


class WebhookItemPayload(BaseModel):
    external_id: str
    title: Optional[str] = None
    content: Optional[str] = None
    action: str = Field(default="upsert", description="upsert | delete")
    is_tabular: bool = False
    mime_type: Optional[str] = None


class WebhookSyncPayload(BaseModel):
    items: List[WebhookItemPayload] = Field(default_factory=list)
    purge_missing: bool = False

