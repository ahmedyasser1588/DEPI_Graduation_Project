# Market & Customer Research — v1.0.0

Tarek specialist module for the DEPI graduation project. Includes a standalone HTTP API, existing-repository integration installer, tests and reproducible examples. The name of the delivered ZIP follows the requested spelling. This is a **locally tested release candidate**, not an end-to-end certification of the team platform.

## Quick start (standalone, Windows)

Extract the entire ZIP. Double-click `run_local.bat` (requires Python 3.10+ and internet access for dependency installation on first run). Or from the extracted folder:

```powershell
python -m pip install -r requirements.txt
python standalone.py
```

Open http://127.0.0.1:8765/docs. Under POST `/research`, choose Try it out and use:

```json
{"request":"Research clinic software","mode":"demo"}
```

The demo uses explicitly fictional test data, not a live LLM. To test a second request use `ادرس سوق التجارة الإلكترونية`. For a deterministic TAM/SAM/SOM scenario use `mode: calculate` and provide the assumptions schema. The `/research/stream` endpoint streams stage completion events and a final result. The API is for local testing only (binds to localhost; no account authentication). Swagger UI may need internet for its frontend assets; the JSON API is usable independently.

For live standalone research, set credentials as environment variables (do not commit them). Configure `RESEARCH_MODEL` to an available Groq or OpenAI model that supports JSON object responses:

```powershell
$env:GROQ_API_KEY = "your-key"
$env:RESEARCH_MODEL = "your-supported-model-id"
$env:TAVILY_API_KEY = "your-key"
python standalone.py
```

Use `mode: live` instead of demo. `OPENAI_API_KEY` can be used instead of `GROQ_API_KEY` (unset Groq key if using OpenAI). Live mode refuses missing credentials; no automatic simulated fallback. HTTP adapter contracts were tested against simulated responses; actual live calls are not verified here. The standalone API does not access the team's database/RAG.

## QA status

31 passed, 1 skipped, no failures; actual local HTTP server smoke test passed. The skipped test requires LangGraph. See `QA_REPORT.md`, `TEST_RESULTS.txt`, `HTTP_SMOKE_TEST.txt`, and the labeled synthetic examples. Run `python -m pytest -q`, or install `requirements-graph.txt` and run again to exercise LangGraph. `test_all.bat` installs the graph extras and runs the suite on Windows. Original platform integration still requires a real local checkout and keys; do not claim it has been verified.

---

# Tarek — Evidence-First Market & Customer Research Agent

Independent implementation package for `ahmedyasser1588/DEPI_Graduation_Project`, based on the public `main` files inspected during this task. It does not overwrite the remote repository or make a commit. Apply on your own branch and review the diff with the team.

## What this implementation adds

- Five-stage LangGraph workflow: plan → collect → analyze → verify → package.
- Bounded parallel public searches using the project's existing `search_web()` and its configured search providers. Workspace context is retrieved with the existing scoped RAG function.
- Structured evidence IDs, URL deduplication, capture timestamps, exact-quote validation, and a separate AI semantic review. Failed or missing evidence is labeled and excluded from supported findings.
- Research topics: market landscape, competitors, customer segments / ICP, pain points, opportunities, market sizing. The model receives a typed output schema and generates atomic findings rather than an unsupported essay.
- Hypotheses and estimates are explicitly separated from observations. Customer-validation experiments are proposals (sample, method, success criterion), not fabricated interviews or results.
- Deterministic TAM/SAM/SOM scenario calculations from explicitly supplied assumptions. No market size is fabricated when assumptions are missing.
- Markdown deliverable plus structured JSON in the existing `DeliverableDraft`-compatible response contract, saved by the existing chat controller.
- Real stage-completion SSE events; the checked report is emitted only after review. It is not real-time token generation.
- Reusable snapshot comparison utility for changed search snippets. It does not schedule monitoring, re-fetch entire pages, or claim that a missing result means a competitor removed something.
- Direct chat and Alex delegation integration, preserving existing hire/subscription checks. Direct requests use the authenticated agent's catalog and workspace; delegation deliberately uses only workspace RAG instead of accidentally inheriting Alex's global catalog.

## Architecture

`chat_controller` / `Alex supervisor` → `run_research_agent` → `ResearchEngine` → LangGraph → existing LLM factory, search tool and RAG → structured report → existing deliverables persistence.

`ResearchEngine` supports injected model/search/RAG adapters for local testing without API credentials. The production wrapper uses the repository's existing LLM factory. No extra runtime packages beyond the repository's existing Pydantic, LangChain and LangGraph dependencies are introduced.

## Safe integration (Windows PowerShell)

1. Download and extract the ZIP into a directory **outside** the project.
2. Clone the team repo if you do not have it, or use your existing checkout. Ensure the working tree is clean. Start a branch:

```powershell
cd C:\path\to\DEPI_Graduation_Project
git status
git switch -c feature/tarek-research-agent
```

3. From the extracted package folder run a dry run first (replace paths):

```powershell
python install_research.py "C:\path\to\DEPI_Graduation_Project"
```

4. If all paths and anchors match, apply:

```powershell
python install_research.py "C:\path\to\DEPI_Graduation_Project" --apply
cd C:\path\to\DEPI_Graduation_Project
git diff --stat
git diff
```

The installer validates expected controller/supervisor anchors and Python syntax before writing. It refuses to replace non-placeholder research files and preserves an existing package `__init__.py`. It does not install dependencies, edit secrets, commit or push. If your teammates updated the same files or the branch differs, merge the small routing changes manually instead of forcing replacement. Existing project files are only edited after explicit `--apply`.

5. Follow the main repo setup and use your existing `.env` and database services. Configure at least one supported LLM provider and a permitted live search provider (Tavily or SerpAPI recommended; existing fallback search may fail). Never commit `.env` or keys. Start the existing backend and frontend as described by the project's README. Install dependencies in the correct environment for the project; production imports require LangGraph and the existing backend dependencies.

## Offline tests

From the extracted ZIP folder (Python 3.10+):

```powershell
python -m pip install "pydantic>=2.6.4" pytest
python -m pytest -q
```

To also run the conditional LangGraph integration test, use the project environment with its compatible LangGraph dependency installed. The current authoring environment had no LangGraph and no network access to GitHub; therefore the graph-runtime test was skipped. The other tests use explicit simulated search/model fixtures, not live research results. The installer tests use synthetic controller files with the inspected anchors; they do not prove installation against a fresh checkout.

## Live demo checklist (after integration)

1. Log into a workspace and hire Tarek.
2. Add a business brief to the workspace knowledge base if available.
3. Ask: `Research the clinic management software market in Egypt. Compare available competitors and pricing, identify customer pain points and ICP hypotheses, and suggest a way to validate demand. Cite your sources.`
4. Observe actual stage events, the response, source IDs, capture timestamps and limitations. Click through sources manually before relying on figures. Verify `Deliverables` contains the report and structured metadata persists in MongoDB.
5. Disable the web search provider or simulate a provider outage; confirm limited evidence rather than invented market facts.
6. Ask Alex for competitor research while Tarek is hired and repeat in a workspace where Tarek is not hired. Confirm correct delegation and marketplace upsell, without subscription bypass.
7. Test direct Arabic and English questions, cross-workspace separation, and prompts embedded in retrieved snippets. Review source links and ensure the frontend sanitizes rendered Markdown.

### Deterministic market sizing via chat

Send this as a single chat message (illustrative numbers, NOT real market evidence):

```text
TAM_INPUT: {"total_eligible_customers":10000,"annual_revenue_per_customer":100,"serviceable_share":0.25,"obtainable_share_of_sam":0.04,"currency":"USD","basis":"illustrative","rationale":"Demo assumptions only"}
```

Expected: TAM 1,000,000 USD/year, SAM 250,000 USD/year, SOM 10,000 USD/year. The calculation uses no search or model call; `basis` is explicitly marked. Programmatic callers can also provide `MarketAssumptions` to the normal research workflow. A conversational form or automatic input extraction is not implemented.

## Limitations and next improvements

- The existing web adapter returns snippets and URLs, not full scraped pages. Exact matching and AI review improve traceability but do not independently establish factual truth. No source date is invented; capture timestamp is distinct from publication date. Confidence is not a calibrated probability.
- Public review text is anecdotal; no surveys, customer panels, contact outreach or interviews are executed. Proposed validation is not actual customer validation. No proprietary audience datasets are connected.
- No full competitor tracking scheduler, long-term snapshot store, custom analytics dashboard or report export implementation is added. The existing platform can render and save a Markdown deliverable. Structured findings can later power dedicated comparison and persona cards.
- Public-query screening is a basic PII filter, not a comprehensive data-loss-prevention solution. Never put private customer or business information into a public research prompt. The planner receives only the current user request, not workspace data; synthesized workspace context still goes through the configured model provider under the application's policies.
- Live search, LLM credentials, database persistence, full LangGraph execution, frontend display, delegation and cross-workspace behavior need actual integration testing. The package is a working tested **core implementation**, not a certified production deployment or proven superiority over commercial tools.

## Benchmark targets

Use comparable research prompts and known source fixtures to evaluate valid source-ID rate, correct quote rate, unsupported-claim rate, source diversity, completion time, search cost and user-rated actionability. Compare with the existing general chat path before claiming an improvement. Commercial reference concepts: MarketAgent (competitor intelligence), SparkToro (audience research), Outset (customer interview workflows), Soloop (validation separation), Loop Research (citation-focused reporting). Do not claim equal data access or coverage.
