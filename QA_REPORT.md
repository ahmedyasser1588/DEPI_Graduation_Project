# Market & Customer Research | QA report

## Verified during packaging

- Python 3.13.5; Pydantic 2.13.5; FastAPI 0.128.2; httpx 0.28.1; pytest 9.0.2.
- Automated tests: 31 passed, 1 skipped, 0 failures. See TEST_RESULTS.txt.
- Actual local Uvicorn server: GET /health, two POST /research scenarios (English clinic software and Arabic e-commerce), and POST /research/stream all returned HTTP 200. The two reports are in examples/ and are **synthetic**, not real market research.
- Repeated requests produced different fixtures; no previous report was reused.
- HTTP adapter tests used httpx.MockTransport for simulated Groq, OpenAI and Tavily responses. Checked authorization header construction, provider URL, request/response formats, search failure (503), LLM rate limiting (429), and no-key refusal (503). These are not live provider calls.
- Deterministic market-size calculation, citation ID and quote validation, deduplication, unsupported finding exclusion, proposed experiments, Arabic report labels, input validation, provider failure, basic PII filtering, RAG scoping, snapshot comparisons, installer dry-run and idempotency: covered by automated tests.
- Read public GitHub source for the project's search, RAG, controller, LLM factory and supervisor. Confirmed function signatures and the three controller/supervisor insertion anchors by inspection. The installer was tested on a synthetic checkout; this does NOT establish full integration.

## Blocked / still required before release

| Check | Status | Blocker / what to do |
| --- | --- | --- |
| Real LangGraph execution | Skipped | Package unavailable in this environment; run test_all.bat or install requirements-graph.txt on an internet-connected machine and repeat tests. |
| Live Groq/OpenAI/Tavily | Not run | No configured credentials were supplied for the task; runtime DNS also blocked external GitHub/PyPI access. Run a real query with authorized credentials. |
| Installer against actual clone | Not run | git ls-remote failed: could not resolve host github.com. The exact source was inspected through web access, not downloaded into the runtime. |
| Original frontend, database, login/hire, Alex delegation and scoped RAG persistence | Not run | Requires actual project checkout, its dependencies, database, frontend and authorized keys. Follow the acceptance checklist in README.md. |
| Browser/mobile/keyboard UI | Not run | This is an agent/backend module and standalone HTTP API, not a replacement frontend. HTTP docs endpoint responded; visual browser behavior was not exercised. |
| External truth, quality benchmark vs commercial tools | Not established | Synthetic tests verify behavior, not live research accuracy or comparative superiority. Verify facts against full source pages and run a benchmark with real data. |

## Test scenario inputs and outcomes

| Input/action | Expected | Observed |
| --- | --- | --- |
| English clinic request, demo | Clinic fixture, clear demo label | Passed |
| Arabic e-commerce request after clinic | Different retail fixture, Arabic heading | Passed |
| Mock unsupported 10 million customers claim | Excluded from conclusions | Passed |
| Mock Tavily 503 | Limited evidence, no asserted facts | Passed |
| Mock LLM 429 | Clarification/unavailable, no invented report | Passed |
| No keys in live mode | HTTP 503 | Passed |
| Calculate 1000 x 120, SAM 40%, SOM 10% | SOM 4800 USD/year | Passed |
| Stream | Five stage completions followed by result | Passed |

No remote repository changes or pushes were made. The standalone service uses sequential execution of the same five nodes; production integration uses LangGraph. Standalone demo is explicitly synthetic; live mode does not silently fall back to simulated research.
