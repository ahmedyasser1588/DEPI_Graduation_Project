import logging
import re
from functools import lru_cache
from typing import List, Optional, Dict, Any
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from pydantic import Field

from app.rag.retrivar.vector_store import get_vector_store
from app.rag.configuration.settings import settings

logger = logging.getLogger(__name__)

_ARABIC_DIACRITICS_RE = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670]")
_TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06ff_]+", re.IGNORECASE)


def tokenize_text_for_bm25(text: str) -> List[str]:
    """
    Normalizes Arabic/English text and strips punctuation so BM25 lexical matching
    works reliably for Arabic script variants and punctuated technical terms.
    """
    if not text:
        return []
    normalized = _ARABIC_DIACRITICS_RE.sub("", text.lower())
    normalized = (
        normalized.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ٱ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    return _TOKEN_RE.findall(normalized)


# ---------------------------------------------------------------------------
# Cross-Encoder Reranker
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def get_cross_encoder(model_name: str):
    """Lazily loads and caches the Cross-Encoder reranker model."""
    try:
        from sentence_transformers import CrossEncoder
        logger.info(f"Loading Cross-Encoder model: {model_name}")
        return CrossEncoder(model_name)
    except Exception as e:
        logger.warning(f"Could not load CrossEncoder ({e}). Falling back to vector search.")
        return None


def rerank_documents(
    query: str,
    documents: List[Document],
    top_k: int = 5,
    model_name: Optional[str] = None
) -> List[Document]:
    """Reranks candidate documents using a Cross-Encoder for maximum relevance."""
    if not documents:
        return []

    model_name = model_name or settings.reranker_model_name
    cross_encoder = get_cross_encoder(model_name)

    if cross_encoder is None:
        return documents[:top_k]

    pairs = [[query, doc.page_content] for doc in documents]
    scores = cross_encoder.predict(pairs)

    scored_docs = []
    for doc, score in zip(documents, scores):
        doc.metadata["rerank_score"] = float(score)
        scored_docs.append((doc, float(score)))

    scored_docs.sort(key=lambda x: x[1], reverse=True)
    return [doc for doc, _ in scored_docs[:top_k]]


# ---------------------------------------------------------------------------
# BM25 Keyword Search Engine
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def get_bm25_index():
    """Builds and caches a BM25 index over all documents stored in ChromaDB."""
    try:
        from rank_bm25 import BM25Okapi
        vs = get_vector_store()
        data = vs.get()

        raw_texts = data.get("documents", [])
        metadatas = data.get("metadatas", [])

        if not raw_texts:
            return None, []

        documents = [
            Document(page_content=text, metadata=meta or {})
            for text, meta in zip(raw_texts, metadatas)
        ]

        tokenized_corpus = [tokenize_text_for_bm25(doc.page_content) for doc in documents]
        bm25 = BM25Okapi(tokenized_corpus)
        return bm25, documents
    except Exception as e:
        logger.warning(f"Could not initialize BM25 index: {e}")
        return None, []


def invalidate_bm25_cache() -> None:
    """Clears the cached BM25 index after new documents are ingested or deleted."""
    get_bm25_index.cache_clear()


def _matches_metadata_filter(
    doc_metadata: Dict[str, Any],
    metadata_filter: Optional[Dict[str, Any]],
) -> bool:
    """Evaluates Chroma-style metadata filters (exact, $in, $and, $or) for BM25."""
    if not metadata_filter:
        return True
    for key, expected in metadata_filter.items():
        if key == "$and" and isinstance(expected, list):
            if not all(_matches_metadata_filter(doc_metadata, sub) for sub in expected):
                return False
        elif key == "$or" and isinstance(expected, list):
            if not any(_matches_metadata_filter(doc_metadata, sub) for sub in expected):
                return False
        elif isinstance(expected, dict):
            actual = doc_metadata.get(key)
            if "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            elif "$eq" in expected:
                if actual != expected["$eq"]:
                    return False
            elif "$ne" in expected:
                if actual == expected["$ne"]:
                    return False
            elif actual != expected:
                return False
        else:
            if doc_metadata.get(key) != expected:
                return False
    return True


def bm25_search(
    query: str,
    top_k: int = 15,
    metadata_filter: Optional[Dict[str, Any]] = None
) -> List[Document]:
    """Performs exact keyword matching using the BM25 algorithm."""
    bm25, documents = get_bm25_index()
    if not bm25 or not documents:
        return []

    tokenized_query = tokenize_text_for_bm25(query)
    if not tokenized_query:
        return []
    scores = bm25.get_scores(tokenized_query)

    scored_results = []
    for idx, score in enumerate(scores):
        if score > 0:
            doc = documents[idx]
            if metadata_filter and not _matches_metadata_filter(doc.metadata, metadata_filter):
                continue
            scored_results.append((doc, score))

    scored_results.sort(key=lambda x: x[1], reverse=True)
    return [doc for doc, _ in scored_results[:top_k]]


# ---------------------------------------------------------------------------
# Reciprocal Rank Fusion (RRF)
# ---------------------------------------------------------------------------
def reciprocal_rank_fusion(
    doc_lists: List[List[Document]],
    c: int = 60,
    top_k: int = 15
) -> List[Document]:
    """Fuses and deduplicates ranked lists from multiple retrievers using RRF."""
    rrf_scores: Dict[str, float] = {}
    doc_map: Dict[str, Document] = {}

    for doc_list in doc_lists:
        for rank, doc in enumerate(doc_list, start=1):
            doc_id = doc.metadata.get("chunk_id") or doc.page_content[:100]
            doc_map[doc_id] = doc
            if doc_id not in rrf_scores:
                rrf_scores[doc_id] = 0.0
            rrf_scores[doc_id] += 1.0 / (c + rank)

    sorted_ids = sorted(rrf_scores.keys(), key=lambda k: rrf_scores[k], reverse=True)
    return [doc_map[doc_id] for doc_id in sorted_ids[:top_k]]


# ---------------------------------------------------------------------------
# Advanced Retriever Class
# ---------------------------------------------------------------------------
class AdvancedRAGRetriever(BaseRetriever):
    """Production-grade Retriever supporting Hybrid (BM25 + Dense + RRF), Rerank, MMR, and Similarity."""

    strategy: str = Field(default_factory=lambda: settings.retrieval_strategy)
    top_k: int = Field(default_factory=lambda: settings.top_k)
    initial_k: int = Field(default_factory=lambda: settings.initial_k)
    metadata_filter: Optional[Dict[str, Any]] = None

    def _safe_dense_search(
        self,
        vs: Any,
        query: str,
        k: int,
        use_mmr: bool = False,
    ) -> List[Document]:
        """Executes Chroma dense/MMR search safely when collection or filter is empty."""
        filter_kwargs = {"filter": self.metadata_filter} if self.metadata_filter else {}
        try:
            if use_mmr:
                return vs.max_marginal_relevance_search(
                    query,
                    k=k,
                    fetch_k=self.initial_k,
                    lambda_mult=settings.mmr_lambda,
                    **filter_kwargs,
                )
            return vs.similarity_search(query, k=k, **filter_kwargs)
        except Exception as exc:
            logger.warning("Chroma search returned empty due to error/empty store: %s", exc)
            return []

    def _get_relevant_documents(
        self, query: str, *, run_manager: Optional[CallbackManagerForRetrieverRun] = None
    ) -> List[Document]:
        vs = get_vector_store()

        if self.strategy == "hybrid":
            # 1. Dense Semantic Search from ChromaDB
            dense_candidates = self._safe_dense_search(vs, query, k=self.initial_k)

            # 2. Sparse Lexical Search from BM25
            bm25_candidates = bm25_search(query, top_k=self.initial_k, metadata_filter=self.metadata_filter)

            # 3. Fuse rankings with Reciprocal Rank Fusion (RRF)
            fused_candidates = reciprocal_rank_fusion([dense_candidates, bm25_candidates], top_k=self.initial_k)

            # 4. Final Precision Re-ranking with Cross-Encoder
            return rerank_documents(query, fused_candidates, top_k=self.top_k)

        elif self.strategy == "rerank":
            candidates = self._safe_dense_search(vs, query, k=self.initial_k)
            return rerank_documents(query, candidates, top_k=self.top_k)

        elif self.strategy == "bm25":
            return bm25_search(query, top_k=self.top_k, metadata_filter=self.metadata_filter)

        elif self.strategy == "mmr":
            return self._safe_dense_search(vs, query, k=self.top_k, use_mmr=True)

        else:
            return self._safe_dense_search(vs, query, k=self.top_k)


def get_retriver(
    strategy: Optional[str] = None,
    top_k: Optional[int] = None,
    metadata_filter: Optional[Dict[str, Any]] = None
) -> AdvancedRAGRetriever:
    """Factory function to instantiate an AdvancedRAGRetriever."""
    return AdvancedRAGRetriever(
        strategy=strategy or settings.retrieval_strategy,
        top_k=top_k or settings.top_k,
        metadata_filter=metadata_filter,
    )
