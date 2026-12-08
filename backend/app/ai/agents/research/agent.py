"""Tarek's bounded research workflow, with structured output and conservative evidence checks."""
from __future__ import annotations
import asyncio
import json
import logging
from typing import Any, Awaitable, Callable, TypedDict
from .config import ResearchConfig, research_config
from .prompts import PLAN_PROMPT, DRAFT_PROMPT, REVIEW_PROMPT
from .schemas import (ResearchPlan, ResearchDraft, ReviewResult, ReviewedFinding, ResearchReport, MarketAssumptions)
from .tools import (parse_web_results, parse_rag_results, collect_unique_sources, check_evidence, public_query, calculate_market_size)

logger = logging.getLogger(__name__)

class ResearchState(TypedDict, total=False):
    request: str
    workspace_id: str
    context: str
    history: str
    catalog_id: str | None
    market_assumptions: MarketAssumptions | None
    calculation_only: bool
    plan: ResearchPlan
    sources: list
    warnings: list[str]
    draft: ResearchDraft
    report: ResearchReport
    result: dict


def _json_payload(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        raw = ''.join(x if isinstance(x, str) else str(x.get('text', '')) for x in raw if isinstance(x, str) or (isinstance(x, dict) and x.get('type') == 'text'))
    if not isinstance(raw, str):
        raise ValueError('Expected JSON object from LLM')
    text = raw.strip()
    if text.startswith('```') and text.endswith('```'):
        text = '\n'.join(text.splitlines()[1:-1]).strip()
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError('Expected JSON object')
    return obj


def _text(value: str) -> str:
    # Keep model-controlled strings as plain text in Markdown, not active HTML or links.
    return (str(value).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('[', '\\[').replace(']', '\\]').replace('`', '\\`').replace('\r', ' ').replace('\n', ' '))


def render_report(report: ResearchReport, arabic: bool = False) -> str:
    labels = {'market': 'Market landscape', 'competitors': 'Competitors', 'customers': 'Customer segments & ICP', 'pain_points': 'Customer pain points', 'opportunities': 'Opportunities', 'market_sizing': 'Market sizing'}
    if arabic:
        labels = {'market':'السوق','competitors':'المنافسون','customers':'شرائح العملاء والعميل المثالي','pain_points':'مشاكل العملاء','opportunities':'الفرص','market_sizing':'حجم السوق'}
    statuses = {'source_supported':'Source-supported (AI reviewed)', 'estimate':'Estimate / assumptions', 'hypothesis':'Hypothesis — not validated', 'unverified':'Unverified — excluded from conclusions'}
    if arabic:
        statuses = {'source_supported':'مدعوم بالمصدر - مراجعة AI','estimate':'تقدير مشروط بافتراضات','hypothesis':'فرضية غير مثبتة','unverified':'غير متحقق منه - مستبعد من النتائج'}
    lines = ['# ' + _text(report.title), '', ('**حالة البحث:** ' if arabic else '**Research status:** ') + (('أدلة محدودة' if arabic else 'Limited evidence') if report.status == 'limited_evidence' else ('نتائج مدعومة بالمصادر المتاحة' if arabic else 'Source-supported findings available'))]
    lines += ['', ('المصادر مقتطفات بحث أو مستندات داخلية؛ لم يتم التحقق من الصفحات كاملة أو إجراء مقابلات فعلية.' if arabic else 'Evidence consists of search snippets or internal documents. Full pages and real customer interviews have not been independently verified.')]
    for topic, label in labels.items():
        findings = [f for f in report.findings if f.topic == topic and f.status != 'unverified']
        if not findings:
            continue
        lines += ['', '## ' + label]
        for f in findings:
            refs = ', '.join(dict.fromkeys(e.source_id for e in f.evidence))
            lines.append(f'- **{statuses[f.status]}:** {_text(f.claim)}' + (f' ({refs})' if refs else ''))
            if f.method:
                lines.append('  - ' + _text(f.method))
    if report.market_sizing:
        m = report.market_sizing
        a = m.assumptions
        lines += ['', '## TAM / SAM / SOM', f'- TAM: {m.tam:,.2f} {a.currency}/year', f'- SAM: {m.sam:,.2f} {a.currency}/year', f'- SOM: {m.som:,.2f} {a.currency}/year', f'- Basis: {a.basis}; {_text(a.rationale)}', f'- Inputs: {a.total_eligible_customers:,} customers × {a.annual_revenue_per_customer:,.2f} annual revenue; serviceable share {a.serviceable_share:.1%}; obtainable share of SAM {a.obtainable_share_of_sam:.1%}.', '- Scenario, not verified market data or forecast.']
    if report.experiments:
        lines += ['', '## ' + ('تجارب مقترحة للتحقق مع العملاء' if arabic else 'Proposed customer validation experiments')]
        for e in report.experiments:
            lines += [f'- **{_text(e.hypothesis)}** — {_text(e.method)}', f'  - Sample: {_text(e.sample)}; success criterion: {_text(e.success_criterion)}']
    excluded = [f for f in report.findings if f.status == 'unverified']
    if report.unknowns or report.warnings or excluded:
        lines += ['', '## ' + ('القيود والفجوات' if arabic else 'Limitations & unknowns')]
        lines += ['- ' + _text(v) for v in report.warnings + report.unknowns]
        lines += ['- **' + statuses['unverified'] + ':** ' + _text(f.claim) + ' — ' + _text(f.review_note) for f in excluded]
    if report.sources:
        lines += ['', '## ' + ('المصادر' if arabic else 'Sources')]
        for s in report.sources:
            lines.append(f'- **{s.id}** — {_text(s.title)} | {s.origin} | {s.captured_at}' + (f' | <{s.url}>' if s.url else ''))
    return '\n'.join(lines)


def result_dict(reply: str, deliverable: dict | None = None) -> dict:
    return {'reply': reply, 'deliverable': deliverable, 'pending_approval': None,
            'sentiment_analysis': None, 'marketplace_upsell': None, 'marketplace_upsells': [], 'follow_up_suggestions': []}


class ResearchEngine:
