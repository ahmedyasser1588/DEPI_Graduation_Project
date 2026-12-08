"""
Knowledge Base & RAG Controller (Phase 1 & Phase 2)
---------------------------------------------------
Handles:
- File upload + immediate PDF/TXT/MD parsing, chunking, and ChromaDB vector ingestion.
- Re-chunking / reprocessing workspace documents on demand.
- Document listing and synchronized vector + DB deletion.
- Strict multi-tenant workspace isolation (`workspace_id` metadata filter) on search & RAG ask.
"""

import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from beanie import PydanticObjectId
from fastapi import HTTPException, UploadFile, status

from app.core.security import parse_object_id, verify_workspace_access
from app.enums import ResponseSignal
from app.models.memory import (
    DocumentMetadata,
    KnowledgeConnector,
    StructuredDataset,
)
from app.models.user import User
from app.rag.configuration.runtime_policy import get_runtime_rag_policy
from app.rag.configuration.settings import settings as rag_settings
from app.rag.ingestion.chunker import chunk_documents
from app.rag.ingestion.loader import load_workspace_file
from app.services.structured_data import (
    build_structured_schema_document,
    delete_structured_dataset_file,
    is_tabular_filename,
    parse_tabular_bytes,
    run_structured_query,
    save_structured_table,
)
from app.routes.schemas import (
    DocumentMetadataResponse,
    FileUploadResponse,
    KnowledgeConnectorCreateRequest,
    KnowledgeConnectorResponse,
    ProcessRequest,
    ProcessResponse,
    RAGEvalRequest,
    RAGQueryRequest,
    RAGQueryResponse,
    SearchRequest,
    StructuredDatasetResponse,
    StructuredQueryRequest,
    WebhookSyncPayload,
    WebsiteCrawlRequest,
    WebsiteCrawlResponse,
)

logger = logging.getLogger(__name__)

_ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx", ".csv", ".xlsx", ".xls"}
_MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB per-file limit matching frontend onboarding card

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
        source_type=doc.source_type,
        external_id=doc.external_id,
        created_at=doc.created_at,
    )


def _to_dataset_response(ds: StructuredDataset) -> StructuredDatasetResponse:
    return StructuredDatasetResponse(
        id=str(ds.id),
        workspace_id=str(ds.workspace_id),
        name=ds.name,
        filename=ds.filename,
        columns=ds.columns,
        numeric_columns=ds.numeric_columns,
        row_count=ds.row_count,
        summary_markdown=ds.summary_markdown,
        source_type=ds.source_type,
        created_at=ds.created_at,
    )


def _to_connector_response(conn: KnowledgeConnector) -> KnowledgeConnectorResponse:
    return KnowledgeConnectorResponse(
        id=str(conn.id),
        workspace_id=str(conn.workspace_id),
        provider=conn.provider,
        name=conn.name,
        source_url=conn.source_url,
        target_id=conn.target_id,
        sync_interval_minutes=conn.sync_interval_minutes,
        enabled=conn.enabled,
        last_synced_at=conn.last_synced_at,
        last_sync_status=conn.last_sync_status,
        last_sync_error=conn.last_sync_error,
        synced_items_count=conn.synced_items_count,
        created_at=conn.created_at,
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

        # Enforce Admin-configured workspace vault storage quota (max_vault_storage_mb)
        existing_docs = await DocumentMetadata.find(
            DocumentMetadata.workspace_id == ws.id,
            DocumentMetadata.is_deleted == False,
        ).to_list()
        used_bytes = sum(int(d.file_size_bytes or 0) for d in existing_docs)
        max_vault_bytes = int(get_runtime_rag_policy().max_vault_storage_mb) * 1024 * 1024
        if used_bytes + file_size > max_vault_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Workspace vault storage quota ({get_runtime_rag_policy().max_vault_storage_mb} MB) exceeded.",
            )

        doc_id = PydanticObjectId()
        safe_name = f"{doc_id}_{_safe_filename(original_name)}"
        target_path = _workspace_upload_dir(str(ws.id)) / safe_name
        target_path.write_bytes(contents)
        content_hash = hashlib.sha256(contents).hexdigest()

        # Route CSV/Excel through deterministic Structured Data pipeline + schema-only vector indexing
        chunks_count = 0
        summary_preview = None
        source_type = "file_upload"
        try:
            from app.rag.retrivar.retriver import invalidate_bm25_cache
            from app.rag.retrivar.vector_store import create_vector_store

            if is_tabular_filename(original_name):
                source_type = "structured_dataset"
                df = parse_tabular_bytes(contents, original_name)
                dataset_id = str(doc_id)
                saved = save_structured_table(
                    workspace_id=str(ws.id),
                    dataset_id=dataset_id,
                    df=df,
                    filename=original_name,
                )
                dataset_doc = StructuredDataset(
                    id=doc_id,
                    workspace_id=ws.id,
                    name=Path(original_name).stem,
                    filename=original_name,
                    storage_path=saved["storage_path"],
                    columns=saved["columns"],
                    numeric_columns=saved["numeric_columns"],
                    row_count=saved["row_count"],
                    summary_markdown=saved["summary_markdown"],
                    source_type="file_upload",
                    document_id=str(doc_id),
                    content_hash=content_hash,
                )
                await dataset_doc.insert()

                schema_doc = build_structured_schema_document(
                    workspace_id=str(ws.id),
                    document_id=str(doc_id),
                    filename=original_name,
                    summary_markdown=saved["summary_markdown"],
                )
                chunks = chunk_documents([schema_doc], inject_context=True, chunk_size=1200, chunk_overlap=0)
                if chunks:
                    create_vector_store(chunks)
                    invalidate_bm25_cache()
                    chunks_count = len(chunks)
                summary_preview = saved["summary_markdown"][:240]
            else:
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
            source_type=source_type,
            content_hash=content_hash,
        )
        await doc_meta.insert()

        return FileUploadResponse(
            signal=ResponseSignal.FILE_UPLOAD_SUCCESS.value,
            file_id=str(doc_meta.id),
            filename=original_name,
            file_size_bytes=file_size,
            chunks_count=chunks_count,
            chroma_collection_name=doc_meta.chroma_collection_name,
            source_type=source_type,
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

            if doc_meta.source_type == "structured_dataset" or is_tabular_filename(doc_meta.filename):
                # Tabular files stay in structured JSON storage; only schema card goes in ChromaDB
                ds = await StructuredDataset.find_one(
                    StructuredDataset.id == doc_meta.id,
                    StructuredDataset.workspace_id == ws.id,
                )
                if ds:
                    if request.do_reset:
                        delete_document_chunks(document_id=str(doc_meta.id), workspace_id=str(ws.id))
                    schema_doc = build_structured_schema_document(
                        workspace_id=str(ws.id),
                        document_id=str(doc_meta.id),
                        filename=doc_meta.filename,
                        summary_markdown=ds.summary_markdown,
                    )
                    chunks = chunk_documents([schema_doc], inject_context=True, chunk_size=1200, chunk_overlap=0)
                    if chunks:
                        create_vector_store(chunks)
                        doc_meta.chunks_count = len(chunks)
                        await doc_meta.save()
                        total_chunks += len(chunks)
                    processed_files += 1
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

        if doc_meta.source_type == "structured_dataset" or is_tabular_filename(doc_meta.filename):
            delete_structured_dataset_file(str(ws.id), str(doc_meta.id))
            ds = await StructuredDataset.find_one(
                StructuredDataset.id == doc_meta.id,
                StructuredDataset.workspace_id == ws.id,
            )
            if ds:
                ds.is_deleted = True
                await ds.save()

        doc_meta.is_deleted = True
        await doc_meta.save()
        return {
            "message": "Document and vector embeddings removed successfully.",
            "deleted_chunks": deleted_chunks,
        }

    @staticmethod
    async def get_document_content(workspace_id: str, file_id: str, current_user: User) -> dict:
        """Returns readable text content for a workspace Knowledge Base document so chat citations can open it."""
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

        upload_dir = _workspace_upload_dir(str(ws.id))
        text_content = ""
        for stored_file in upload_dir.glob(f"{doc_meta.id}_*"):
            try:
                loaded = load_workspace_file(
                    file_path=stored_file,
                    workspace_id=str(ws.id),
                    document_id=str(doc_meta.id),
                    original_filename=doc_meta.filename,
                )
                text_content = "\n\n".join(d.page_content for d in loaded if d.page_content).strip()
                if text_content:
                    break
            except Exception:
                continue

        if not text_content:
            text_content = doc_meta.summary or "Preview unavailable for this document."

        return {
            "id": str(doc_meta.id),
            "filename": doc_meta.filename,
            "source_type": doc_meta.source_type,
            "content": text_content[:30000],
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

    @staticmethod
    async def crawl_workspace_website(
        workspace_id: str,
        current_user: User,
        request: Optional[WebsiteCrawlRequest] = None,
    ) -> WebsiteCrawlResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        target_url = (request.website_url if request and request.website_url else ws.website_url) or ""
        if not target_url.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No website_url provided in request or saved on this workspace.",
            )
        from app.services.web_crawler import crawl_website_to_rag

        try:
            result = await crawl_website_to_rag(
                workspace_id=str(ws.id),
                website_url=target_url,
                max_pages=request.max_pages if request else 6,
            )
            return WebsiteCrawlResponse(**result)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        except Exception as exc:
            logger.error("Website crawl failed for workspace %s: %s", ws.id, exc, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to crawl website '{target_url}': {exc}",
            )

    @staticmethod
    async def list_structured_datasets(
        workspace_id: str, current_user: User
    ) -> List[StructuredDatasetResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        items = await StructuredDataset.find(
            StructuredDataset.workspace_id == ws.id,
            StructuredDataset.is_deleted == False,
        ).sort("-created_at").to_list()
        return [_to_dataset_response(d) for d in items]

    @staticmethod
    async def query_structured_dataset(
        workspace_id: str,
        current_user: User,
        request: StructuredQueryRequest,
    ) -> Dict[str, Any]:
        ws = await verify_workspace_access(workspace_id, current_user)
        return run_structured_query(
            workspace_id=str(ws.id),
            dataset_id=request.dataset_id,
            dataset_name=request.dataset_name,
            operation=request.operation,
            column=request.column,
            filter_column=request.filter_column,
            filter_value=request.filter_value,
            group_by=request.group_by,
            limit=request.limit,
        )

    @staticmethod
    async def list_connectors(
        workspace_id: str, current_user: User
    ) -> List[KnowledgeConnectorResponse]:
        ws = await verify_workspace_access(workspace_id, current_user)
        items = await KnowledgeConnector.find(
            KnowledgeConnector.workspace_id == ws.id,
            KnowledgeConnector.is_deleted == False,
        ).sort("-created_at").to_list()
        return [_to_connector_response(c) for c in items]

    @staticmethod
    async def create_connector(
        workspace_id: str,
        current_user: User,
        request: KnowledgeConnectorCreateRequest,
    ) -> KnowledgeConnectorResponse:
        ws = await verify_workspace_access(workspace_id, current_user)
        import secrets

        allowed_providers = {
            "notion", "google_drive", "google_sheets", "shopify", "web_url", "webhook_feed"
        }
        provider = request.provider.lower().strip()
        if provider not in allowed_providers:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported connector provider '{provider}'. Allowed: {sorted(allowed_providers)}",
            )

        conn = KnowledgeConnector(
            workspace_id=ws.id,
            provider=provider,
            name=request.name.strip(),
            source_url=request.source_url,
            target_id=request.target_id,
            access_token=request.access_token,
            webhook_secret=request.webhook_secret or (
                f"mwz_wh_{secrets.token_hex(12)}" if provider == "webhook_feed" else None
            ),
            sync_interval_minutes=request.sync_interval_minutes,
        )
        await conn.insert()

        if request.sync_immediately and provider != "webhook_feed":
            from app.services.knowledge_connectors import run_connector_sync

            try:
                await run_connector_sync(conn)
            except Exception as exc:
                logger.warning("Initial sync failed for connector %s: %s", conn.id, exc)

        return _to_connector_response(conn)

    @staticmethod
    async def sync_connector(
        workspace_id: str, connector_id: str, current_user: User
    ) -> Dict[str, Any]:
        ws = await verify_workspace_access(workspace_id, current_user)
        conn_obj_id = parse_object_id(connector_id, label="connector_id")
        conn = await KnowledgeConnector.find_one(
            KnowledgeConnector.id == conn_obj_id,
            KnowledgeConnector.workspace_id == ws.id,
            KnowledgeConnector.is_deleted == False,
        )
        if not conn:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge connector not found.")

        from app.services.knowledge_connectors import run_connector_sync

        try:
            return await run_connector_sync(conn)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Connector sync failed: {exc}")

    @staticmethod
    async def delete_connector(
        workspace_id: str, connector_id: str, current_user: User
    ) -> Dict[str, Any]:
        ws = await verify_workspace_access(workspace_id, current_user)
        conn_obj_id = parse_object_id(connector_id, label="connector_id")
        conn = await KnowledgeConnector.find_one(
            KnowledgeConnector.id == conn_obj_id,
            KnowledgeConnector.workspace_id == ws.id,
            KnowledgeConnector.is_deleted == False,
        )
        if not conn:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge connector not found.")

        from app.services.knowledge_connectors import delete_connector_and_chunks

        purged_chunks = await delete_connector_and_chunks(conn)
        return {
            "message": "Knowledge connector and its synced chunks deleted.",
            "deleted_chunks": purged_chunks,
        }

    @staticmethod
    async def process_webhook_push(
        connector_id: str,
        payload: WebhookSyncPayload,
        provided_secret: Optional[str],
    ) -> Dict[str, Any]:
        import hmac

        conn_obj_id = parse_object_id(connector_id, label="connector_id")
        conn = await KnowledgeConnector.find_one(
            KnowledgeConnector.id == conn_obj_id,
            KnowledgeConnector.is_deleted == False,
        )
        if not conn:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connector not found.")
        if not conn.enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Connector is disabled.")
        if conn.webhook_secret:
            if not provided_secret or not hmac.compare_digest(conn.webhook_secret, provided_secret):
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret.")

        from app.services.knowledge_connectors import apply_incremental_sync

        items = [item.model_dump() for item in payload.items]
        return await apply_incremental_sync(
            connector=conn,
            items=items,
            purge_missing=payload.purge_missing,
        )
