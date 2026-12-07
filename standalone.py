"""Standalone research API: local only by default; live mode is opt-in, no fake fallback."""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent / 'backend'))
from app.ai.agents.research.agent import ResearchEngine, _state
from app.ai.agents.research.schemas import MarketAssumptions
from app.ai.agents.research.config import ResearchConfig

class Request(BaseModel):
    request: str = Field(min_length=3, max_length=4000)
    mode: Literal['demo', 'live', 'calculate'] = 'demo'
    market_assumptions: MarketAssumptions | None = None
    context: str = Field(default='', max_length=10000)


def fixture_engine(request: str) -> ResearchEngine:
    """Synthetic fixtures only. Every output is labeled by the API wrapper."""
    ar = any('\u0600' <= c <= '\u06ff' for c in request)
    clinic = any(x in request.lower() for x in ('clinic', 'health', 'عياد', 'طب'))
    title = ('مثال محاكاة: برامج العيادات' if clinic else 'مثال محاكاة: التجارة الإلكترونية') if ar else ('SIMULATED clinic software' if clinic else 'SIMULATED online retail')
    product = 'ClinicDemo' if clinic else 'RetailDemo'
    excerpt = f'{product} fictional starter plan costs 20 USD per month.'
    async def model(system, body):
        if 'Create a bounded research plan' in system:
            return {'title': title, 'queries': [product + ' fictional pricing']}
        if 'Act as a skeptical evidence reviewer' in system:
            return {'assessments': [{'finding_id':'F01','supported':True,'reason':'Synthetic fixture quote matches.'}]}
        return {'title':title, 'findings':[
            {'topic':'competitors','claim':('السعر في المثال الوهمي 20 دولار شهرياً' if ar else f'{product} fictional plan costs 20 USD/month.'),'kind':'observation','evidence':[{'source_id':'S01','quote':excerpt}]},
            {'topic':'customers','claim':('قد يفضل العملاء خطة بسيطة؛ تحتاج تحققاً' if ar else 'Customers may prefer a simple plan; validate with interviews.'),'kind':'hypothesis'},
            {'topic':'market','claim':'Deliberately fabricated test claim: 10 million customers','kind':'observation','evidence':[{'source_id':'FAKE','quote':'10 million customers'}]}],
            'experiments':[{'hypothesis':'Simple pricing matters','method':'Proposed interviews','sample':'10 potential customers','success_criterion':'6 of 10 report this need'}], 'unknowns':['All demo data are synthetic; do not use for business decisions.']}
    def search(query,max_results):
        return f'1. **Synthetic {product} source**\n   - URL: https://example.invalid/{product}\n   - Summary: {excerpt}'
    return ResearchEngine(model,search,lambda **kw:'',ResearchConfig(max_queries=2))

class LiveAdapters:
    """OpenAI-compatible Groq/OpenAI and Tavily; transport injection for HTTP contract tests."""
    def __init__(self, *, llm_key, model, search_key, provider='groq', transport=None):
        self.llm_key, self.model_name, self.search_key = llm_key, model, search_key
        self.endpoint = 'https://api.groq.com/openai/v1/chat/completions' if provider == 'groq' else 'https://api.openai.com/v1/chat/completions'
        self.transport = transport
    @classmethod
    def from_env(cls):
        groq = os.getenv('GROQ_API_KEY'); key = groq or os.getenv('OPENAI_API_KEY')
        model = os.getenv('RESEARCH_MODEL'); search = os.getenv('TAVILY_API_KEY')
        if not all((key, model, search)):
            raise ValueError('Live mode requires GROQ_API_KEY or OPENAI_API_KEY, RESEARCH_MODEL, and TAVILY_API_KEY.')
        return cls(llm_key=key, model=model, search_key=search, provider='groq' if groq else 'openai')
    async def model(self, system, body):
        async with httpx.AsyncClient(timeout=60, transport=self.transport) as c:
            res = await c.post(self.endpoint, headers={'Authorization':'Bearer '+self.llm_key}, json={'model':self.model_name,'messages':[{'role':'system','content':system},{'role':'user','content':body}], 'response_format':{'type':'json_object'}})
            res.raise_for_status()
            return res.json()['choices'][0]['message']['content']
    def search(self, query, max_results):
        with httpx.Client(timeout=15, transport=self.transport) as c:
            res = c.post('https://api.tavily.com/search', headers={'Authorization':'Bearer '+self.search_key}, json={'query':query,'max_results':max_results,'search_depth':'basic','include_answer':False})
            res.raise_for_status()
            data = res.json()
        # Flatten title/url newlines so provider data cannot become extra result blocks.
        clean = lambda x: ' '.join(str(x or '').split())
        return '\n\n'.join(f'{i}. **{clean(r.get("title"))}**\n   - URL: {clean(r.get("url"))}\n   - Summary: {clean(r.get("content"))}' for i,r in enumerate(data.get('results',[])[:max_results],1))
    def engine(self):
        return ResearchEngine(self.model,self.search,lambda **kw:'')


def make_engine(req):
    if req.mode == 'live':
        try:
            return LiveAdapters.from_env().engine()
        except ValueError as e:
            raise HTTPException(503,str(e)) from None
    return fixture_engine(req.request)


def initial(req):
    if not req.request.strip():
        raise HTTPException(422,'Request cannot be blank.')
    if req.mode == 'calculate' and req.market_assumptions is None:
        raise HTTPException(422,'Calculate mode requires market_assumptions.')
    try:
        s = _state(req.request,'standalone-local',req.context,market_assumptions=req.market_assumptions)
    except ValueError:
        raise HTTPException(422,'Invalid TAM_INPUT.') from None
    if req.mode == 'calculate':
        s['calculation_only'] = True
    return s


def label(result,mode):
    result['execution_mode'] = mode
    if mode == 'demo':
        banner = 'SIMULATED DEMO — fictional sources and model responses; not real research.\n\n'
        result['reply'] = banner + result['reply']
        if result['deliverable']:
            d = result['deliverable']; d['content'] = banner + d['content']; d['metadata']['execution_mode'] = 'synthetic_fixture'
            d['metadata']['research_report']['warnings'].insert(0,banner.strip())
    elif result['deliverable']:
        result['deliverable']['metadata']['execution_mode'] = mode
    return result

app = FastAPI(title='Market & Customer Research — Tarek', version='1.0.0')

@app.get('/')
def home():
    return {'service':'Tarek Market & Customer Research','docs':'/docs','modes':['demo (synthetic)','calculate (deterministic)','live (credentials required)'],'notice':'Local standalone API; not the authenticated team platform.'}

@app.get('/health')
def health():
    return {'status':'ok','workflow':'sequential nodes','live_configured':bool((os.getenv('GROQ_API_KEY') or os.getenv('OPENAI_API_KEY')) and os.getenv('RESEARCH_MODEL') and os.getenv('TAVILY_API_KEY'))}

@app.post('/research')
async def research(req: Request):
    s=initial(req)
    return label(await make_engine(req).run(s,use_graph=False),req.mode)

@app.post('/research/stream')
async def stream(req: Request):
    current=initial(req); engine=make_engine(req)
    async def events():
        for name,node in [('plan',engine.plan),('collect',engine.collect),('analyze',engine.analyze),('verify',engine.verify),('package',engine.package)]:
            current.update(await node(current))
            yield 'event: status\ndata: '+json.dumps({'stage':name,'completed':True})+'\n\n'
        yield 'event: result\ndata: '+json.dumps(label(current['result'],req.mode),ensure_ascii=False)+'\n\n'
    return StreamingResponse(events(),media_type='text/event-stream')

if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8765)
