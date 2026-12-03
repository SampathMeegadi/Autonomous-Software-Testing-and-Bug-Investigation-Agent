# Test Report — Autonomous Testing & Bug Investigation Agent

**Date:** 2026-12-02
**Environment:** Windows 11, Python 3.14 (backend venv), headless Chrome via Selenium Manager, React 19 + Vite 8

## How to reproduce

```bash
python -m pytest                 # default suite: offline, deterministic, real browser vs bundled app
python -m pytest -m live -s      # live suite: real LLM providers from backend/.env
```

## Results

| Suite | What it exercises | Result |
|---|---|---|
| Default (`pytest`) | All agents, API, supervisor, codegen gate, allow-list, evidence capture, flakiness, metrics, **real headless-Chrome runs against the bundled Demo Shop**, **a real mutation campaign** | **237 passed, 0 failed** (2 live tests deselected) |
| Live (`pytest -m live`) | Real LLM providers: requirement → scenarios (KB-grounded) → DOM-grounded plans → generated tests executed against Demo Shop; LLM investigation with citation verification | **2 passed** — 3/3 generated tests passed against the app |
| Dashboard | `tsc -b`, `vite build` | Clean |
| UI smoke test | Dashboard → submit requirement → approve 2 scenarios → generate → execute, against an isolated backend | Generated test **passed** (4.8 s); no console errors; metrics show honest "not configured / not measured" states |

The default suite contains **no placeholder tests**: every test creates its own data and asserts
behaviour. (The previous report counted 16 empty `pass` tests and 26 tests that silently passed
when no data existed.)

## What changed relative to the previous report's claims

| Previous claim | Reality found | Now |
|---|---|---|
| Scenario/test generation for any requirement | Site-specific templates (`tomsmith`, the-internet.herokuapp.com) | LLM only, grounded in live DOM + target-scoped knowledge base; no fallback templates |
| RAG improves scenarios | Extra "RAG" scenarios were hardcoded | Citations verified against retrieved docs; compare view derives insights from real citations |
| Confidence-scored root cause | Fixed number per regex rule; first match wins | All rules evaluated, causes outrank symptoms, confidence from evidence + human verdicts; LLM citations verified |
| Failure screenshot | Fresh page load after the test ended | Screenshot, console, network, URL captured at the moment of failure |
| Allow-list enforced | Anyone on localhost could add origins; test files had baked-in URLs | Admin key required; tests receive only the validated origin and are origin-guarded at runtime |
| Regression from fixed bugs | Generic per-category templates; added to suite automatically | Replays the failing test's plan; human approval required |
| Metrics | Seeded data, hand-entered mutation results, hardcoded baseline | Measured only; automated AST mutation testing; baseline configurable |
| Supervisor (PRD §3) | Not implemented | Timeouts, retries, audit events, escalation to `needs_human` |

## Known limitations (honest list)

- Live LLM output varies run to run; the live suite asserts properties, not exact text. Free-tier
  provider quotas (Groq TPM limits, Gemini 503s, OpenRouter free models) cause fail-overs; the local
  Ollama fallback (`qwen3.6`, reasoning disabled) keeps the pipeline available.
- A timed-out supervisor step is abandoned, not force-killed (Python threads cannot be killed);
  pytest subprocesses have their own hard timeout.
- Owner resolution uses `OWNERS.yaml` rules about the application under test; CODEOWNERS / git blame
  of the target's repository is not integrated (the target's repo is not available to the agent).
- Mutation testing runs only against the bundled Demo Shop (it needs source code to mutate).
