"""Tarek's bounded research workflow, with structured output and conservative evidence checks."""
from __future__ import annotations
import asyncio
import json
import logging
from typing import Any, Awaitable, Callable, TypedDict
from .config import ResearchConfig, research_config
from .prompts import PLAN_PROMPT, DRAFT_PROMPT, REVIEW_PROMPT, SHARED_RESEARCH_PROMPT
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
    """Injectable dependencies keep offline tests separate from live integration."""
    def __init__(self, model: Callable[[str, str], Awaitable[Any]], search: Callable[..., str], rag: Callable[..., str], config: ResearchConfig | None = None):
        self.model = model
        self.search = search
        self.rag = rag
        self.cfg = config or research_config

    async def _structured(self, prompt, payload, schema):
        system = prompt + '\nJSON Schema:\n' + json.dumps(schema.model_json_schema(), ensure_ascii=False)
        body = json.dumps(payload, ensure_ascii=False, default=str)
        error = None
        for attempt in range(2):
            try:
                raw = await asyncio.wait_for(self.model(system + ('\nPrevious output was invalid. Return a valid JSON object only.' if attempt else ''), body), timeout=self.cfg.model_timeout)
                return schema.model_validate(_json_payload(raw))
            except Exception as exc:
                error = exc
                logger.warning('Research structured output failed (%s): %s', schema.__name__, type(exc).__name__)
        raise RuntimeError(f'{schema.__name__} unavailable') from error

    async def plan(self, state: ResearchState) -> dict:
        if state.get('calculation_only'):
            return {'plan': ResearchPlan(title='TAM / SAM / SOM scenario', mode='research', queries=[])}
        try:
            # No workspace documents, brand memory or chat history sent to public search provider.
            # Planner can use user request only. Reject queries with obvious contact/secret patterns.
            plan = await self._structured(PLAN_PROMPT, {'request': state['request']}, ResearchPlan)
        except RuntimeError:
            return {'plan': ResearchPlan(mode='clarify', title='Research unavailable', clarification='The research planner is temporarily unavailable. Please retry.'), 'warnings': ['Research planner unavailable.']}
        clean = list(dict.fromkeys(q for raw in plan.queries if (q := public_query(raw))))[:self.cfg.max_queries]
        return {'plan': plan.model_copy(update={'queries': clean})}

    async def collect(self, state: ResearchState) -> dict:
        plan = state['plan']
        if state.get('calculation_only'):
            return {'sources': [], 'warnings': ['Calculated scenario from explicit assumptions only; no external market validation.']}
        if plan.mode != 'research':
            return {'sources': []}
        warnings = list(state.get('warnings', []))
        sem = asyncio.Semaphore(self.cfg.max_parallel_searches)
        async def one(query):
            async with sem:
                try:
                    raw = await asyncio.wait_for(asyncio.to_thread(self.search, query, max_results=self.cfg.results_per_query), timeout=self.cfg.search_timeout)
                    return parse_web_results(raw)
                except Exception as exc:
                    logger.warning('Research search failed: %s', type(exc).__name__)
                    return []
        async def internal():
            if not state.get('workspace_id'):
                return []  # Fail closed; never query a global, unscoped workspace.
            try:
                raw = await asyncio.wait_for(asyncio.to_thread(self.rag, query=state['request'], workspace_id=state['workspace_id'], catalog_id=state.get('catalog_id'), limit=4), timeout=self.cfg.rag_timeout)
                return parse_rag_results(raw)
            except Exception:
                return []
        all_results, internal_sources = await asyncio.gather(asyncio.gather(*(one(q) for q in plan.queries)), internal())
        web_sources = [s for batch in all_results for s in batch]
        if not web_sources:
            warnings.append('No live web evidence retrieved; current market facts cannot be established.')
        if any(not batch for batch in all_results):
            warnings.append('One or more search queries returned no usable results.')
        if not internal_sources:
            warnings.append('No usable workspace excerpts were returned.')
        # Interleave queries to avoid exhausting source budget on one competitor/topic.
        interleaved = [batch[i] for i in range(self.cfg.results_per_query) for batch in all_results if i < len(batch)]
        sources = collect_unique_sources(internal_sources + interleaved, self.cfg.max_sources)
        return {'sources': sources, 'warnings': warnings}

    async def analyze(self, state: ResearchState) -> dict:
        if state['plan'].mode != 'research' or state.get('calculation_only'):
            return {'draft': ResearchDraft(title=state['plan'].title)}
        warnings = list(state.get('warnings', []))
        evidence = [s.model_dump() for s in state.get('sources', [])]
        if not evidence:
            return {'draft': ResearchDraft(title=state['plan'].title, unknowns=['No source evidence was available. No factual market conclusions can be made.']), 'warnings': warnings}
        try:
            draft = await self._structured(DRAFT_PROMPT, {'request': state['request'], 'workspace_context_unverified': state.get('context', '')[:6000], 'conversation_context_unverified': state.get('history', '')[:4000], 'sources': evidence}, ResearchDraft)
        except RuntimeError:
            warnings.append('Research synthesis failed; no unsupported findings were generated.')
            draft = ResearchDraft(title=state['plan'].title)
        return {'draft': draft.model_copy(update={'findings': [f.model_copy(update={'id': f'F{i+1:02d}'}) for i, f in enumerate(draft.findings)]}), 'warnings': warnings}

    async def verify(self, state: ResearchState) -> dict:
        draft = state['draft']
        sources = {s.id: s for s in state.get('sources', [])}
        warnings = list(state.get('warnings', []))
        checks = {f.id: check_evidence(f, sources) for f in draft.findings}
        eligible = [f for f in draft.findings if f.kind != 'hypothesis' and checks[f.id][0]]
        reviews = {}
        if eligible:
            try:
                review = await self._structured(REVIEW_PROMPT, {'findings': [f.model_dump() for f in eligible], 'sources': [s.model_dump() for s in sources.values()]}, ReviewResult)
                reviews = {r.finding_id: r for r in review.assessments}
            except RuntimeError:
                warnings.append('AI semantic evidence review unavailable; factual findings are withheld.')
        findings = []
        for f in draft.findings:
            valid, note = checks[f.id]
            assessment = reviews.get(f.id)
            if f.kind == 'hypothesis':
                status, note = 'hypothesis', 'Not validated with actual customers.'
                if not valid:
                    f = f.model_copy(update={'evidence': []})
            elif valid and assessment and assessment.supported:
                status = 'estimate' if f.kind == 'estimate' else 'source_supported'
                note = assessment.reason or 'AI evidence review passed.'
            else:
                status = 'unverified'
                note = note if not valid else (assessment.reason if assessment else 'No successful semantic review.')
            findings.append(ReviewedFinding(**f.model_dump(), status=status, review_note=note))
        market = calculate_market_size(state['market_assumptions']) if state.get('market_assumptions') else None
        report = ResearchReport(title=draft.title, status='researched' if any(f.status == 'source_supported' for f in findings) else 'limited_evidence', findings=findings, sources=list(sources.values()), experiments=draft.experiments, unknowns=draft.unknowns, warnings=warnings, market_sizing=market)
        return {'report': report}

    async def package(self, state: ResearchState) -> dict:
        plan, report = state['plan'], state['report']
        if plan.mode != 'research':
            return {'result': result_dict(plan.clarification or ('أهلاً! أقدر أساعدك في دراسة السوق والمنافسين والعملاء.' if _is_arabic(state['request']) else 'I can help you research markets, competitors and customers.'))}
        markdown = render_report(report, _is_arabic(state['request']))
        deliverable = {'title': report.title, 'deliverable_type': 'competitor_research', 'content': markdown, 'summary': ('تقرير بحثي مع توضيح المصادر والقيود.' if _is_arabic(state['request']) else 'Research report with evidence and limitations.'), 'metadata': {'research_report': report.model_dump(mode='json'), 'agent': 'Tarek', 'method': 'snippet_and_workspace_evidence_review'}}
        return {'result': result_dict(markdown, deliverable)}

    def graph(self):
        from langgraph.graph import StateGraph, START, END
        graph = StateGraph(ResearchState)
        steps = [('research_plan', self.plan), ('research_collect', self.collect), ('research_analyze', self.analyze), ('research_verify', self.verify), ('research_package', self.package)]
        for name, node in steps:
            graph.add_node(name, node)
        graph.add_edge(START, steps[0][0])
        for (a, _), (b, _) in zip(steps, steps[1:]):
            graph.add_edge(a, b)
        graph.add_edge(steps[-1][0], END)
        return graph.compile()

    async def run(self, state: ResearchState, *, use_graph: bool = True, callbacks=None) -> dict:
        if use_graph:
            cfg = {'callbacks': callbacks} if callbacks else None
            out = await self.graph().ainvoke(state, config=cfg)
            return out['result']
        # Test/local execution of exactly the same nodes, without LangGraph dependency.
        current = dict(state)
        for node in (self.plan, self.collect, self.analyze, self.verify, self.package):
            current.update(await node(current))
        return current['result']


def _is_arabic(text: str) -> bool:
    return any('\u0600' <= c <= '\u06ff' for c in text)


def _runtime(callbacks=None):
    from langchain_core.messages import SystemMessage, HumanMessage
    from app.ai.llm_factory import get_llm
    from app.ai.tools.web_search import search_web
    from app.ai.tools.rag_tool import query_workspace_knowledge
    cfg = research_config
    async def model(system, body):
        llm = get_llm(temperature=cfg.temperature, max_tokens=cfg.max_tokens, with_fallback=True)
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=body)], config={'callbacks': callbacks} if callbacks else None)
        return response.content
    return ResearchEngine(model, search_web, query_workspace_knowledge, cfg)


def _state(user_message, workspace_id, business_context='', custom_instructions=None, conversation_history=None, catalog_id=None, market_assumptions=None):
    if not user_message or not user_message.strip():
        raise ValueError('A non-empty research request is required.')
    if not workspace_id or not str(workspace_id).strip():
        raise ValueError('A validated workspace ID is required for research.')
    calculation_only = user_message.strip().startswith('TAM_INPUT:')
    if calculation_only:
        market_assumptions = MarketAssumptions.model_validate_json(user_message.strip().removeprefix('TAM_INPUT:').strip())
    history = '\n'.join(str(getattr(m, 'content', ''))[:1000] for m in (conversation_history or [])[-6:])
    return {'request': user_message, 'workspace_id': str(workspace_id), 'context': '\n'.join(x for x in (business_context, custom_instructions) if x), 'history': history, 'catalog_id': catalog_id, 'market_assumptions': market_assumptions, 'calculation_only': calculation_only, 'warnings': []}


async def run_evidence_research_agent(user_message: str, workspace_id: str, business_context: str = '', custom_instructions=None, conversation_history=None, catalog_id=None, callbacks=None, market_assumptions: MarketAssumptions | None = None) -> dict:
    try:
        initial = _state(user_message, workspace_id, business_context, custom_instructions, conversation_history, catalog_id, market_assumptions)
    except ValueError:
        return result_dict('Invalid research input. A workspace is required; TAM_INPUT must contain valid MarketAssumptions JSON.')
    return await _runtime(callbacks).run(initial, callbacks=callbacks)


async def stream_evidence_research_agent(user_message: str, workspace_id: str, business_context: str = '', custom_instructions=None, conversation_history=None, catalog_id=None, callbacks=None, market_assumptions: MarketAssumptions | None = None):
    """Existing SSE contract: real stage completion events; final answer buffered until checked."""
    try:
        initial = _state(user_message, workspace_id, business_context, custom_instructions, conversation_history, catalog_id, market_assumptions)
    except ValueError:
        result = result_dict('Invalid research input. A workspace is required; TAM_INPUT must contain valid MarketAssumptions JSON.')
        yield {'event': 'token', 'data': {'text': result['reply']}}
        yield {'event': 'result', 'data': result}
        return
    engine = _runtime(callbacks)
    yield {'event': 'status', 'data': {'stage': 'research_plan', 'message': 'Tarek is planning the research...'}}
    stages = {'research_plan': ('research_collect','Research plan prepared. Collecting evidence...'), 'research_collect': ('research_analyze','Evidence collection finished. Analyzing findings...'), 'research_analyze': ('research_verify','Draft prepared. Checking citations and evidence...'), 'research_verify': ('research_package','Evidence check finished. Preparing report...')}
    result = None
    async for update in engine.graph().astream(initial, config={'callbacks': callbacks} if callbacks else None, stream_mode='updates'):
        for node, data in update.items():
            if node in stages:
                stage, message = stages[node]
                yield {'event': 'status', 'data': {'stage': stage, 'message': message}}
            if node == 'research_package':
                result = data['result']
    if result is None:
        raise RuntimeError('Research workflow returned no result')
    yield {'event': 'token', 'data': {'text': result['reply']}}
    yield {'event': 'result', 'data': result}


# Default team-compatible entry points. The existing specialist orchestration
# owns tool binding, callbacks, token streaming and marketplace artifacts.
# The evidence-first graph remains available through the explicit functions above.
async def _shared_research_messages(
    user_message, workspace_id, business_context='', custom_instructions=None,
    conversation_history=None, catalog_id=None,
):
    from langchain_core.messages import SystemMessage, HumanMessage
    from app.ai.llm_factory import trim_context_block, trim_history_messages
    from app.ai.tools.rag_tool import query_workspace_knowledge

    # Same workspace-scoped retrieval and context limits as the team's controller.
    rag_context = trim_context_block(
        query_workspace_knowledge(
            query=user_message, workspace_id=str(workspace_id), catalog_id=catalog_id,
        ),
        max_chars=3500,
    )
    history = trim_history_messages(
        list(conversation_history or []), max_messages=10, max_total_chars=5500,
    )
    system_prompt = (
        f"{SHARED_RESEARCH_PROMPT}\n\n"
        f"Company Context and Brand Memory:\n{business_context or 'None yet.'}\n\n"
        f"Custom Founder Instructions:\n{custom_instructions or 'None'}\n\n"
        f"Knowledge Base Context:\n{rag_context}"
    )
    return [SystemMessage(content=system_prompt), *history, HumanMessage(content=user_message)]


async def run_research_agent(
    user_message: str, workspace_id: str, business_context: str = '',
    custom_instructions=None, conversation_history=None, catalog_id=None,
    callbacks=None, market_assumptions: MarketAssumptions | None = None,
    *, evidence_workflow: bool = False,
) -> dict:
    """Use the team's shared specialist runtime; opt in to the evidence graph."""
    if not user_message or not user_message.strip() or not workspace_id or not str(workspace_id).strip():
        return result_dict('A non-empty research request and a validated workspace ID are required.')
    from app.ai.tools.rag_tool import active_workspace_id_ctx, active_agent_catalog_id_ctx
    ws_token = active_workspace_id_ctx.set(str(workspace_id))
    effective_catalog = catalog_id if catalog_id is not None else active_agent_catalog_id_ctx.get()
    cat_token = active_agent_catalog_id_ctx.set(effective_catalog)
    try:
        if evidence_workflow or market_assumptions is not None or user_message.strip().startswith('TAM_INPUT:'):
            return await run_evidence_research_agent(
                user_message=user_message, workspace_id=workspace_id,
                business_context=business_context, custom_instructions=custom_instructions,
                conversation_history=conversation_history, catalog_id=effective_catalog,
                callbacks=callbacks, market_assumptions=market_assumptions,
            )
        from app.ai.orchestration import run_specialist_with_tools
        messages = await _shared_research_messages(
            user_message, workspace_id, business_context, custom_instructions,
            conversation_history, effective_catalog,
        )
        return await run_specialist_with_tools(
            messages=messages, workspace_id=str(workspace_id), callbacks=callbacks,
        )
    finally:
        active_agent_catalog_id_ctx.reset(cat_token)
        active_workspace_id_ctx.reset(ws_token)


async def stream_research_agent(
    user_message: str, workspace_id: str, business_context: str = '',
    custom_instructions=None, conversation_history=None, catalog_id=None,
    callbacks=None, market_assumptions: MarketAssumptions | None = None,
    *, evidence_workflow: bool = False, agent_name: str = 'Tarek',
):
    """Pass through the exact shared SSE event format, without custom endpoints."""
    if not user_message or not user_message.strip() or not workspace_id or not str(workspace_id).strip():
        result = result_dict('A non-empty research request and a validated workspace ID are required.')
        yield {'event': 'token', 'data': {'text': result['reply']}}
        yield {'event': 'result', 'data': result}
        return
    from app.ai.tools.rag_tool import active_workspace_id_ctx, active_agent_catalog_id_ctx
    ws_token = active_workspace_id_ctx.set(str(workspace_id))
    effective_catalog = catalog_id if catalog_id is not None else active_agent_catalog_id_ctx.get()
    cat_token = active_agent_catalog_id_ctx.set(effective_catalog)
    try:
        if evidence_workflow or market_assumptions is not None or user_message.strip().startswith('TAM_INPUT:'):
            async for event in stream_evidence_research_agent(
                user_message=user_message, workspace_id=workspace_id,
                business_context=business_context, custom_instructions=custom_instructions,
                conversation_history=conversation_history, catalog_id=effective_catalog,
                callbacks=callbacks, market_assumptions=market_assumptions,
            ):
                yield event
            return
        from app.ai.orchestration import stream_specialist_with_tools
        yield {'event': 'status', 'data': {'stage': 'rag', 'message': f'{agent_name} is consulting knowledge vault...'}}
        messages = await _shared_research_messages(
            user_message, workspace_id, business_context, custom_instructions,
            conversation_history, effective_catalog,
        )
        async for event in stream_specialist_with_tools(
            messages=messages, workspace_id=str(workspace_id),
            agent_name=agent_name, callbacks=callbacks,
        ):
            yield event
    finally:
        active_agent_catalog_id_ctx.reset(cat_token)
        active_workspace_id_ctx.reset(ws_token)
