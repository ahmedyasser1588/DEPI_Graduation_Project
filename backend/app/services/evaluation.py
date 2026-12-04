"""
RAG & AI Agent Evaluation Service
---------------------------------
Provides reproducible quantitative benchmarks for:
1. Sales Specialist Agent (Karim): Tool calculation accuracy, BANT tiering,
   discount margin protection, real-time buying signal detection, and Marketplace
   upsell gating.
2. Workspace Multi-Tenant RAG: Retrieval Hit Rate, Mean Reciprocal Rank (MRR),
   and Keyword Faithfulness, plus optional LLM-as-a-Judge grounding score.

Automatically pushes summary metrics to Langfuse when enabled.
"""

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.rag.configuration.settings import settings as rag_settings
from app.services.observability import ObservabilityService

_EVAL_DATASET_PATH = rag_settings.rag_base_dir / "data" / "evaluation" / "eval_dataset.json"


def load_eval_dataset() -> Dict[str, Any]:
    """Loads the golden evaluation benchmark dataset from JSON."""
    if not _EVAL_DATASET_PATH.exists():
        return {"sales_agent_cases": [], "default_rag_cases": []}
    with open(_EVAL_DATASET_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class EvaluationService:
    """Runs automated Agentic and RAG evaluation suites with Langfuse metric logging."""

    @staticmethod
    def evaluate_sales_agent() -> Dict[str, Any]:
        """
        Benchmarks Karim's deterministic tools, buying signal analyzer, and
        Marketplace upsell guard against the golden dataset.
        """
        from app.ai.agents.sales.agent import _analyze_lead_sentiment
        from app.ai.agents.sales.tools import (
            active_hired_roles_ctx,
            calculate_discount_impact,
            calculate_lead_score,
            calculate_sales_roi,
            check_specialist_availability,
        )

        dataset = load_eval_dataset()
        cases = dataset.get("sales_agent_cases", [])
        results: List[Dict[str, Any]] = []
        passed = 0
        start_total = time.perf_counter()

        for case in cases:
            case_id = case.get("id", "unknown")
            cat = case.get("category")
            t0 = time.perf_counter()
            ok = False
            details: Dict[str, Any] = {}

            if cat == "tool_lead_scoring":
                out = calculate_lead_score.invoke(case["input"])
                ok = (
                    out.get("tier") == case.get("expected_tier")
                    and out.get("score", 0) >= case.get("min_score", 0)
                )
                details = {"score": out.get("score"), "tier": out.get("tier")}

            elif cat == "tool_roi_calculator":
                out = calculate_sales_roi.invoke(case["input"])
                roi_val = out.get("roi_percentage", 0)
                ok = roi_val >= case.get("expected_min_roi_pct", 0)
                details = {"roi_percentage": roi_val}

            elif cat == "tool_discount_impact":
                out = calculate_discount_impact.invoke(case["input"])
                verdict = str(out.get("risk_level", out.get("margin_risk_level", ""))).lower()
                is_warn = "high" in verdict or "aggressive" in verdict or "reject" in verdict
                ok = is_warn == case.get("expected_aggressive_warning", True)
                details = {"risk_level": out.get("risk_level")}

            elif cat == "sentiment_analysis":
                sa = _analyze_lead_sentiment(case["prompt"])
                min_s = case.get("min_intent_score", 0.0)
                max_s = case.get("max_intent_score", 1.0)
                ok = (
                    sa.sentiment == case.get("expected_sentiment")
                    and min_s <= sa.buying_intent_score <= max_s
                )
                details = {
                    "sentiment": sa.sentiment,
                    "buying_intent_score": sa.buying_intent_score,
                }

            elif cat == "marketplace_upsell":
                token = active_hired_roles_ctx.set(set(case.get("hired_roles", [])))
                try:
                    out = check_specialist_availability.invoke(
                        {"requested_specialist_role": case["requested_role"]}
                    )
                finally:
                    active_hired_roles_ctx.reset(token)
                ok = (
                    out.get("is_hired") == case.get("expected_is_hired")
                    and out.get("action") == case.get("expected_action")
                )
                details = {"is_hired": out.get("is_hired"), "action": out.get("action")}

            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            if ok:
                passed += 1
            results.append({
                "id": case_id,
                "category": cat,
                "passed": ok,
                "latency_ms": latency_ms,
                "details": details,
            })

        total = len(cases)
        pass_rate = round((passed / total), 4) if total else 0.0
        total_ms = round((time.perf_counter() - start_total) * 1000, 2)

        langfuse_logged = ObservabilityService.log_evaluation_score(
            name="sales_agent_eval_pass_rate",
            value=pass_rate,
            comment=f"Karim benchmark: {passed}/{total} cases passed.",
        )

        return {
            "suite": "sales_agent_karim_benchmark",
            "total_cases": total,
            "passed_cases": passed,
            "pass_rate": pass_rate,
            "total_latency_ms": total_ms,
            "langfuse_logged": langfuse_logged,
            "results": results,
        }

    @staticmethod
    def evaluate_workspace_rag(
        workspace_id: str,
        cases: Optional[List[Dict[str, Any]]] = None,
        strategy: Optional[str] = None,
        top_k: int = 4,
        run_generation: bool = False,
    ) -> Dict[str, Any]:
        """
        Evaluates multi-tenant RAG retrieval metrics (Hit Rate, MRR, Keyword Coverage)
        for the given workspace using custom test cases or golden defaults.
        """
        from app.rag import RAGService

        dataset = load_eval_dataset()
        eval_cases = cases if cases else dataset.get("default_rag_cases", [])
        rag_service = RAGService()

        hits = 0
        reciprocal_ranks: List[float] = []
        coverages: List[float] = []
        detailed_results: List[Dict[str, Any]] = []
        t_start = time.perf_counter()

        for case in eval_cases:
            question = case["question"]
            expected_kws = [kw.lower() for kw in case.get("expected_keywords", [])]

            docs = rag_service.retrieve(
                question=question,
                strategy=strategy,
                top_k=top_k,
                metadata_filter={"workspace_id": str(workspace_id)},
            )

            # Compute Hit Rate & MRR across retrieved chunks
            first_hit_rank: Optional[int] = None
            matched_keywords = set()
            for rank, doc in enumerate(docs, start=1):
                txt = doc.page_content.lower()
                for kw in expected_kws:
                    if kw in txt:
                        matched_keywords.add(kw)
                        if first_hit_rank is None:
                            first_hit_rank = rank

            hit = first_hit_rank is not None
            if hit:
                hits += 1
            rr = round(1.0 / first_hit_rank, 4) if first_hit_rank else 0.0
            reciprocal_ranks.append(rr)

            coverage = (
                round(len(matched_keywords) / len(expected_kws), 4)
                if expected_kws
                else (1.0 if docs else 0.0)
            )
            coverages.append(coverage)

            item_res: Dict[str, Any] = {
                "question": question,
                "retrieved_chunks": len(docs),
                "hit": hit,
                "mrr": rr,
                "keyword_coverage": coverage,
                "matched_keywords": sorted(matched_keywords),
            }

            if run_generation:
                ans = rag_service.generate(question, docs)
                item_res["generated_answer_preview"] = ans[:300]

            detailed_results.append(item_res)

        total = len(eval_cases)
        hit_rate = round(hits / total, 4) if total else 0.0
        mean_mrr = round(sum(reciprocal_ranks) / total, 4) if total else 0.0
        avg_coverage = round(sum(coverages) / total, 4) if total else 0.0
        elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)

        langfuse_logged = ObservabilityService.log_evaluation_score(
            name="workspace_rag_hit_rate",
            value=hit_rate,
            comment=f"Workspace {workspace_id} | MRR={mean_mrr} | Coverage={avg_coverage}",
        )
        ObservabilityService.log_evaluation_score(name="workspace_rag_mrr", value=mean_mrr)

        return {
            "workspace_id": str(workspace_id),
            "strategy": strategy or rag_settings.retrieval_strategy,
            "total_cases": total,
            "hit_rate": hit_rate,
            "mrr": mean_mrr,
            "avg_keyword_coverage": avg_coverage,
            "total_latency_ms": elapsed_ms,
            "langfuse_logged": langfuse_logged,
            "results": detailed_results,
        }
