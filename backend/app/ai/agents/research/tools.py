"""Research-specific deterministic tools and adapters for the existing web/RAG functions."""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from .schemas import EvidenceSource, MarketAssumptions, MarketSizing, ResearchFinding

_TRACKING = {'fbclid', 'gclid', 'mc_cid', 'mc_eid'}
_WEB_BLOCK = re.compile(r'(?ms)^\d+\. \*\*(.*?)\*\*\s*\n\s*- URL:\s*([^\n]*)\n\s*- Summary:\s*(.*?)(?=^\d+\. \*\*|\Z)')
_RAG_BLOCK = re.compile(r'(?ms)^\[Source \d+(?: \(([^)]+)\))?: (.*?)\]\n(.*?)(?=\n\n---\n\n\[Source|\Z)')

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def canonical_url(value: str) -> str | None:
    try:
        if any(c.isspace() or c in '<>\"' for c in value.strip()):
            return None
        parsed = urlsplit(value.strip())
        if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
            return None
        query = urlencode([(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in _TRACKING])
        return urlunsplit((parsed.scheme, parsed.netloc.lower(), parsed.path or '/', query, ''))
    except ValueError:
        return None

def parse_web_results(raw: str) -> list[EvidenceSource]:
    results = []
    for title, url, snippet in _WEB_BLOCK.findall(raw or ''):
        clean_url = canonical_url(url)
        snippet = snippet.strip()
        if clean_url and snippet:
            results.append(EvidenceSource(id='', title=title.strip()[:250], url=clean_url, excerpt=snippet[:2400], domain=urlsplit(clean_url).hostname or '', captured_at=utc_now(), origin='web_snippet'))
    return results

def parse_rag_results(raw: str) -> list[EvidenceSource]:
    results = []
    for origin, title, text in _RAG_BLOCK.findall(raw or ''):
        if text.strip():
            results.append(EvidenceSource(id='', title=f'{origin or "Brand Workspace"}: {title}'[:250], excerpt=text.strip()[:2400], domain='workspace', captured_at=utc_now(), origin='workspace_rag'))
    return results

def collect_unique_sources(sources: list[EvidenceSource], limit: int) -> list[EvidenceSource]:
    seen = set()
    out = []
    for item in sources:
        key = item.url or (item.title, item.excerpt)
        if key in seen:
            continue
        seen.add(key)
        out.append(item.model_copy(update={'id': f'S{len(out)+1:02d}'}))
        if len(out) >= limit:
            break
    return out

def normalize_text(text: str) -> str:
    return ' '.join(text.split()).casefold()

def check_evidence(finding: ResearchFinding, sources: dict[str, EvidenceSource]) -> tuple[bool, str]:
    if not finding.evidence:
        return False, 'No cited evidence.'
    for link in finding.evidence:
        source = sources.get(link.source_id)
        if not source:
            return False, f'Unknown source ID: {link.source_id}.'
        if normalize_text(link.quote) not in normalize_text(source.excerpt):
            return False, f'Quoted excerpt not present in {link.source_id}.'
    if finding.kind == 'estimate' and not finding.method.strip():
        return False, 'Estimate methodology missing.'
    return True, 'Citation IDs and excerpts matched; semantic review is separate.'

def calculate_market_size(assumptions: MarketAssumptions) -> MarketSizing:
    """Bottom-up revenue model, not a forecast. All shares are fractions 0..1."""
    tam = assumptions.total_eligible_customers * assumptions.annual_revenue_per_customer
    sam = tam * assumptions.serviceable_share
    som = sam * assumptions.obtainable_share_of_sam
    return MarketSizing(tam=round(tam, 2), sam=round(sam, 2), som=round(som, 2), assumptions=assumptions)

def compare_source_snapshots(old: list[EvidenceSource], new: list[EvidenceSource]) -> list[dict]:
    """Compare captured snippets, not entire pages. Absence is not proof of deletion."""
    before = {s.url: s for s in old if s.url}
    after = {s.url: s for s in new if s.url}
    return [{'url': url, 'status': 'newly_seen' if url not in before else 'snippet_changed', 'previous': before[url].excerpt if url in before else None, 'current': src.excerpt} for url, src in after.items() if url not in before or normalize_text(before[url].excerpt) != normalize_text(src.excerpt)] + [{'url': url, 'status': 'not_seen_in_latest_results', 'previous': src.excerpt, 'current': None} for url, src in before.items() if url not in after]

def public_query(query: str) -> str:
    """Basic PII screening; not a full privacy classifier. Reject suspicious queries."""
    query = ' '.join(query.split())
    if re.search(r'[^\s@]+@[^\s@]+\.[^\s@]+|(?:\+?\d[\d\s().-]{7,}\d)|\b(?:api[_ -]?key|password|secret|token)\s*[:=]', query, re.I):
        return ''
    return query[:240]
