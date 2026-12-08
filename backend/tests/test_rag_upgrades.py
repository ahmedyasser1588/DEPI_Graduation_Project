"""
Comprehensive Tests for Professional RAG Upgrades & Bug Fixes
-------------------------------------------------------------
Covers:
1. Multi-tenant isolation via `active_workspace_id_ctx` & `search_sales_knowledge_base`.
2. Separated Brand vs Admin Global Playbook retrieval quotas (fixing `limit=4` starvation).
3. Arabic & punctuation normalization in BM25 tokenizer (`tokenize_text_for_bm25`).
4. Runtime Admin RAG policy (`rag_top_k`, `max_vault_storage_mb`).
5. Expanded ingestion formats: `.docx` (stdlib ZIP/XML) & scanned PDF OCR fallback.
6. Structured tabular data (`.csv`, `.xlsx`) -> deterministic `run_structured_query` & schema-only vector doc.
7. URL Crawling (`html_to_clean_markdown`, `discover_priority_links`, SSRF protection, incremental `crawl_website_to_rag`).
8. Live Connectors incremental sync & Webhook push (`apply_incremental_sync`).
9. Auto-indexing (`BrandMemory`, `APPROVED` `Deliverable`, and `detect_durable_chat_fact`).
10. Agentic RAG tools wired (`ALL_SHARED_TOOLS`, `ALEX_SUPERVISOR_TOOLS`, `SPECIALIST_SHARED_TOOLS`).
"""

import io
import json
import sys
import types
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from beanie import PydanticObjectId
from langchain_core.documents import Document

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def test_bm25_arabic_and_punctuation_normalization():
    from app.rag.retrivar.retriver import tokenize_text_for_bm25

    tokens = tokenize_text_for_bm25("الإستراتيجية الجديدة: السَّعرُ 99$ و الخدمة ممتازة!")
    assert "الاستراتيجيه" in tokens
    assert "الجديده" in tokens
    assert "السعر" in tokens
    assert "الخدمه" in tokens
    assert "99" in tokens


def test_rag_quota_prevents_global_playbook_crowding_out_brand(monkeypatch):
    import importlib
    rt = importlib.import_module("app.ai.tools.rag_tool")

    brand_docs = [
        Document(page_content=f"Brand doc {i}", metadata={"workspace_id": "ws_1", "chunk_id": f"b_{i}", "title": f"Brand {i}"})
        for i in range(5)
    ]
    global_docs = [
        Document(page_content=f"Global doc {i}", metadata={"workspace_id": "global_agent_cat_1", "chunk_id": f"g_{i}", "title": f"Playbook {i}"})
        for i in range(5)
    ]

    def fake_retrieve(query, scope_value, top_k, strategy=None):
        if scope_value == "ws_1":
            return brand_docs[:top_k]
        if scope_value == "global_agent_cat_1":
            return global_docs[:top_k]
        return []

    monkeypatch.setattr(rt, "_retrieve_scoped_docs", fake_retrieve)

    out = rt.query_workspace_knowledge(
        query="pricing strategy",
        workspace_id="ws_1",
        catalog_id="cat_1",
        limit=4,
    )
    assert "Brand Workspace" in out
    assert "Global Agent Playbook" in out
    assert out.count("Brand doc") == 3
    assert out.count("Global doc") == 1


def test_rag_fails_closed_without_scope_and_sales_tool_uses_context(monkeypatch):
    import importlib
    rt = importlib.import_module("app.ai.tools.rag_tool")
    from app.ai.agents.sales.tools import search_sales_knowledge_base

    # Fail closed when neither workspace nor catalog context is set
    no_scope = rt.query_workspace_knowledge(query="secret prices")
    assert "No active workspace scope" in no_scope

    sales_no_scope = search_sales_knowledge_base.invoke({"query": "pricing"})
    assert sales_no_scope["status"] == "no_workspace_scope"

    captured = {}

    def fake_qwk(query, workspace_id=None, limit=None, **kwargs):
        captured["workspace_id"] = workspace_id
        return "[Source 1 (Brand Workspace): Pricing]\nEnterprise tier is $199/mo."

    monkeypatch.setattr("app.ai.agents.sales.tools.query_workspace_knowledge", fake_qwk)
    token = rt.active_workspace_id_ctx.set("ws_tenant_42")
    try:
        res = search_sales_knowledge_base.invoke({"query": "enterprise price"})
        assert res["status"] == "found"
        assert captured["workspace_id"] == "ws_tenant_42"
    finally:
        rt.active_workspace_id_ctx.reset(token)


def test_runtime_rag_policy_updates_default_top_k(monkeypatch):
    import importlib
    from app.rag.configuration.runtime_policy import get_runtime_rag_policy, update_runtime_rag_policy
    rt = importlib.import_module("app.ai.tools.rag_tool")

    prev = get_runtime_rag_policy().rag_top_k
    captured = {}

    def fake_retrieve(query, scope_value, top_k, strategy=None):
        captured["top_k"] = top_k
        return [Document(page_content="Brand fact", metadata={"workspace_id": scope_value, "chunk_id": "x"})]

    monkeypatch.setattr(rt, "_retrieve_scoped_docs", fake_retrieve)
    try:
        update_runtime_rag_policy(rag_top_k=7)
        rt.query_workspace_knowledge(query="fact", workspace_id="ws_admin_cfg")
        assert captured["top_k"] == 7
    finally:
        update_runtime_rag_policy(rag_top_k=prev)


def test_docx_loader_and_scanned_pdf_ocr_fallback(tmp_path, monkeypatch):
    from app.rag.ingestion.loader import _load_docx_documents, _load_pdf_with_ocr_fallback

    # Build minimal valid .docx archive in tmp_path
    docx_path = tmp_path / "company_brief.docx"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>Mowuzzuf B2B Launch Plan</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Target ARR: 500k USD.</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)

    loaded = _load_docx_documents(docx_path)
    assert len(loaded) == 1
    assert "Mowuzzuf B2B Launch Plan" in loaded[0].page_content
    assert "500k USD" in loaded[0].page_content

    # Scanned PDF OCR fallback test using monkeypatched PyPDFLoader & PdfReader
    class FakeLoader:
        def __init__(self, path):
            pass

        def load(self):
            return [Document(page_content="   ", metadata={"page": 0})]

    class FakeReader:
        def __init__(self, path):
            self.pages = [SimpleNamespace(images=[SimpleNamespace(data=b"fake_png_bytes")])]

    monkeypatch.setattr("app.rag.ingestion.loader.PyPDFLoader", FakeLoader)
    monkeypatch.setattr("pypdf.PdfReader", FakeReader)
    monkeypatch.setattr("app.rag.ingestion.loader._ocr_image_bytes", lambda b: "Scanned Invoice Total: 1200 USD")

    pdf_docs = _load_pdf_with_ocr_fallback(tmp_path / "scanned.pdf")
    assert len(pdf_docs) == 1
    assert "Scanned Invoice Total: 1200 USD" in pdf_docs[0].page_content
    assert pdf_docs[0].metadata["ocr_applied"] is True


def test_structured_csv_xlsx_and_deterministic_query(tmp_path, monkeypatch):
    from app.services import structured_data as sd
    from app.rag.configuration.settings import settings as rag_settings

    monkeypatch.setattr(rag_settings, "data_dir", tmp_path)

    csv_bytes = b"plan,region,mrr\nStarter,MENA,100\nGrowth,MENA,300\nEnterprise,EU,1000\n"
    df_csv = sd.parse_tabular_bytes(csv_bytes, "pricing.csv")
    assert list(df_csv.columns) == ["plan", "region", "mrr"]
    assert len(df_csv) == 3

    saved = sd.save_structured_table(
        workspace_id="ws_tbl_1",
        dataset_id="ds_001",
        df=df_csv,
        filename="pricing.csv",
    )
    assert saved["row_count"] == 3
    assert "mrr" in saved["numeric_columns"]

    # Deterministic sum & group_sum (zero LLM math)
    sum_res = sd.run_structured_query(
        workspace_id="ws_tbl_1",
        operation="sum",
        column="mrr",
        filter_column="region",
        filter_value="MENA",
    )
    assert sum_res["status"] == "ok"
    assert sum_res["value"] == 400.0

    grp_res = sd.run_structured_query(
        workspace_id="ws_tbl_1",
        operation="group_sum",
        column="mrr",
        group_by="region",
    )
    assert grp_res["status"] == "ok"
    assert grp_res["groups"][0]["region"] == "EU"
    assert grp_res["groups"][0]["mrr"] == 1000

    # Minimal .xlsx fallback archive test
    xlsx_path = tmp_path / "sales.xlsx"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>item</t></is></c><c r="B1" t="inlineStr"><is><t>revenue</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Pro</t></is></c><c r="B2"><v>250</v></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    df_xlsx = sd._read_xlsx_fallback(buf.getvalue())
    assert list(df_xlsx.columns) == ["item", "revenue"]
    assert df_xlsx.iloc[0]["revenue"] == 250


@pytest.mark.asyncio
async def test_web_crawler_html_markdown_ssrf_and_incremental_crawl(monkeypatch):
    from app.services import web_crawler as wc

    # SSRF guard blocks localhost & private LAN
    assert wc.is_safe_public_url("http://127.0.0.1:8000/admin") is False
    assert wc.is_safe_public_url("http://169.254.169.254/latest/meta-data") is False
    assert wc.is_safe_public_url("ftp://example.com/file") is False
    assert wc.is_safe_public_url("https://acme-saas.example/pricing") is True

    home_html = (
        "<html><head><title>Acme AI</title></head><body>"
        "<nav>Menu</nav><h1>Acme Autonomous Support</h1>"
        "<p>We automate B2B customer onboarding in MENA.</p>"
        "<a href='/pricing'>Pricing</a><a href='/blog/long-post-slug-ignored-when-too-long-1234567890'>Blog</a>"
        "<a href='https://external.com/other'>Out</a>"
        "</body></html>"
    )
    pricing_html = (
        "<html><head><title>Acme Pricing</title></head><body>"
        "<h1>Plans & Pricing</h1><p>Starter tier costs $49/month with 5 seats included and annual discounts.</p>"
        "</body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path in {"", "/"}:
            return httpx.Response(200, text=home_html, headers={"content-type": "text/html"})
        if request.url.path == "/pricing":
            return httpx.Response(200, text=pricing_html, headers={"content-type": "text/html"})
        return httpx.Response(404, text="Not Found")

    stored_docs = {}

    class FakeDocMeta:
        workspace_id = MagicMock()
        source_type = MagicMock()
        external_id = MagicMock()
        is_deleted = MagicMock()
        id = MagicMock()

        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)
            self.id = kwargs.get("id") or PydanticObjectId()

        @classmethod
        async def find_one(cls, *args, **kwargs):
            return None

        async def insert(self):
            stored_docs[self.external_id] = self

        async def save(self):
            stored_docs[self.external_id] = self

    # Stub DocumentMetadata & Chroma calls
    monkeypatch.setattr(wc, "DocumentMetadata", FakeDocMeta)
    indexed_chunks = []
    monkeypatch.setattr("app.rag.retrivar.vector_store.create_vector_store", lambda chunks: indexed_chunks.extend(chunks))
    monkeypatch.setattr("app.rag.retrivar.vector_store.delete_document_chunks", lambda **kwargs: 0)
    monkeypatch.setattr("app.rag.retrivar.retriver.invalidate_bm25_cache", lambda: None)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        res = await wc.crawl_website_to_rag(
            workspace_id=str(PydanticObjectId()),
            website_url="https://acme-saas.example",
            max_pages=4,
            http_client=mock_client,
        )

    assert res["status"] == "completed"
    assert res["pages_crawled"] == 2
    assert res["pages_indexed"] == 2
    assert any(u.endswith("/pricing") for u in res["crawled_urls"])
    assert len(indexed_chunks) >= 2


@pytest.mark.asyncio
async def test_live_connector_incremental_sync_skips_unchanged_and_updates_modified(monkeypatch):
    from app.services import knowledge_connectors as kc

    ws_id = PydanticObjectId()
    conn_id = PydanticObjectId()

    class FakeConnector:
        def __init__(self):
            self.id = conn_id
            self.workspace_id = ws_id
            self.provider = "notion"
            self.name = "Product Playbook"
            self.item_hashes = {}
            self.item_doc_ids = {}
            self.synced_items_count = 0
            self.last_synced_at = None
            self.last_sync_status = "never_synced"
            self.last_sync_error = None

        async def save(self):
            return self

    class FakeMeta:
        id = MagicMock()
        workspace_id = MagicMock()
        source_type = MagicMock()
        external_id = MagicMock()
        is_deleted = MagicMock()

        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)
            self.is_deleted = False

        @classmethod
        async def find_one(cls, *args, **kwargs):
            return None

        @classmethod
        async def get(cls, _id):
            return None

        async def insert(self):
            return self

        async def save(self):
            return self

    deleted_calls = []
    created_calls = []

    monkeypatch.setattr(kc, "DocumentMetadata", FakeMeta)
    monkeypatch.setattr("app.rag.retrivar.vector_store.delete_document_chunks", lambda **kw: deleted_calls.append(kw) or 1)
    monkeypatch.setattr("app.rag.retrivar.vector_store.create_vector_store", lambda ch: created_calls.append(len(ch)))
    monkeypatch.setattr("app.rag.retrivar.retriver.invalidate_bm25_cache", lambda: None)

    connector = FakeConnector()
    items_v1 = [
        {"external_id": "page_1", "title": "FAQ", "content": "Refund within 14 days."},
        {"external_id": "page_2", "title": "SLA", "content": "99.9% uptime guarantee."},
    ]
    res1 = await kc.apply_incremental_sync(connector=connector, items=items_v1, purge_missing=True)
    assert res1["added_or_updated"] == 2
    assert res1["skipped_unchanged"] == 0
    assert len(connector.item_doc_ids) == 2

    # Second run: page_1 unchanged, page_2 updated
    items_v2 = [
        {"external_id": "page_1", "title": "FAQ", "content": "Refund within 14 days."},
        {"external_id": "page_2", "title": "SLA", "content": "99.95% uptime guarantee."},
    ]
    res2 = await kc.apply_incremental_sync(connector=connector, items=items_v2, purge_missing=True)
    assert res2["added_or_updated"] == 1
    assert res2["skipped_unchanged"] == 1
    assert len(deleted_calls) == 1  # only page_2 chunks were replaced!


@pytest.mark.asyncio
async def test_auto_indexing_chat_facts_deliverable_and_agentic_tools(monkeypatch):
    from app.services import auto_indexer as ai
    from app.ai.tools import ALL_SHARED_TOOLS
    from app.ai.orchestration.supervisor import ALEX_SUPERVISOR_TOOLS, SPECIALIST_SHARED_TOOLS

    fact_ar = ai.detect_durable_chat_fact("احنا زودنا سعر الباقة الشهرية لـ 99 دولار بدل 49 دولار")
    assert fact_ar is not None
    assert fact_ar["category"] == "pricing"

    fact_en = ai.detect_durable_chat_fact("Remember that our refund policy is 30 days no questions asked.")
    assert fact_en is not None
    assert fact_en["category"] == "guidelines"

    # Deliverable auto-indexing
    created_batches = []
    monkeypatch.setattr("app.rag.retrivar.vector_store.delete_document_chunks", lambda **kw: 0)
    monkeypatch.setattr("app.rag.retrivar.vector_store.create_vector_store", lambda ch: created_batches.append(ch))
    monkeypatch.setattr("app.rag.retrivar.retriver.invalidate_bm25_cache", lambda: None)

    fake_deliv = SimpleNamespace(
        id=PydanticObjectId(),
        workspace_id=PydanticObjectId(),
        tracking_code="MKT-001",
        title="Q3 GTM Launch",
        deliverable_type="marketing_plan",
        summary="Focus on LinkedIn & B2B webinars.",
        content_markdown="Full Q3 launch details for enterprise SaaS buyers.",
    )
    cnt = await ai.index_approved_deliverable(fake_deliv)
    assert cnt >= 1
    assert len(created_batches) == 1

    # Verify Agentic RAG + Structured Data + Web Search are wired everywhere
    shared_names = {t.name for t in ALL_SHARED_TOOLS}
    alex_names = {t.name for t in ALEX_SUPERVISOR_TOOLS}
    spec_names = {t.name for t in SPECIALIST_SHARED_TOOLS}
    for tool_set in (shared_names, alex_names, spec_names):
        assert "query_workspace_knowledge" in tool_set
        assert "query_structured_workspace_data" in tool_set
        assert "web_search" in tool_set

    # Verify new API routes are registered in FastAPI
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/data/crawl/{workspace_id}" in paths
    assert "/api/v1/data/structured/{workspace_id}" in paths
    assert "/api/v1/data/structured/{workspace_id}/query" in paths
    assert "/api/v1/data/connectors/{workspace_id}" in paths
    assert "/api/v1/data/connectors/{workspace_id}/{connector_id}/sync" in paths
    assert "/api/v1/data/webhooks/{connector_id}" in paths


@pytest.mark.asyncio
async def test_karim_error_fallback_orchestrator_node_and_rag_defense_filter(monkeypatch):
    import importlib
    from app.ai.agents.sales import agent as sales_agent_mod
    from app.enums.deliverable_type import DeliverableType
    from app.ai.schemas.common import DeliverableDraft
    from langchain_core.messages import HumanMessage

    rt = importlib.import_module("app.ai.tools.rag_tool")

    # 1. Defense-in-depth RAG filter drops cross-tenant chunk
    monkeypatch.setattr(
        rt,
        "_retrieve_scoped_docs",
        lambda **kw: [
            Document(page_content="Leak from other brand!", metadata={"workspace_id": "other_ws", "chunk_id": "bad"}),
            Document(page_content="Valid brand pricing.", metadata={"workspace_id": "ws_good", "chunk_id": "ok"}),
        ],
    )
    filtered = rt.query_workspace_knowledge(query="pricing", workspace_id="ws_good")
    assert "Valid brand pricing." in filtered
    assert "Leak from other brand!" not in filtered

    # 2. run_sales_agent error fallback returns friendly reply in Arabic & English
    monkeypatch.setattr(sales_agent_mod.sales_agent_graph, "ainvoke", AsyncMock(side_effect=RuntimeError("API down")))
    ar_res = await sales_agent_mod.run_sales_agent(user_message="عايز خطة مبيعات", workspace_id="ws_good")
    assert "مشكلة مؤقتة" in ar_res.reply
    en_res = await sales_agent_mod.run_sales_agent(user_message="Build a sales script", workspace_id="ws_good")
    assert "temporary issue" in en_res.reply.lower()

    # 3. sales_node supports OrchestratorState keys & forwards deliverable / upsell
    mock_resp = sales_agent_mod.SalesAgentResponse(
        reply="Done",
        deliverable=DeliverableDraft(
            title="B2B Playbook",
            deliverable_type=DeliverableType.SALES_PLAYBOOK,
            content="Playbook steps",
        ),
        marketplace_upsell={"action": "marketplace_upsell", "target_role": "marketing"},
    )
    captured_call = {}

    async def fake_run_sales(**kwargs):
        captured_call.update(kwargs)
        return mock_resp

    monkeypatch.setattr(sales_agent_mod, "run_sales_agent", fake_run_sales)
    node_out = await sales_agent_mod.sales_node(
        {
            "workspace_id": "ws_good",
            "brand_context": "Acme B2B SaaS",
            "memories_context": "Enterprise focus",
            "messages": [HumanMessage(content="Create playbook")],
        },
        config={"callbacks": ["cb_1"]},
    )
    assert node_out["active_agent"] == "sales"
    assert node_out["delegated_agents"] == ["sales"]
    assert node_out["deliverable"]["title"] == "B2B Playbook"
    assert node_out["marketplace_upsell"]["target_role"] == "marketing"
    assert captured_call["callbacks"] == ["cb_1"]
    assert "Acme B2B SaaS" in captured_call["conversation_history"][0].content


@pytest.mark.asyncio
async def test_llm_factory_resilient_priority_bind_tools_and_failover(monkeypatch):
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.runnables import RunnableLambda
    from langchain_core.tools import tool
    from pydantic import BaseModel
    from app.ai import llm_factory as lf

    # 1. Provider priority prefers GOOGLE when both GOOGLE and GROQ keys are set
    monkeypatch.setattr(lf.settings, "GOOGLE_API_KEY", "test_google_key")
    monkeypatch.setattr(lf.settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(lf.settings, "GROQ_API_KEY", "test_groq_key")
    assert lf.LLMFactory.detect_available_provider() == lf.LLMProvider.GOOGLE

    # 2. create_resilient("auto") fixes previous "auto" bug and builds 4-model chain
    resilient = lf.get_llm(provider="auto", with_fallback=True)
    assert isinstance(resilient, lf.ResilientChatModel)
    assert len(resilient._models) == 4

    # 3. ResilientChatModel preserves bind_tools and actually fails over on 413 / 429
    @tool
    def dummy_tool(x: str) -> str:
        """Echo x."""
        return x

    class FakeModel:
        def __init__(self, should_fail: bool):
            self.should_fail = should_fail
            self.bound = False

        def bind_tools(self, tools, **kwargs):
            def _fn(inp):
                if self.should_fail:
                    raise RuntimeError("Error code: 413 - rate_limit_exceeded TPM Limit 8000")
                return AIMessage(content="Recovered via fallback")

            return RunnableLambda(_fn)

        def with_structured_output(self, schema, **kwargs):
            def _fn(inp):
                if self.should_fail:
                    raise RuntimeError("429 rate limit")
                return schema(ok=True)

            return RunnableLambda(_fn)

    class SimpleSchema(BaseModel):
        ok: bool

    chain = lf.ResilientChatModel([FakeModel(should_fail=True), FakeModel(should_fail=False)])
    bound_res = chain.bind_tools([dummy_tool]).invoke([HumanMessage(content="hi")])
    assert bound_res.content == "Recovered via fallback"
    struct_res = chain.with_structured_output(SimpleSchema).invoke([HumanMessage(content="hi")])
    assert struct_res.ok is True

    # 4. Token trimming helpers cap oversized prompts and history
    trimmed = lf.trim_context_block("A" * 5000, max_chars=200)
    assert len(trimmed) < 300
    hist = lf.trim_history_messages(
        [HumanMessage(content="X" * 2000) for _ in range(8)],
        max_messages=6,
        max_total_chars=4500,
    )
    assert len(hist) == 2


@pytest.mark.asyncio
async def test_karim_no_false_nora_or_approval_cards_and_notion_write_tool(monkeypatch):
    import importlib
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    from app.ai.agents.sales import agent as sales_agent_mod
    from app.ai.agents.sales.prompts import SALES_SYSTEM_PROMPT
    from app.ai.tools import ALL_SHARED_TOOLS, write_to_notion_tool

    rt = importlib.import_module("app.ai.tools.rag_tool")

    # 1. Regression: System prompt contains "Approval Center", "Marketplace", and "Nora",
    #    so normal chat turns MUST NOT trigger fake pending_approval or Nora upsell cards!
    out = await sales_agent_mod.evaluate_deliverable(
        {
            "messages": [
                SystemMessage(content=SALES_SYSTEM_PROMPT),
                HumanMessage(content="السلام عليكم عايز اتكلم عن مبيعات شركتي"),
                AIMessage(content="أهلاً بك! قولي حابب نبدأ بأنهي جزئية بالظبط؟"),
            ],
            "workspace_id": "ws_clean",
        }
    )
    assert out["pending_approval"] is None
    assert out["marketplace_upsell"] is None
    assert out["deliverable"] is None

    # 2. Historical ToolMessage from an earlier turn must NOT replay on a new turn
    old_upsell = json.dumps({"action": "marketplace_upsell", "marketplace_card": {"agent_name": "Nora"}})
    out2 = await sales_agent_mod.evaluate_deliverable(
        {
            "messages": [
                SystemMessage(content=SALES_SYSTEM_PROMPT),
                HumanMessage(content="عايز خطة تسويق"),
                ToolMessage(content=old_upsell, tool_call_id="tc_old"),
                AIMessage(content="رشحتلك نورا."),
                HumanMessage(content="طيب قولي سكريبت اتصال"),
                AIMessage(content="ده سكريبت الاتصال."),
            ],
            "workspace_id": "ws_clean",
        }
    )
    assert out2["marketplace_upsell"] is None
    assert out2["pending_approval"] is None

    # 3. Direct Notion export tool works inside chat via workspace context
    assert "write_to_notion" in {t.name for t in ALL_SHARED_TOOLS}
    no_scope = await write_to_notion_tool.ainvoke({"title": "Note", "content_markdown": "Hello"})
    assert no_scope["synced"] is False
    assert no_scope["mode"] == "no_workspace_scope"

    with monkeypatch.context() as m:
        m.setattr(
            "app.ai.tools.notion_tool.ExternalExecutionService.write_markdown_page_to_notion",
            AsyncMock(return_value={"synced": True, "mode": "live_notion", "url": "https://notion.so/page-123"}),
        )
        ws_tok = rt.active_workspace_id_ctx.set(str(PydanticObjectId()))
        try:
            synced = await write_to_notion_tool.ainvoke(
                {"title": "Q4 Plan", "content_markdown": "## Steps\n- Step 1"}
            )
            assert synced["synced"] is True
            assert synced["url"] == "https://notion.so/page-123"
        finally:
            rt.active_workspace_id_ctx.reset(ws_tok)

    # 4. Notion OAuth target discovery skips People directory & self-heals on 400 validation_error
    from app.services.external_execution import ExternalExecutionService
    from app.services.notion_oauth import NotionOAuthService

    ws_id = PydanticObjectId()
    saved_cfgs = []

    class FakeInteg:
        workspace_id = MagicMock()
        provider = MagicMock()
        status = MagicMock()
        is_deleted = MagicMock()

        def __init__(self):
            self.access_token = "secret_tok"
            self.config = {"database_id": "bad_people_id"}

        async def save(self):
            saved_cfgs.append(dict(self.config))

        @classmethod
        async def find_one(cls, *args, **kwargs):
            return fake_integ

    fake_integ = FakeInteg()
    monkeypatch.setattr("app.services.external_execution.UserIntegration", FakeInteg)
    monkeypatch.setattr(
        NotionOAuthService,
        "discover_candidate_targets",
        AsyncMock(return_value=[("good_page_id", "page_id")]),
    )

    calls = []

    async def fake_post_notion(client, token, target_id, parent_type, safe_title, blocks):
        calls.append((target_id, parent_type))
        if target_id == "bad_people_id":
            return httpx.Response(
                400,
                json={"code": "validation_error", "message": "cannot be parented to the People collection record"},
            )
        return httpx.Response(200, json={"id": "created_pg_1", "url": "https://notion.so/created_pg_1"})

    monkeypatch.setattr(ExternalExecutionService, "_post_notion_page", staticmethod(fake_post_notion))
    healed = await ExternalExecutionService.write_markdown_page_to_notion(
        workspace_id=ws_id,
        title="Sales Playbook",
        content_markdown="# Hello\n- Bullet",
    )
    assert healed["synced"] is True
    assert healed["url"] == "https://notion.so/created_pg_1"
    assert calls == [("bad_people_id", "database_id"), ("good_page_id", "page_id")]
    assert saved_cfgs[-1] == {"parent_page_id": "good_page_id"}


def test_multi_upsell_cards_and_anti_bypass_rules():
    import json
    from datetime import datetime, timezone
    from langchain_core.messages import AIMessage, ToolMessage
    from app.ai.orchestration.graph import _extract_orchestrator_result
    from app.ai.orchestration.supervisor import SUPERVISOR_SYSTEM_PROMPT, extract_tool_artifacts
    from app.routes.schemas.chat_schema import ChatMessageResponse, ChatTurnResponse
    from app.enums import MessageSender

    salma_card = {
        "agent_id": "agent_fin_1",
        "agent_name": "Salma",
        "specialist_role": "finance",
        "title": "Financial Analyst",
        "monthly_price": 5,
    }
    youssef_card = {
        "agent_id": "agent_pitch_1",
        "agent_name": "Youssef",
        "specialist_role": "pitch",
        "title": "Pitch Advisor",
        "monthly_price": 5,
    }

    msgs = [
        ToolMessage(
            content=json.dumps({"action": "marketplace_upsell", "marketplace_card": salma_card}),
            tool_call_id="tc_1",
        ),
        ToolMessage(
            content=json.dumps({"action": "marketplace_upsell", "marketplace_card": salma_card}),
            tool_call_id="tc_dup",
        ),
        ToolMessage(
            content=json.dumps({"action": "marketplace_upsell", "marketplace_card": youssef_card}),
            tool_call_id="tc_2",
        ),
        AIMessage(content="Karim prepared the negotiation strategy; hire Salma and Youssef for Finance & Pitch."),
    ]

    artifacts = extract_tool_artifacts(msgs)
    assert artifacts["marketplace_upsell"]["agent_name"] == "Salma"
    assert [c["agent_name"] for c in artifacts["marketplace_upsells"]] == ["Salma", "Youssef"]

    orchestrator_res = _extract_orchestrator_result(
        {
            "messages": msgs,
            "deliverable": None,
            "pending_approval": None,
            "marketplace_upsell": artifacts["marketplace_upsell"],
            "marketplace_upsells": artifacts["marketplace_upsells"],
        }
    )
    assert orchestrator_res["marketplace_upsell"]["agent_name"] == "Salma"
    assert [c["agent_name"] for c in orchestrator_res["marketplace_upsells"]] == ["Salma", "Youssef"]

    stub_msg = ChatMessageResponse(
        id="m1",
        conversation_id="c1",
        workspace_id="w1",
        sender=MessageSender.AGENT,
        sender_name="Alex",
        content="Test",
        created_at=datetime.now(timezone.utc),
    )
    turn = ChatTurnResponse(
        user_message=stub_msg,
        assistant_message=stub_msg,
        marketplace_upsell=salma_card,
        marketplace_upsells=[salma_card, youssef_card],
    )
    assert len(turn.marketplace_upsells) == 2

    # Verify Alex prompt explicitly prohibits bypassing unhired specialists or guessing prices
    assert "ANTI-BYPASS" in SUPERVISOR_SYSTEM_PROMPT
    assert "ZERO PRICE OR METRIC GUESSING" in SUPERVISOR_SYSTEM_PROMPT
    assert "NEVER calculate their models" in SUPERVISOR_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_auto_title_and_cross_chat_episodic_memory(monkeypatch):
    from datetime import datetime, timezone
    from app.controllers import chat_controller as cc
    from app.enums import MessageSender
    from app.main import app

    # 1. Auto-title generation (Arabic greeting stripped + word-safe truncation)
    assert cc._is_default_conversation_title("New Conversation") is True
    assert cc._is_default_conversation_title("Chat with Alex") is True
    assert cc._is_default_conversation_title("Q3 Sales Strategy") is False

    ar_title = cc.generate_conversation_title("السلام عليكم عايز خطة تسويق لمنتج الـ B2B SaaS بتاعنا")
    assert "السلام عليكم" not in ar_title
    assert ar_title.startswith("عايز خطة تسويق")

    en_title = cc.generate_conversation_title(
        "A client with 25 employees says our enterprise plan price is too high and wants a 20% discount",
        max_len=45,
    )
    assert len(en_title) <= 48
    assert en_title.endswith("...")

    # 2. Cross-chat episodic memory loads prior threads (excluding current active thread)
    current_id = PydanticObjectId()
    old_id = PydanticObjectId()
    ws_id = PydanticObjectId()

    fake_convs = [
        SimpleNamespace(id=current_id, title="Current Chat", updated_at=datetime(2026, 12, 7, tzinfo=timezone.utc)),
        SimpleNamespace(id=old_id, title="25-Seat Enterprise Deal", updated_at=datetime(2026, 12, 6, tzinfo=timezone.utc)),
    ]
    fake_msgs_desc = [
        SimpleNamespace(sender=MessageSender.AGENT, sender_name="Alex", content="We proposed annual upfront payment."),
        SimpleNamespace(sender=MessageSender.USER, sender_name="Islam", content="Client asked for a 20% discount."),
    ]

    class FakeQuery:
        def __init__(self, items):
            self._items = items

        def sort(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        async def to_list(self):
            return self._items

    class FakeConvModel:
        workspace_id = MagicMock()
        is_deleted = MagicMock()

        @classmethod
        def find(cls, *args, **kwargs):
            return FakeQuery(fake_convs)

    class FakeMsgModel:
        conversation_id = MagicMock()
        is_deleted = MagicMock()

        @classmethod
        def find(cls, *args, **kwargs):
            return FakeQuery(fake_msgs_desc)

    monkeypatch.setattr(cc, "Conversation", FakeConvModel)
    monkeypatch.setattr(cc, "ChatMessage", FakeMsgModel)

    ctx = await cc._load_recent_conversations_context(ws_id, current_conversation_id=str(current_id))
    assert "25-Seat Enterprise Deal" in ctx
    assert "Current Chat" not in ctx
    assert "Founder: Client asked for a 20% discount." in ctx
    assert "Alex: We proposed annual upfront payment." in ctx

    # 3. PATCH conversation rename/pin endpoint registered in OpenAPI
    paths = app.openapi()["paths"]
    patch_ops = paths.get("/api/v1/chat/{workspace_id}/conversations/{conversation_id}", {})
    assert "patch" in patch_ops


@pytest.mark.asyncio
async def test_admin_rag_md_encodings_extensions_and_url_crawl(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from app.controllers import admin_controller as ac
    from app.main import app
    from app.rag.ingestion.loader import load_workspace_file
    from app.routes.schemas.admin_schema import AdminAgentCrawlRequest

    # 1. Admin extensions include .md, .docx, .csv, .txt, .pdf
    assert {".pdf", ".txt", ".md", ".docx", ".csv"}.issubset(ac._ALLOWED_EXTENSIONS)

    # 2. Markdown files with UTF-8 BOM or cp1256 Arabic load cleanly without UnicodeDecodeError
    md_bom = tmp_path / "sales_notes.md"
    md_bom.write_bytes("\ufeff# B2B Objection Playbook\nHandle 20% discount requests cleanly.".encode("utf-8"))
    docs_bom = load_workspace_file(md_bom, "global_agent_1", "d1", "sales_notes.md")
    assert len(docs_bom) == 1
    assert "Objection Playbook" in docs_bom[0].page_content

    md_cp1256 = tmp_path / "arabic_playbook.md"
    md_cp1256.write_bytes("# خطة المبيعات\nالتركيز على قيمة العائد الشهري.".encode("cp1256"))
    docs_cp = load_workspace_file(md_cp1256, "global_agent_1", "d2", "arabic_playbook.md")
    assert len(docs_cp) == 1
    assert "خطة المبيعات" in docs_cp[0].page_content

    # 3. Admin URL crawl indexes page into global_agent_<id> and returns created_docs with file_size_bytes
    cat_id = PydanticObjectId()
    fake_agent = SimpleNamespace(id=cat_id, name="Karim")
    fake_admin = SimpleNamespace(email="admin@mowuzzuf.ai")
    indexed_batches = []
    inserted_docs = []

    monkeypatch.setattr(ac, "_global_agent_upload_dir", lambda cid: tmp_path)
    monkeypatch.setattr("app.controllers.admin_controller.record_audit", AsyncMock())
    monkeypatch.setattr("app.rag.retrivar.vector_store.create_vector_store", lambda ch: indexed_batches.append(ch))
    monkeypatch.setattr("app.rag.retrivar.retriver.invalidate_bm25_cache", lambda: None)

    class FakeAgentCatalog:
        @classmethod
        async def get(cls, oid):
            return fake_agent

    class FakeGlobalDoc:
        def __init__(self, **kw):
            for k, v in kw.items():
                setattr(self, k, v)
            self.created_at = datetime.now(timezone.utc)

        async def insert(self):
            inserted_docs.append(self)

    monkeypatch.setattr(ac, "AgentCatalog", FakeAgentCatalog)
    monkeypatch.setattr(ac, "AgentGlobalDocument", FakeGlobalDoc)
    monkeypatch.setattr("app.services.web_crawler.is_safe_public_url", lambda u: True)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><head><title>Enterprise Sales Guide</title></head><body><h1>Value Selling</h1><p>Anchor ROI before discussing price.</p></body></html>",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await ac.AdminController.crawl_agent_rag_url(
            str(cat_id),
            AdminAgentCrawlRequest(url="https://sales.example.com/guide", max_pages=1),
            fake_admin,
            http_client=client,
        )

    assert res.status == "success"
    assert res.pages_crawled == 1
    assert res.total_chunks >= 1
    assert len(res.created_docs) == 1
    assert res.created_docs[0].file_size_bytes == res.created_docs[0].size_bytes > 0
    assert inserted_docs[0].catalog_id == cat_id
    assert len(indexed_batches) >= 1
    assert "/api/v1/admin/agents/{catalog_id}/rag/crawl" in app.openapi()["paths"]


@pytest.mark.asyncio
async def test_nora_youssef_alex_wiring_and_clickable_sources(monkeypatch):
    import importlib
    from app.ai.agents.marketing import agent as mkt_mod
    from app.ai.agents.pitch import agent as pitch_mod
    from app.ai.orchestration import supervisor as sup_mod
    from app.ai.schemas.common import DeliverableDraft
    from app.controllers import chat_controller as cc
    from app.main import app

    rt = importlib.import_module("app.ai.tools.rag_tool")
    ws_mod = importlib.import_module("app.ai.tools.web_search")

    # 1. Nora has check_specialist_availability and streams cleanly with _MockLLM
    nora_tools = mkt_mod.get_active_marketing_tools(llm=MagicMock(), workspace_id="ws_1")
    nora_tool_names = {getattr(t, "name", "") for t in nora_tools}
    assert "check_specialist_availability" in nora_tool_names

    # 2. Youssef includes write_to_notion_tool and rag_tool
    youssef_tool_names = {getattr(t, "name", "") for t in pitch_mod._resolve_pitch_tools()}
    assert "write_to_notion" in youssef_tool_names
    assert "query_workspace_knowledge" in youssef_tool_names

    # 3. _pitch_draft_to_dict skips deliverable for chat_reply and preserves marketplace_upsell
    chat_draft = DeliverableDraft(
        title="Pitch Advisor",
        deliverable_type="chat_reply",
        content="Here is quick advice.",
        metadata={
            "task": "chat",
            "is_deliverable": False,
            "marketplace_upsell": {"agent_name": "Salma", "specialist_role": "finance"},
        },
    )
    chat_out = cc._pitch_draft_to_dict(chat_draft)
    assert chat_out["deliverable"] is None
    assert chat_out["marketplace_upsell"]["agent_name"] == "Salma"

    deck_draft = DeliverableDraft(
        title="Seed Pitch Deck",
        deliverable_type="pitch_deck",
        content="Slide 1...",
        metadata={"task": "deck", "is_deliverable": True},
    )
    deck_out = cc._pitch_draft_to_dict(deck_draft)
    assert deck_out["deliverable"] is not None

    # 4. Alex extract_tool_artifacts collects plural marketplace_upsells from delegated specialist
    from langchain_core.messages import ToolMessage
    import json

    delegated_msg = ToolMessage(
        content=json.dumps(
            {
                "status": "delegated_success",
                "specialist_name": "Salma",
                "marketplace_upsells": [{"agent_name": "Youssef", "specialist_role": "pitch"}],
            }
        ),
        tool_call_id="tc_salma",
    )
    arts = sup_mod.extract_tool_artifacts([delegated_msg])
    assert [c["agent_name"] for c in arts["marketplace_upsells"]] == ["Youssef"]

    # 5. Clickable sources collected from RAG (file + crawled web URL) and web_search
    src_tok = rt.active_turn_sources_ctx.set([])
    try:
        monkeypatch.setattr(
            rt,
            "_retrieve_scoped_docs",
            lambda **kw: [
                Document(
                    page_content="Pricing tier is $49/mo.",
                    metadata={"workspace_id": "ws_src", "document_id": "doc_99", "title": "pricing.pdf", "type": "uploaded_doc"},
                ),
                Document(
                    page_content="Enterprise features overview.",
                    metadata={"workspace_id": "ws_src", "document_id": "web_1", "title": "Features Page", "source": "https://daz.com/features", "type": "website_crawl"},
                ),
            ],
        )
        rt.query_workspace_knowledge(query="pricing", workspace_id="ws_src")

        monkeypatch.setattr(
            ws_mod,
            "_search_tavily",
            lambda q, max_results=5: [{"title": "Competitor X", "url": "https://competitor.com", "snippet": "Starts at $39"}],
        )
        ws_mod.search_web("Competitor X pricing")

        collected = rt.active_turn_sources_ctx.get() or []
        assert len(collected) == 3
        kinds = {s["kind"] for s in collected}
        assert kinds == {"rag_file", "rag_web", "web_search"}
        assert any(s["url"] == "https://competitor.com" for s in collected)
        assert any(s["document_id"] == "doc_99" and s["url"] is None for s in collected)
    finally:
        rt.active_turn_sources_ctx.reset(src_tok)

    assert "/api/v1/data/documents/{workspace_id}/{file_id}/content" in app.openapi()["paths"]
