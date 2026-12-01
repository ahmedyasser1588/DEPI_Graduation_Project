from typing import List, Optional
from fastapi import APIRouter, Depends, File, Query, UploadFile

from app.controllers import KnowledgeController
from app.core.security import get_current_user
from app.models.user import User
from app.routes.schemas import (
    DocumentMetadataResponse,
    FileUploadResponse,
    ProcessRequest,
    ProcessResponse,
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
    """Upload PDF/TXT/MD, extract text, chunk, and immediately index into ChromaDB."""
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
    """List all uploaded Knowledge Base documents for this workspace."""
    return await KnowledgeController.list_documents(workspace_id, current_user)


@data_router.post("/process/{workspace_id}", response_model=ProcessResponse)
async def reprocess_documents(
    workspace_id: str,
    request: ProcessRequest,
    current_user: User = Depends(get_current_user),
):
    """Re-chunk and re-index one or all uploaded workspace documents."""
    return await KnowledgeController.reprocess_documents(workspace_id, current_user, request)


@data_router.delete("/documents/{workspace_id}/{file_id}")
async def delete_document(
    workspace_id: str,
    file_id: str,
    current_user: User = Depends(get_current_user),
):
    """Delete a Knowledge Base document and purge its ChromaDB vector chunks."""
    return await KnowledgeController.delete_document(workspace_id, file_id, current_user)
