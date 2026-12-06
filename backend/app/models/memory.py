from datetime import datetime
from enum import Enum
from typing import List, Optional, Dict, Any
from beanie import PydanticObjectId, Indexed
from pydantic import Field
from app.models.base import WorkspaceScopedDocument


class DocumentMetadata(WorkspaceScopedDocument):
    """
    Metadata for workspace knowledge documents (uploads, website crawls,
    connector syncs, and structured dataset schema cards) indexed in ChromaDB.
    """
    filename: str = Field(..., description="Original filename or source title")
    file_size_bytes: int = Field(...)
    mime_type: str = Field(default="application/pdf")
    chroma_collection_name: str = Field(..., description="Chroma collection name for this workspace")
    chunks_count: int = Field(default=0)
    summary: Optional[str] = None
    source_type: str = Field(
        default="file_upload",
        description="file_upload | website_crawl | connector_sync | structured_dataset",
    )
    external_id: Optional[str] = Field(default=None, description="Source URL or external connector item ID")
    connector_id: Optional[str] = Field(default=None, description="Origin KnowledgeConnector ID if synced")
    content_hash: Optional[str] = Field(default=None, description="SHA-256 hash for incremental sync deduplication")

    class Settings:
        name = "uploaded_documents"


class BrandMemory(WorkspaceScopedDocument):
    """
    Durable brand knowledge and facts (e.g. Tone of voice, target customer, past campaign results)
    available to all hired agents and auto-indexed into ChromaDB.
    """
    title: str = Field(..., description="Fact or policy title")
    content: str = Field(..., description="Knowledge content")
    category: str = Field(default="brand_context", description="e.g. guidelines, target_market, pricing")
    tags: List[str] = Field(default_factory=list)
    chroma_indexed: bool = Field(default=False)

    class Settings:
        name = "brand_memories"


class StructuredDataset(WorkspaceScopedDocument):
    """
    Tabular dataset metadata (.csv, .xlsx, .xls, Google Sheets) stored outside raw vector chunks
    so AI agents query exact rows and compute deterministic aggregations via Pandas/Python.
    """
    name: str = Field(..., description="Normalized dataset name")
    filename: str = Field(..., description="Original uploaded or synced filename")
    storage_path: str = Field(..., description="Normalized JSON table storage path")
    columns: List[str] = Field(default_factory=list)
    numeric_columns: List[str] = Field(default_factory=list)
    row_count: int = Field(default=0)
    summary_markdown: str = Field(default="")
    source_type: str = Field(default="file_upload")
    connector_id: Optional[str] = Field(default=None)
    document_id: Optional[str] = Field(default=None, description="Linked schema overview DocumentMetadata ID")
    content_hash: Optional[str] = Field(default=None)

    class Settings:
        name = "structured_datasets"


class KnowledgeConnector(WorkspaceScopedDocument):
    """
    Live external knowledge connector (Notion, Google Drive, Google Sheets, Shopify,
    Web URL Feed, or Webhook Feed) supporting incremental chunk sync.
    """
    provider: str = Field(
        ...,
        description="notion | google_drive | google_sheets | shopify | web_url | webhook_feed",
    )
    name: str = Field(..., description="Human-friendly connector label")
    source_url: Optional[str] = Field(default=None)
    target_id: Optional[str] = Field(default=None, description="Notion page/DB ID, Drive folder ID, or Sheet ID")
    access_token: Optional[str] = Field(default=None)
    webhook_secret: Optional[str] = Field(default=None)
    sync_interval_minutes: int = Field(default=60, ge=5, le=10080)
    enabled: bool = Field(default=True)
    last_synced_at: Optional[datetime] = Field(default=None)
    last_sync_status: str = Field(default="never_synced")
    last_sync_error: Optional[str] = Field(default=None)
    synced_items_count: int = Field(default=0)
    item_hashes: Dict[str, str] = Field(default_factory=dict)
    item_doc_ids: Dict[str, str] = Field(default_factory=dict)

    class Settings:
        name = "knowledge_connectors"


# Backward compatibility aliases
DecisionLog = BrandMemory
HypothesisRegister = BrandMemory
EvidenceStore = BrandMemory
