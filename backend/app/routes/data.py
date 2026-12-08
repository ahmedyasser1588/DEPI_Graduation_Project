from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Header, Query, UploadFile

from app.controllers import KnowledgeController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import (
    DocumentMetadataResponse,
    FileUploadResponse,
    KnowledgeConnectorCreateRequest,
    KnowledgeConnectorResponse,
    ProcessRequest,
    ProcessResponse,
    StructuredDatasetResponse,
    StructuredQueryRequest,
    WebhookSyncPayload,
    WebsiteCrawlRequest,
    WebsiteCrawlResponse,
)

data_router = APIRouter(
    prefix="/api/v1/data",
    tags=["Knowledge Base & Ingestion"],
)


@data_router.post("/upload/{workspace_id}", response_model=FileUploadResponse)
async def upload_document(
    workspace_id: str,
    file: UploadFile = File(...),
    chunk_size: Optional[int] = Query(default=None, ge=100, le=4000),
    overlap_size: Optional[int] = Query(default=None, ge=0, le=500),
    current_user: User = Depends(get_current_user),
):
    """
    Upload PDF (with OCR fallback for scanned pages), TXT, MD, DOCX, CSV, or XLSX/XLS.
    Unstructured documents are indexed in ChromaDB; tabular CSV/Excel files are stored
    in deterministic table storage with schema-only vector indexing.
    """
    return await KnowledgeController.upload_and_ingest(
        workspace_id=workspace_id,
        current_user=current_user,
        file=file,
        chunk_size=chunk_size,
        overlap_size=overlap_size,
    )


@data_router.get("/documents/{workspace_id}", response_model=List[DocumentMetadataResponse])
async def list_documents(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List all indexed Knowledge Base documents (uploads, website crawls, connectors) for this workspace."""
    return await KnowledgeController.list_documents(workspace_id, current_user)


@data_router.post("/process/{workspace_id}", response_model=ProcessResponse)
async def reprocess_documents(
    workspace_id: str,
    request: ProcessRequest,
    current_user: User = Depends(get_current_user),
):
    """Re-chunk and re-index one or all uploaded workspace documents."""
    return await KnowledgeController.reprocess_documents(workspace_id, current_user, request)


@data_router.get("/documents/{workspace_id}/{file_id}/content")
async def get_document_content(
    workspace_id: str,
    file_id: str,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Fetch readable content of a Knowledge Base document for citation previews."""
    return await KnowledgeController.get_document_content(workspace_id, file_id, current_user)


@data_router.delete("/documents/{workspace_id}/{file_id}")
async def delete_document(
    workspace_id: str,
    file_id: str,
    current_user: User = Depends(get_current_user),
):
    """Delete a Knowledge Base document (and linked structured table if any) and purge its ChromaDB chunks."""
    return await KnowledgeController.delete_document(workspace_id, file_id, current_user)


@data_router.post("/crawl/{workspace_id}", response_model=WebsiteCrawlResponse)
async def crawl_workspace_website(
    workspace_id: str,
    request: Optional[WebsiteCrawlRequest] = None,
    current_user: User = Depends(get_current_user),
):
    """Crawl the company's website_url (About, Pricing, Products, FAQ) into Markdown and index into ChromaDB."""
    return await KnowledgeController.crawl_workspace_website(workspace_id, current_user, request)


@data_router.get("/structured/{workspace_id}", response_model=List[StructuredDatasetResponse])
async def list_structured_datasets(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List structured tabular datasets (CSV, Excel, synced Google Sheets) in this workspace."""
    return await KnowledgeController.list_structured_datasets(workspace_id, current_user)


@data_router.post("/structured/{workspace_id}/query")
async def query_structured_dataset(
    workspace_id: str,
    request: StructuredQueryRequest,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Run deterministic filters and exact numeric aggregations on workspace tabular datasets."""
    return await KnowledgeController.query_structured_dataset(workspace_id, current_user, request)


@data_router.get("/connectors/{workspace_id}", response_model=List[KnowledgeConnectorResponse])
async def list_connectors(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
):
    """List live external knowledge connectors configured for this workspace."""
    return await KnowledgeController.list_connectors(workspace_id, current_user)


@data_router.post("/connectors/{workspace_id}", response_model=KnowledgeConnectorResponse)
async def create_connector(
    workspace_id: str,
    request: KnowledgeConnectorCreateRequest,
    current_user: User = Depends(get_current_user),
):
    """Create and optionally sync a live connector (Notion, Google Drive, Google Sheets, Shopify, Web URL, Webhook)."""
    return await KnowledgeController.create_connector(workspace_id, current_user, request)


@data_router.post("/connectors/{workspace_id}/{connector_id}/sync")
async def sync_connector(
    workspace_id: str,
    connector_id: str,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Trigger incremental sync for a live connector (deletes stale chunks, indexes changes only)."""
    return await KnowledgeController.sync_connector(workspace_id, connector_id, current_user)


@data_router.delete("/connectors/{workspace_id}/{connector_id}")
async def delete_connector(
    workspace_id: str,
    connector_id: str,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Disconnect a live connector and purge all of its indexed chunks and structured tables."""
    return await KnowledgeController.delete_connector(workspace_id, connector_id, current_user)


@data_router.post("/webhooks/{connector_id}")
async def receive_connector_webhook(
    connector_id: str,
    payload: WebhookSyncPayload,
    x_webhook_secret: Optional[str] = Header(default=None, alias="X-Webhook-Secret"),
    secret: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    """Live webhook push endpoint for incremental upsert/delete events from external apps."""
    return await KnowledgeController.process_webhook_push(
        connector_id=connector_id,
        payload=payload,
        provided_secret=x_webhook_secret or secret,
    )
