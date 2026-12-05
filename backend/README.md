# Autonomous Software Testing & Bug Investigation Agent — Backend

Multi-agent system that automates the testing lifecycle:
requirement → scenarios (human approval) → DOM-grounded test generation → execution →
evidence-based investigation → draft bug report (human approval) → regression test (human approval).

Nothing is faked or templated: when no LLM provider is reachable, LLM-dependent endpoints return
`503 llm_unavailable` and the run is escalated to a human. Every pipeline step runs under a
Supervisor with timeouts, bounded retries, an audit trail and human escalation.

## Quick start

```bash
cd backend
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium   # browser for generated tests (add firefox/webkit if BROWSER_ENGINE uses them)
cp .env.example .env              # then edit it (see Configuration)
python main.py                    # http://localhost:8000  (docs at /docs), auto-reload on code edits
```

Use `python main.py` rather than a plain `uvicorn main:app --reload`: the agent writes generated
tests as `.py` files into `generated_tests/`, and a plain `--reload` restarts the server on every
new file, leaving the API unresponsive until test generation finishes. If you prefer calling
uvicorn directly, add `--reload-exclude "generated_tests/*"`.


### Bundled application under test

`target_app/` is a small web shop (login with lockout, registration with validation, cart and
checkout). It gives the agent a reliable local target and real source code for mutation testing.

```bash
cd target_app
python -m uvicorn app:app --port 8080     # use the backend venv's python
```

Its behaviour is documented for the agent in `rag/corpus/demo_shop_*.md` (scoped to
`http://localhost:8080`). Allow-list it with `ALLOWED_TEST_ENVIRONMENTS=["http://localhost:8080"]`.

### Dashboard

```bash
cd test-agent-dashboard
npm install
npm run dev                        # http://localhost:5173
```

## Configuration (`backend/.env`)

| Variable | Purpose |
|---|---|
| `ALLOWED_TEST_ENVIRONMENTS` | JSON list of origins tests may run against (FR8) |
| `BLOCKED_PRODUCTION_DOMAINS` | Domains that can never be allow-listed |
| `API_KEY`, `AUTH_ALLOW_LOCALHOST` | API key for non-localhost callers |
| `ADMIN_API_KEY` | Required (as `X-Admin-Key`) to add/remove environments or reset RAG — even on localhost. Empty = manage environments only in `.env` |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY` | Cloud providers, tried in role order (`llm/providers.yaml`) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS` | Local last-resort fallback (e.g. `http://localhost:11434`, `qwen3.6:latest`, `300`) |
| `LLM_MAX_ATTEMPTS` | `0` = try every configured provider |
| `LLM_COOLDOWN_MAX_WAIT_SECONDS` | When all providers are rate-limited, wait up to this long for the next one |
| `CONFIDENCE_THRESHOLD` | Investigations below it require human review before a bug can be drafted (FR14) |
| `RETRY_LIMIT`, `TEST_EXECUTION_TIMEOUT_SECONDS`, `FLAKE_MIN_SAMPLES` | Execution and flakiness (FR9/FR10) |
| `SUPERVISOR_STEP_TIMEOUT_SECONDS`, `SUPERVISOR_STEP_RETRIES` | Per-step timeout / retries before escalation |
| `AUTO_INVESTIGATE_FAILURES` | Failed execution → investigation → draft bug automatically |
| `MANUAL_TRIAGE_BASELINE_SECONDS` | Optional manual-triage baseline for the time-to-diagnosis comparison |
| `TARGET_APP_ORIGIN`, `MUTATION_MAX_MUTANTS`, `MUTATION_APP_PORT` | Mutation testing against the bundled app |
| `BUILD_VERSION` | Knowledge-base staleness marker (FR20) |

`OWNERS.yaml` maps URL paths / failure categories / keywords of the application under test to
owning teams. No match → "Unassigned" (the agent never guesses an owner).

## How the pieces work

| Component | File | Notes |
|---|---|---|
| Requirement Agent | `agents/requirement_agent.py` | Whole-word vague-term gate + LLM ambiguity check; scenarios cite only retrieved KB docs |
| Test Generation Agent | `agents/test_generation_agent.py` | Live DOM inspection → LLM step plan → deterministic compile (`execution/codegen.py`) → AST validation gate → one repair round |
| Execution Engine | `execution/runner.py` | Validates the URL, passes only the approved origin to tests (`TARGET_ORIGIN`), records every retry attempt |
| Evidence capture | `execution/pytest_evidence.py` | Screenshot, console errors, failed network requests, page URL/title at the moment of failure |
| Runtime guard | `execution/runtime.py` | Tests navigate by relative path; leaving the approved origin fails the test |
| Investigation Agent | `agents/investigation_agent.py` | All rules evaluated; causes outrank symptoms; confidence from evidence strength, corroboration, conflicts and human verdicts; LLM citations verified |
| Bug Report Agent | `agents/bug_report_agent.py` | Steps from the real scenario; owner from `OWNERS.yaml` rules |
| Regression Agent | `agents/regression_agent.py` | Replays the failing test's stored plan; awaits human approval |
| Supervisor | `agents/supervisor.py` | Timeouts, retries, `pipeline_events` audit trail, escalation to `needs_human` |
| Knowledge base | `rag/` | Front-matter `doc_type` + `applies_to` scoping; staleness = build version **or** changed source file |
| Mutation testing | `execution/mutation.py` | AST mutants of `target_app/app.py`, run against approved generated tests |
| Live view | `live/hub.py`, `api/live_routes.py`, `execution/live.py` | One chosen test per run streams frames, steps, console and network into the dashboard (`/live/<runId>`) |

### Live view

In the scenario review, mark one approved scenario **Watch live** and click **Approve, generate &
watch live**. Tests are generated and run (the live one plus the rest in parallel, `EXECUTION_CONCURRENCY`
at a time), and the dashboard opens the live page: the browser picture, the step list with the current
element outlined, console and network logs, pause/resume and a slow-motion slider. A failing test stops on
its failing screen with an **Investigate** link; automatic retries run headless and are not shown live.

- One viewer per live run; a second tab sees "Already being watched". Nothing is recorded.
- A pause lasts at most `LIVE_MAX_PAUSE_SECONDS` (default 300), then the test continues.
- Values typed into password fields appear as `••••` in the step list.
- The test subprocess reaches the backend at `LIVE_INGEST_URL` (default `ws://127.0.0.1:8000`); change
  it if the backend runs on another port.
- Live sessions live in the backend's memory: run **one** uvicorn worker. Behind nginx, the WebSocket
  block in `deploy/nginx.conf` is required.
- `LIVE_VIEW_ENABLED=false` turns it off; everything then runs headless.

## Tests

```bash
# from the repository root, with the backend venv
python -m pytest                 # default: offline, deterministic (fake LLM), real headless Chromium (Playwright) vs the bundled app
python -m pytest -m live -s      # real LLM providers from backend/.env end-to-end
```

The default suite never calls an LLM provider: `llm/fake.py` answers with schema-valid output
derived from each prompt. Browser tests start the bundled app on a free port automatically.
