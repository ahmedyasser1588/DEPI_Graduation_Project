"""
Live Knowledge Connectors & Incremental Sync Engine
---------------------------------------------------
Eliminates manual re-uploads by syncing external platforms incrementally:
- Notion (pages & databases via Notion API / connected OAuth token)
- Google Drive / Google Docs (via OAuth Drive API or public export link)
- Google Sheets (synced directly into StructuredDataset + schema card)
- Shopify (store `/products.json` or Admin API -> Markdown + StructuredDataset)
- Web URL Feed (incremental crawl)
- Webhook Feed (`POST /api/v1/data/webhooks/{connector_id}` push upsert/delete)

Every sync computes SHA-256 content hashes per external item:
- Unchanged items -> skipped
- Modified/New items -> old chunks deleted, new chunks indexed
- Removed items -> old chunks + DocumentMetadata purged
"""

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from beanie import PydanticObjectId
from langchain_core.documents import Document

from app.enums import IntegrationStatus, IntegrationType
from app.models.integration import UserIntegration
from app.models.memory import DocumentMetadata, KnowledgeConnector, StructuredDataset
from app.rag.configuration.settings import settings as rag_settings
from app.rag.ingestion.chunker import chunk_documents
from app.services.structured_data import (
    build_structured_schema_document,
    delete_structured_dataset_file,
    parse_tabular_bytes,
    save_structured_table,
)
from app.services.web_crawler import crawl_website_to_rag, is_safe_public_url

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _extract_google_id(url_or_id: str) -> str:
    raw = (url_or_id or "").strip()
    m = re.search(r"/d/([a-zA-Z0-9_-]+)", raw)
    if m:
        return m.group(1)
    m2 = re.search(r"folders/([a-zA-Z0-9_-]+)", raw)
    if m2:
        return m2.group(1)
    return raw


def _notion_blocks_to_markdown(blocks: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for b in blocks:
        btype = b.get("type", "")
        payload = b.get(btype, {}) if isinstance(b.get(btype), dict) else {}
        rich = payload.get("rich_text", [])
        text = "".join(rt.get("plain_text", "") for rt in rich if isinstance(rt, dict)).strip()
        if not text:
            continue
        if btype == "heading_1":
            lines.append(f"# {text}")
        elif btype == "heading_2":
            lines.append(f"## {text}")
        elif btype == "heading_3":
            lines.append(f"### {text}")
        elif btype in {"bulleted_list_item", "numbered_list_item", "to_do"}:
            lines.append(f"- {text}")
        else:
            lines.append(text)
    return "\n\n".join(lines).strip()


async def _resolve_connector_token(connector: KnowledgeConnector) -> Optional[str]:
    if connector.access_token and connector.access_token.strip():
        return connector.access_token.strip()

    provider_map = {
        "notion": IntegrationType.NOTION,
        "google_drive": IntegrationType.GOOGLE_DRIVE,
        "google_sheets": IntegrationType.GOOGLE_DRIVE,
    }
    integ_type = provider_map.get(connector.provider)
    if not integ_type:
        return None

    integ = await UserIntegration.find_one(
        UserIntegration.workspace_id == connector.workspace_id,
        UserIntegration.provider == integ_type,
        UserIntegration.status == IntegrationStatus.CONNECTED,
        UserIntegration.is_deleted == False,
    )
    if integ and integ.access_token:
        return integ.access_token
    return None


async def _fetch_notion_items(
    connector: KnowledgeConnector, client: httpx.AsyncClient
) -> List[Dict[str, Any]]:
    token = await _resolve_connector_token(connector)
    if not token:
        raise ValueError("Notion connector requires an access_token or a connected Notion Workspace Integration.")

    headers = {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }
    page_ids: List[Tuple[str, str]] = []  # list of (page_id, title)
    if connector.target_id:
        page_ids.append((connector.target_id.strip(), connector.name))
    else:
        search_resp = await client.post(
            "https://api.notion.com/v1/search",
            headers=headers,
            json={"filter": {"value": "page", "property": "object"}, "page_size": 20},
        )
        search_resp.raise_for_status()
        for item in search_resp.json().get("results", []):
            pid = item.get("id")
            if not pid:
                continue
            title = pid
            for prop in (item.get("properties") or {}).values():
                if isinstance(prop, dict) and prop.get("type") == "title":
                    parts = [t.get("plain_text", "") for t in prop.get("title", [])]
                    if "".join(parts).strip():
                        title = "".join(parts).strip()
                        break
            page_ids.append((pid, title))

    items: List[Dict[str, Any]] = []
    for pid, ptitle in page_ids:
        blocks_resp = await client.get(
            f"https://api.notion.com/v1/blocks/{pid}/children",
            headers=headers,
            params={"page_size": 100},
        )
        if blocks_resp.status_code >= 400:
            continue
        md = _notion_blocks_to_markdown(blocks_resp.json().get("results", []))
        if md:
            items.append({
                "external_id": f"notion:{pid}",
                "title": f"{ptitle}.md",
                "content": f"# {ptitle}\n\n{md}",
                "mime_type": "text/markdown",
            })
    return items


async def _fetch_google_sheets_items(
    connector: KnowledgeConnector, client: httpx.AsyncClient
) -> List[Dict[str, Any]]:
    sheet_id = _extract_google_id(connector.target_id or connector.source_url or "")
    if not sheet_id:
        raise ValueError("Google Sheets connector requires target_id (Sheet ID) or source_url.")

    token = await _resolve_connector_token(connector)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv"
    resp = await client.get(export_url, headers=headers)
    resp.raise_for_status()

    return [
        {
            "external_id": f"gsheet:{sheet_id}",
            "title": f"{connector.name or 'google_sheet'}.csv",
            "content": resp.text,
            "raw_bytes": resp.content,
            "is_tabular": True,
            "mime_type": "text/csv",
        }
    ]


async def _fetch_google_drive_items(
    connector: KnowledgeConnector, client: httpx.AsyncClient
) -> List[Dict[str, Any]]:
    raw_ref = connector.target_id or connector.source_url or ""
    file_id = _extract_google_id(raw_ref)
    if not file_id:
        raise ValueError("Google Drive connector requires a Google Doc/File ID or URL.")

    token = await _resolve_connector_token(connector)
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    if "document/d/" in raw_ref or not token:
        export_url = f"https://docs.google.com/document/d/{file_id}/export?format=txt"
        resp = await client.get(export_url, headers=headers)
        resp.raise_for_status()
        return [
            {
                "external_id": f"gdrive:{file_id}",
                "title": f"{connector.name or 'google_doc'}.txt",
                "content": resp.text,
                "mime_type": "text/plain",
            }
        ]

    # Drive API v3: list files inside folder or fetch single file metadata
    list_resp = await client.get(
        "https://www.googleapis.com/drive/v3/files",
        headers=headers,
        params={
            "q": f"'{file_id}' in parents and trashed = false",
            "fields": "files(id,name,mimeType)",
            "pageSize": 25,
        },
    )
    list_resp.raise_for_status()
    items: List[Dict[str, Any]] = []
    for fmeta in list_resp.json().get("files", []):
        fid = fmeta.get("id")
        fname = fmeta.get("name") or fid
        fmime = fmeta.get("mimeType") or ""
        if fmime == "application/vnd.google-apps.document":
            exp = await client.get(
                f"https://www.googleapis.com/drive/v3/files/{fid}/export",
                headers=headers,
                params={"mimeType": "text/plain"},
            )
            if exp.status_code == 200 and exp.text.strip():
                items.append({
                    "external_id": f"gdrive:{fid}",
                    "title": f"{fname}.txt",
                    "content": exp.text,
                    "mime_type": "text/plain",
                })
        elif fmime == "application/vnd.google-apps.spreadsheet":
            exp = await client.get(
                f"https://www.googleapis.com/drive/v3/files/{fid}/export",
                headers=headers,
                params={"mimeType": "text/csv"},
            )
            if exp.status_code == 200 and exp.content:
                items.append({
                    "external_id": f"gsheet:{fid}",
                    "title": f"{fname}.csv",
                    "content": exp.text,
                    "raw_bytes": exp.content,
                    "is_tabular": True,
                    "mime_type": "text/csv",
                })
    return items


async def _fetch_shopify_items(
    connector: KnowledgeConnector, client: httpx.AsyncClient
) -> List[Dict[str, Any]]:
    base_url = (connector.source_url or "").strip().rstrip("/")
    if not base_url:
        raise ValueError("Shopify connector requires store source_url (e.g. https://mystore.myshopify.com).")
    if not base_url.startswith(("http://", "https://")):
        base_url = "https://" + base_url
    if not is_safe_public_url(base_url):
        raise ValueError(f"Unsafe Shopify store URL: {base_url}")

    headers: Dict[str, str] = {}
    if connector.access_token and connector.access_token.strip():
        endpoint = f"{base_url}/admin/api/2024-01/products.json?limit=250"
        headers["X-Shopify-Access-Token"] = connector.access_token.strip()
    else:
        endpoint = f"{base_url}/products.json?limit=250"

    resp = await client.get(endpoint, headers=headers)
    resp.raise_for_status()
    products = resp.json().get("products", [])
    if not products:
        return []

    md_lines = [f"# Shopify Product Catalog ({urlparse(base_url).netloc})", ""]
    csv_rows = ["product_id,title,vendor,product_type,price,sku"]
    for p in products:
        title = str(p.get("title", "")).replace(",", " ")
        vendor = str(p.get("vendor", "")).replace(",", " ")
        ptype = str(p.get("product_type", "")).replace(",", " ")
        body = re.sub(r"<[^>]+>", " ", p.get("body_html") or "").strip()
        variants = p.get("variants") or [{}]
        price = variants[0].get("price", "0") if variants else "0"
        sku = str(variants[0].get("sku", "") or "").replace(",", " ") if variants else ""
        md_lines.append(f"## {title}\n- Vendor: {vendor} | Type: {ptype} | Price: {price}\n{body[:400]}")
        csv_rows.append(f"{p.get('id')},{title},{vendor},{ptype},{price},{sku}")

    csv_text = "\n".join(csv_rows)
    return [
        {
            "external_id": f"shopify:{urlparse(base_url).netloc}:catalog_md",
            "title": "shopify_catalog_descriptions.md",
            "content": "\n\n".join(md_lines),
            "mime_type": "text/markdown",
        },
        {
            "external_id": f"shopify:{urlparse(base_url).netloc}:catalog_table",
            "title": "shopify_products_pricing.csv",
            "content": csv_text,
            "raw_bytes": csv_text.encode("utf-8"),
            "is_tabular": True,
            "mime_type": "text/csv",
        },
    ]


async def apply_incremental_sync(
    *,
    connector: KnowledgeConnector,
    items: List[Dict[str, Any]],
    purge_missing: bool = True,
) -> Dict[str, Any]:
    """
    Reconciles fetched connector items against `connector.item_hashes`:
    - Unchanged items: skipped
    - New/Modified items: old chunks removed, new chunks/tables persisted & indexed
    - Deleted items (when `purge_missing=True`): chunks & DocumentMetadata deleted
    """
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import create_vector_store, delete_document_chunks

    ws_id_str = str(connector.workspace_id)
    new_hashes = dict(connector.item_hashes or {})
    new_doc_ids = dict(connector.item_doc_ids or {})

    seen_ext_ids: set[str] = set()
    added_or_updated = 0
    skipped_unchanged = 0
    deleted_count = 0
    total_chunks = 0

    for item in items:
        ext_id = str(item["external_id"])
        seen_ext_ids.add(ext_id)
        action = str(item.get("action", "upsert")).lower()

        if action == "delete":
            old_doc_id = new_doc_ids.pop(ext_id, None)
            new_hashes.pop(ext_id, None)
            if old_doc_id:
                delete_document_chunks(document_id=old_doc_id, workspace_id=ws_id_str)
                old_meta = await DocumentMetadata.get(PydanticObjectId(old_doc_id))
                if old_meta:
                    old_meta.is_deleted = True
                    await old_meta.save()
                deleted_count += 1
            continue

        content_str = str(item.get("content") or "")
        if not content_str.strip():
            continue

        item_hash = hashlib.sha256(content_str.encode("utf-8")).hexdigest()
        if new_hashes.get(ext_id) == item_hash and ext_id in new_doc_ids:
            skipped_unchanged += 1
            continue

        old_doc_id = new_doc_ids.get(ext_id)
        if old_doc_id:
            delete_document_chunks(document_id=old_doc_id, workspace_id=ws_id_str)
            doc_obj_id = PydanticObjectId(old_doc_id)
        else:
            doc_obj_id = PydanticObjectId()

        title = str(item.get("title") or ext_id)
        is_tabular = bool(item.get("is_tabular"))

        if is_tabular:
            raw_bytes = item.get("raw_bytes") or content_str.encode("utf-8")
            df = parse_tabular_bytes(raw_bytes, title)
            saved = save_structured_table(
                workspace_id=ws_id_str,
                dataset_id=str(doc_obj_id),
                df=df,
                filename=title,
            )
            existing_ds = await StructuredDataset.find_one(
                StructuredDataset.id == doc_obj_id,
                StructuredDataset.workspace_id == connector.workspace_id,
            )
            if existing_ds:
                existing_ds.columns = saved["columns"]
                existing_ds.numeric_columns = saved["numeric_columns"]
                existing_ds.row_count = saved["row_count"]
                existing_ds.summary_markdown = saved["summary_markdown"]
                existing_ds.content_hash = item_hash
                await existing_ds.save()
            else:
                await StructuredDataset(
                    id=doc_obj_id,
                    workspace_id=connector.workspace_id,
                    name=title.rsplit(".", 1)[0],
                    filename=title,
                    storage_path=saved["storage_path"],
                    columns=saved["columns"],
                    numeric_columns=saved["numeric_columns"],
                    row_count=saved["row_count"],
                    summary_markdown=saved["summary_markdown"],
                    source_type="connector_sync",
                    connector_id=str(connector.id),
                    document_id=str(doc_obj_id),
                    content_hash=item_hash,
                ).insert()

            schema_doc = build_structured_schema_document(
                workspace_id=ws_id_str,
                document_id=str(doc_obj_id),
                filename=title,
                summary_markdown=saved["summary_markdown"],
            )
            chunks = chunk_documents([schema_doc], inject_context=True, chunk_size=1200, chunk_overlap=0)
            source_type = "structured_dataset"
        else:
            lc_doc = Document(
                page_content=content_str,
                metadata={
                    "workspace_id": ws_id_str,
                    "document_id": str(doc_obj_id),
                    "source": title,
                    "title": title,
                    "type": "connector_sync",
                    "connector_id": str(connector.id),
                    "section": f"Live Connector ({connector.provider})",
                },
            )
            chunks = chunk_documents([lc_doc], inject_context=True)
            source_type = "connector_sync"

        chunk_cnt = len(chunks)
        if chunks:
            create_vector_store(chunks)
            total_chunks += chunk_cnt

        existing_meta = await DocumentMetadata.find_one(
            DocumentMetadata.id == doc_obj_id,
            DocumentMetadata.workspace_id == connector.workspace_id,
        )
        if existing_meta:
            existing_meta.filename = title
            existing_meta.file_size_bytes = len(content_str.encode("utf-8"))
            existing_meta.chunks_count = chunk_cnt
            existing_meta.summary = content_str[:240]
            existing_meta.content_hash = item_hash
            existing_meta.is_deleted = False
            await existing_meta.save()
        else:
            await DocumentMetadata(
                id=doc_obj_id,
                workspace_id=connector.workspace_id,
                filename=title,
                file_size_bytes=len(content_str.encode("utf-8")),
                mime_type=str(item.get("mime_type") or "text/plain"),
                chroma_collection_name=rag_settings.collection_name,
                chunks_count=chunk_cnt,
                summary=content_str[:240],
                source_type=source_type,
                external_id=ext_id,
                connector_id=str(connector.id),
                content_hash=item_hash,
            ).insert()

        new_hashes[ext_id] = item_hash
        new_doc_ids[ext_id] = str(doc_obj_id)
        added_or_updated += 1

    if purge_missing:
        stale_ids = [eid for eid in list(new_doc_ids.keys()) if eid not in seen_ext_ids]
        for eid in stale_ids:
            stale_doc_id = new_doc_ids.pop(eid, None)
            new_hashes.pop(eid, None)
            if stale_doc_id:
                delete_document_chunks(document_id=stale_doc_id, workspace_id=ws_id_str)
                delete_structured_dataset_file(ws_id_str, stale_doc_id)
                stale_meta = await DocumentMetadata.find_one(
                    DocumentMetadata.id == PydanticObjectId(stale_doc_id),
                    DocumentMetadata.workspace_id == connector.workspace_id,
                )
                if stale_meta:
                    stale_meta.is_deleted = True
                    await stale_meta.save()
                deleted_count += 1

    if added_or_updated > 0 or deleted_count > 0:
        invalidate_bm25_cache()

    connector.item_hashes = new_hashes
    connector.item_doc_ids = new_doc_ids
    connector.synced_items_count = len(new_doc_ids)
    connector.last_synced_at = _utc_now()
    connector.last_sync_status = "success"
    connector.last_sync_error = None
    await connector.save()

    return {
        "connector_id": str(connector.id),
        "provider": connector.provider,
        "status": "success",
        "added_or_updated": added_or_updated,
        "skipped_unchanged": skipped_unchanged,
        "deleted": deleted_count,
        "total_chunks_indexed": total_chunks,
        "total_tracked_items": len(new_doc_ids),
    }


async def run_connector_sync(
    connector: KnowledgeConnector,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Dispatches a live connector sync to the matching provider adapter."""
    provider = connector.provider.lower().strip()
    if provider == "web_url":
        if not connector.source_url:
            raise ValueError("web_url connector requires source_url.")
        res = await crawl_website_to_rag(
            workspace_id=str(connector.workspace_id),
            website_url=connector.source_url,
            http_client=http_client,
        )
        connector.last_synced_at = _utc_now()
        connector.last_sync_status = "success"
        connector.last_sync_error = None
        connector.synced_items_count = res.get("pages_crawled", 0)
        await connector.save()
        return {"connector_id": str(connector.id), "provider": provider, **res}

    if provider == "webhook_feed":
        return {
            "connector_id": str(connector.id),
            "provider": provider,
            "status": "awaiting_webhook_push",
            "total_tracked_items": len(connector.item_doc_ids or {}),
        }

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=20.0, follow_redirects=True)
    try:
        if provider == "notion":
            items = await _fetch_notion_items(connector, client)
        elif provider == "google_sheets":
            items = await _fetch_google_sheets_items(connector, client)
        elif provider == "google_drive":
            items = await _fetch_google_drive_items(connector, client)
        elif provider == "shopify":
            items = await _fetch_shopify_items(connector, client)
        else:
            raise ValueError(f"Unsupported connector provider: {connector.provider}")

        return await apply_incremental_sync(connector=connector, items=items, purge_missing=True)
    except Exception as exc:
        connector.last_synced_at = _utc_now()
        connector.last_sync_status = "error"
        connector.last_sync_error = str(exc)
        await connector.save()
        raise
    finally:
        if owns_client:
            await client.aclose()


async def delete_connector_and_chunks(connector: KnowledgeConnector) -> int:
    """Purges all ChromaDB chunks, structured tables, and metadata synced by a connector."""
    from app.rag.retrivar.retriver import invalidate_bm25_cache
    from app.rag.retrivar.vector_store import delete_document_chunks

    ws_id_str = str(connector.workspace_id)
    purged = 0
    for doc_id in (connector.item_doc_ids or {}).values():
        purged += delete_document_chunks(document_id=doc_id, workspace_id=ws_id_str)
        delete_structured_dataset_file(ws_id_str, doc_id)
        meta = await DocumentMetadata.find_one(
            DocumentMetadata.id == PydanticObjectId(doc_id),
            DocumentMetadata.workspace_id == connector.workspace_id,
        )
        if meta:
            meta.is_deleted = True
            await meta.save()

    if purged > 0:
        invalidate_bm25_cache()

    connector.is_deleted = True
    await connector.save()
    return purged


async def sync_due_connectors() -> int:
    """Periodic job helper: syncs enabled pull connectors whose interval has elapsed."""
    now = _utc_now()
    connectors = await KnowledgeConnector.find(
        KnowledgeConnector.enabled == True,
        KnowledgeConnector.is_deleted == False,
    ).to_list()
    synced = 0
    for conn in connectors:
        if conn.provider == "webhook_feed":
            continue
        if conn.last_synced_at is not None:
            last = conn.last_synced_at
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            if now - last < timedelta(minutes=conn.sync_interval_minutes):
                continue
        try:
            await run_connector_sync(conn)
            synced += 1
        except Exception as exc:
            logger.warning("Periodic sync failed for connector %s: %s", conn.id, exc)
    return synced
