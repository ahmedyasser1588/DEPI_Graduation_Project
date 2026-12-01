from datetime import datetime
from typing import Optional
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


class DocumentMetadataResponse(BaseModel):
    id: str
    workspace_id: str
    filename: str
    file_size_bytes: int
    mime_type: str
    chroma_collection_name: str
    chunks_count: int
    summary: Optional[str] = None
    created_at: datetime


class ProcessResponse(BaseModel):
    signal: str
    processed_files: int
    total_chunks: int
