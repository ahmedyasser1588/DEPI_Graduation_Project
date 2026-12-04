"""
Knowledge Base & RAG Controller (Phase 1 & Phase 2)
---------------------------------------------------
Handles:
- File upload + immediate PDF/TXT/MD parsing, chunking, and ChromaDB vector ingestion.
- Re-chunking / reprocessing workspace documents on demand.
- Document listing and synchronized vector + DB deletion.
- Strict multi-tenant workspace isolation (`workspace_id` metadata filter) on search & RAG ask.
"""

import logging
import re
from pathlib import Path
from typing import List, Optional
from beanie import PydanticObjectId
from fastapi import HTTPException, UploadFile, status

from app.core.security import parse_object_id, verify_workspace_access
from app.enums import ResponseSignal
from app.models.memory import DocumentMetadata
from app.models.user import User
from app.rag.configuration.settings import settings as rag_settings
from app.rag.ingestion.chunker import chunk_documents
from app.rag.ingestion.loader import load_workspace_file
from app.routes.schemas import (
    DocumentMetadataResponse,
    FileUploadResponse,
    ProcessRequest,
    ProcessResponse,
    RAGEvalRequest,
    RAGQueryRequest,
    RAGQueryResponse,
    SearchRequest,
)

logger = logging.getLogger(__name__)

_ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB limit matching frontend onboarding card

_rag_service_instance = None


def get_rag_service():
    """Lazy singleton accessor for RAGService (avoids startup gRPC/Chroma DLL overhead)."""
    global _rag_service_instance
    if _rag_service_instance is None:
        from app.rag import RAGService
        _rag_service_instance = RAGService()
    return _rag_service_instance


def _workspace_upload_dir(workspace_id: str) -> Path:
    upload_dir = rag_settings.data_dir / "uploads" / str(workspace_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir


def _safe_filename(filename: str) -> str:
    base = Path(filename).name
    return re.sub(r"[^a-zA-Z0-9._-]", "_", base)


def _to_doc_response(doc: DocumentMetadata) -> DocumentMetadataResponse:
    return DocumentMetadataResponse(
        id=str(doc.id),
        workspace_id=str(doc.workspace_id),
        filename=doc.filename,
        file_size_bytes=doc.file_size_bytes,
        mime_type=doc.mime_type,
        chroma_collection_name=doc.chroma_collection_name,
        chunks_count=doc.chunks_count,
        summary=doc.summary,
        created_at=doc.created_at,
    )


class KnowledgeController:
    """Encapsulates Knowledge Base document lifecycle and tenant-isolated RAG operations."""

    @staticmethod
    async def upload_and_ingest(
        workspace_id: str,
        current_user: User,
        file: UploadFile,
        chunk_size: Optional[int] = None,
        overlap_size: Optional[int] = None,
    ) -> FileUploadResponse:
        ws = await verify_workspace_access(workspace_id, current_user)

        original_name = file.filename or "document.txt"
        ext = Path(original_name).suffix.lower()
        if ext not in _ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ResponseSignal.FILE_TYPE_NOT_SUPPORTED.value,
            )

        contents = await file.read()
        file_size = len(contents)
        if file_size == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )
        if file_size > _MAX_FILE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ResponseSignal.FILE_SIZE_EXCEEDED.value,
            )

        doc_id = PydanticObjectId()
        safe_name = f"{doc_id}_{_safe_filename(original_name)}"
        target_path = _workspace_upload_dir(str(ws.id)) / safe_name
        target_path.write_bytes(contents)

        # Run RAG ingestion pipeline synchronously/cleanly so chunks are immediately searchable
        chunks_count = 0
        summary_preview = None
        try:
            loaded_docs = load_workspace_file(
                file_path=target_path,
                workspace_id=str(ws.id),
                document_id=str(doc_id),
                original_filename=original_name,
            )
            chunks = chunk_documents(
                loaded_docs,
                inject_context=True,
                chunk_size=chunk_size,
                chunk_overlap=overlap_size,
            )
            if chunks:
                from app.rag.retrivar.retriver import invalidate_bm25_cache
                from app.rag.retrivar.vector_store import create_vector_store

                create_vector_store(chunks)
                invalidate_bm25_cache()
                chunks_count = len(chunks)
                summary_preview = chunks[0].page_content[:240]
        except Exception as exc:
            logger.error("RAG ingestion failed for file %s: %s", original_name, exc, exc_info=True)
            target_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"{ResponseSignal.FILE_PROCESSING_FAILED.value}: {str(exc)}",
            )

        doc_meta = DocumentMetadata(
            id=doc_id,
            workspace_id=ws.id,
            filename=original_name,
            file_size_bytes=file_size,
            mime_type=file.content_type or "application/octet-stream",
            chroma_collection_name=rag_settings.collection_name,
            chunks_count=chunks_count,
            summary=summary_preview,
        )
        await doc_meta.insert()

        return FileUploadResponse(
            signal=ResponseSignal.FILE_UPLOAD_SUCCESS.value,
            file_id=str(doc_meta.id),
            filename=original_name,
            file_size_bytes=file_size,
            chunks_count=chunks_count,
            chroma_collection_name=doc_meta.chroma_collection_name,
        )

    @staticmethod
    async def list_documents(
        workspace_id: str, current_user: User
    ) -> List[DocumentMetadataResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        docs = await DocumentMetadata.find(
            DocumentMetadata.workspace_id == ws.id,
            DocumentMetadata.is_deleted == False,
        ).to_list()
        return [_to_doc_response(d) for d in docs]

    @staticmethod
    async def reprocess_documents(
        workspace_id: str, current_user: User, request: ProcessRequest
    ) -> ProcessResponse:
        ws = await verify_workspace_access(workspace_id, current_user)

        if request.file_id:
            target_obj_id = parse_object_id(request.file_id, label="file_id")
            docs = await DocumentMetadata.find(
                DocumentMetadata.id == target_obj_id,
                DocumentMetadata.workspace_id == ws.id,
                DocumentMetadata.is_deleted == False,
            ).to_list()
            if not docs:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=ResponseSignal.FILE_ID_NOT_FOUND.value,
                )
        else:
            docs = await DocumentMetadata.find(
                DocumentMetadata.workspace_id == ws.id,
                DocumentMetadata.is_deleted == False,
            ).to_list()

        upload_dir = _workspace_upload_dir(str(ws.id))
        processed_files = 0
        total_chunks = 0

        from app.rag.retrivar.retriver import invalidate_bm25_cache
        from app.rag.retrivar.vector_store import create_vector_store, delete_document_chunks

        for doc_meta in docs:
            matching_files = list(upload_dir.glob(f"{doc_meta.id}_*"))
            if not matching_files:
                continue

            if request.do_reset:
                delete_document_chunks(document_id=str(doc_meta.id), workspace_id=str(ws.id))

            loaded_docs = load_workspace_file(
                file_path=matching_files[0],
                workspace_id=str(ws.id),
                document_id=str(doc_meta.id),
                original_filename=doc_meta.filename,
            )
            chunks = chunk_documents(
                loaded_docs,
                inject_context=True,
                chunk_size=request.chunk_size,
                chunk_overlap=request.overlap_size,
            )
            if chunks:
                create_vector_store(chunks)
                doc_meta.chunks_count = len(chunks)
                await doc_meta.save()
                total_chunks += len(chunks)
            processed_files += 1

        if processed_files > 0:
            invalidate_bm25_cache()

        return ProcessResponse(
            signal=ResponseSignal.FILE_PROCESSING_SUCCESS.value,
            processed_files=processed_files,
            total_chunks=total_chunks,
        )

    @staticmethod
    async def delete_document(
        workspace_id: str, file_id: str, current_user: User
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        file_obj_id = parse_object_id(file_id, label="file_id")

        doc_meta = await DocumentMetadata.find_one(
            DocumentMetadata.id == file_obj_id,
            DocumentMetadata.workspace_id == ws.id,
            DocumentMetadata.is_deleted == False,
        )
        if not doc_meta:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=ResponseSignal.FILE_ID_NOT_FOUND.value,
            )

        from app.rag.retrivar.retriver import invalidate_bm25_cache
        from app.rag.retrivar.vector_store import delete_document_chunks

        deleted_chunks = delete_document_chunks(document_id=str(doc_meta.id), workspace_id=str(ws.id))
        invalidate_bm25_cache()

        upload_dir = _workspace_upload_dir(str(ws.id))
        for stored_file in upload_dir.glob(f"{doc_meta.id}_*"):
            stored_file.unlink(missing_ok=True)

        doc_meta.is_deleted = True
        await doc_meta.save()
        return {
            "message": "Document and vector embeddings removed successfully.",
            "deleted_chunks": deleted_chunks,
        }

    @staticmethod
    async def search_knowledge(
        workspace_id: str, current_user: User, request: SearchRequest
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        try:
            service = get_rag_service()
            docs = service.retrieve(
                question=request.query,
                strategy=request.strategy,
                top_k=request.limit,
                metadata_filter={"workspace_id": str(ws.id)},
            )
            return {
                "signal": ResponseSignal.SEARCH_VECTOR_DB_SUCCESS.value,
                "workspace_id": str(ws.id),
                "results": [
                    {"content": d.page_content, "metadata": d.metadata}
                    for d in docs
                ],
            }
        except Exception as exc:
            logger.error("Workspace RAG search failed: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"{ResponseSignal.SEARCH_VECTOR_DB_FAILED.value}: {str(exc)}",
            )

    @staticmethod
    async def answer_question(
        workspace_id: str, current_user: User, request: RAGQueryRequest
    ) -> RAGQueryResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        try:
            service = get_rag_service()
            result = service.ask(
                question=request.question,
                strategy=request.strategy,
                top_k=request.limit,
                metadata_filter={"workspace_id": str(ws.id)},
            )
            return RAGQueryResponse(
                signal=ResponseSignal.RAG_ANSWER_SUCCESS.value,
                answer=result["answer"],
                sources=result["sources"],
                total_sources=result["total_sources"],
            )
        except Exception as exc:
            logger.error("Workspace RAG answer failed: %s", exc, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"{ResponseSignal.RAG_ANSWER_FAILED.value}: {str(exc)}",
            )

    @staticmethod
    async def evaluate_rag(
        workspace_id: str, current_user: User, request: RAGEvalRequest
    ) -> dict:
        ws = await verify_workspace_access(workspace_id, current_user)
        from app.services.evaluation import EvaluationService

        cases_dicts = (
            [c.model_dump() for c in request.cases] if request.cases else None
        )
        return EvaluationService.evaluate_workspace_rag(
            workspace_id=str(ws.id),
            cases=cases_dicts,
            strategy=request.strategy,
            top_k=request.top_k,
            run_generation=request.run_generation,
        )
