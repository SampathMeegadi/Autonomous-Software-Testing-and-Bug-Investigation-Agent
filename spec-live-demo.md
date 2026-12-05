# Technical Spec — Playwright Migration + Live Browser Demonstration

**Source:** [requirements-live-demo.md](requirements-live-demo.md) (decisions confirmed 2026-12-05)
**Status:** Draft for review. No code written yet.

Delivered in two phases, each on its own branch and merged only when green:

| Phase | Goal | Done when |
|---|---|---|
| **1. Playwright migration** | Every generated test runs on Playwright instead of Selenium; behaviour unchanged | All backend + `tests/` suites pass; the 205 existing tests are regenerated; mutation campaign still runs |
| **2. Live view** | One chosen test streams live into the dashboard | Live run against `target_app/` shows frames, steps, highlight, console/network, slow-mo, pause, freeze-on-failure, locally and behind nginx |

---

## Why this is tractable

The LLM never writes Python: it produces a step plan (`GeneratedTestPlanLLM`) that `execution/codegen.py` compiles into code, and every `TestCase.plan` is stored. So the migration is a change to **the compiler and its runtime helpers**, not to the agents' prompts, and old tests can be recompiled from their plans. The same step plan is also exactly what the live step list needs.

---

## Phase 1 — Playwright migration

### 1.1 Dependencies
- `backend/requirements.txt`: add `playwright` (not `pytest-playwright`: the browser is managed by our own helpers, as today); remove `selenium` once nothing imports it.
- Setup step: `python -m playwright install --with-deps chromium firefox webkit` — add to `backend/README.md` and to deploy instructions.
- Settings (`config/settings.py`): `BROWSER_ENGINE: Literal["chromium","firefox","webkit"] = "chromium"`.

### 1.2 Files changed

| File | Change |
|---|---|
| `execution/browser.py` | Replace Selenium driver factory with `create_browser_session(engine, page_load_timeout) -> BrowserSession` holding `playwright`, `browser`, `context`, `page`, and captured `console[]` / `network[]` lists (via `page.on("console")`, `page.on("requestfailed")`, `page.on("response")` for status ≥ 400). `close_browser_session()` closes all. Keep the Chrome→Edge fallback as Chromium → `channel="msedge"`. |
| `execution/runtime.py` | `open_path(session, path)` uses `page.goto`; `assert_on_target(session)` uses `page.url`; `browser_error_code` reads Playwright's goto error (`net::ERR_*`). `new_driver/close_driver` become `new_session/close_session`. Add `step(idx, action, description, value=None)` context manager — no-op in Phase 1, used by Phase 2 for live events. |
| `execution/locators.py` | Keep the `LocatorChain` and fallback order (FR6). Map each strategy `by` → Playwright locator: `id`→`#id`, `css`→css, `xpath`→`xpath=`, `name`→`[name=…]`, `link_text`→`page.get_by_role("link", name=…)`, `text`→`get_by_text`. `find_element` returns a `Locator` that resolved within timeout (`locator.first.wait_for(state=…)`); `find_and_click` / `find_and_type` use `click()` / `fill()`. Same function names and return types (bool / element-or-None) so codegen changes stay small. |
| `execution/codegen.py` | Emit Playwright code: `self.page`/`self.session` instead of `self.driver`; `WebDriverWait(...EC.url_contains)` → a runtime helper `wait_url_contains(session, frag, timeout)` (keeps the generated code free of `re`/`expect` and the validator rules simple); `Select(...)` → `locator.select_option(value=/label=)`; `el.text` → `locator.inner_text()`; `get_attribute('value')` → `input_value()`. Wrap every step in `with step(idx, action, desc, value):`. Imports allow-list: replace `selenium` with `playwright`; `_FORBIDDEN_ATTRS` swaps `execute_cdp_cmd` for `new_cdp_session`, `evaluate`, `add_init_script`, `route`. `framework` value becomes `"playwright"`. |
| `execution/pytest_evidence.py` | Find the `BrowserSession` on the test instance; screenshot via `page.screenshot(full_page=True)`; console/network from the session's captured lists; `page.url`, `page.title()`. Output format of `evidence.json` unchanged, so `runner.py` and the investigation agent need no change. |
| `agents/test_generation_agent.py` | `inspect_dom` uses a Playwright session (`page.evaluate` for the element walk) instead of Selenium; output dict unchanged. `"framework": "playwright"`. |
| `agents/regression_agent.py` | `"framework": "playwright"`. |
| `db/models.py`, `api/schemas.py` | Default `framework="playwright"` (4 places). |
| `backend/tests/test_api.py`, `test_hardening.py`, `tests/test_section3_exe.py`, `test_section4_inv.py`, `pipeline_helpers.py` | Update Selenium mocks/fixtures to Playwright equivalents; validator tests assert new forbidden attrs. |

`runner.py`, `mutation.py`, routes and the investigation/bug-report agents are untouched in Phase 1: they deal with files, subprocesses and `evidence.json`, not the browser API.

### 1.3 Regenerating the existing tests
New script `backend/scripts/regenerate_playwright.py` (one-off, idempotent):
1. For each `TestCase` (and `RegressionTest`) with `framework != "playwright"`:
   - if `plan` is set → `compile_plan` + `build_module` → `write_test_file` → update `test_code`, `file_path`, `selectors`, `framework`; delete the old file.
   - else → mark `status="needs_regeneration"` and list it in the summary (regenerated via the normal generation endpoint from its scenario, which needs the LLM).
2. Delete orphan `.py` files in `generated_tests/` that no row points to.
3. Print counts: recompiled / needs LLM regeneration / failed (with reason).
Run with `--dry-run` first. Back up `test_agent.db` before the real run (the repo already has a `.bak` pattern).

### 1.4 Phase 1 verification
- `pytest backend/tests` and `pytest tests` green (excluding `test_live_e2e.py` unless the target app is running).
- Start `target_app`, generate + execute a requirement end-to-end; failure evidence (screenshot, console, network) appears on the Executions page as before.
- Run the mutation campaign once; mutation score is within ±5 points of the last Selenium run.

---

## Phase 2 — Live view

### 2.1 Data model (`db/models.py`; `db/session.py` auto-adds columns on startup)
- `TestRun.live_test_case_id: String(36) | None` — FK `test_cases.id`. Invariant: if set, it belongs to this run.
- `Scenario.watch_live: Boolean = False` — set at approval; at most one `True` per run (enforced in the approve route). Copied to `TestRun.live_test_case_id` when that scenario's `TestCase` is created.
- `Execution.mode: String(16) = "headless"` — `headless | live`.

### 2.2 API

| Method / path | Purpose |
|---|---|
| `POST /api/v1/test-runs/{rid}/scenarios/approve` | Body gains optional `live_scenario_id` (must be one of `scenario_ids`; default = first). Body gains optional `auto_run: bool = false` — when true, approval chains **generate → execute** in one background task (`_run_generate_and_execute_task`). Response adds `live_scenario_id`. |
| `GET /api/v1/test-runs/{rid}/live` | `{execution_id, status: waiting|generating|running|paused|passed|failed|error|none, viewer_attached: bool}` — lets the dashboard find the live execution after navigation. |
| `WS /api/v1/executions/{eid}/live` | **Viewer socket.** Auth: same rule as `require_auth_outside_localhost`, key passed as `?api_key=` or `Sec-WebSocket-Protocol` (browsers can't set headers on WS). First viewer gets the slot; a second connection receives `{"type":"rejected","reason":"already_watched"}` then close code 4409. Slot is released on disconnect. |
| `WS /internal/live/{eid}` | **Ingest socket** used only by the pytest subprocess. Accepts only `127.0.0.1`/`::1` and a per-execution random token (`LIVE_TOKEN`, 32 bytes, compared with `hmac.compare_digest`). Not proxied by nginx. |

### 2.3 Message protocol (JSON text frames; frames as base64 JPEG)

Subprocess → backend → viewer:
```
{"type":"hello","engine":"chromium","viewport":{"w":1280,"h":720},"steps":[{"idx":1,"action":"navigate","description":"..."}, ...]}
{"type":"frame","ts":..., "data":"<base64 jpeg>"}          # 5–10 fps
{"type":"step","idx":3,"state":"running"|"passed"|"failed","value":"••••"|..., "box":{"x":..,"y":..,"w":..,"h":..}}
{"type":"console","level":"error","text":"...","url":"..."}
{"type":"network","method":"GET","url":"...","status":500}
{"type":"paused"} / {"type":"resumed","reason":"user"|"timeout"}
{"type":"done","status":"passed"|"failed"|"error","error":"...","execution_id":"..."}
```
Viewer → backend → subprocess:
```
{"type":"pause"} {"type":"resume"} {"type":"slowmo","ms":0..2000}
```
Backend keeps the last `hello`, the step states, and the **latest frame** per execution so a viewer who connects late sees the current state immediately. Nothing is stored after `done` + 60 s (live only).

### 2.4 Backend live hub — new `backend/live/hub.py`
- In-memory `dict[execution_id, LiveSession]` with: ingest socket, viewer socket (or None), last hello / steps / frame, pending control queue, token.
- Fan-out: ingest messages forwarded to the viewer if attached; frames dropped (not queued) if the viewer's send buffer is busy — never back-pressure the test.
- **Single uvicorn worker required** (in-memory hub). Documented in `deploy/`; multi-worker would need Redis pub/sub — out of scope.
- Several live sessions can exist at once (one per run); no server-wide cap.

### 2.5 Subprocess side — `execution/live.py` (imported by runtime, not by generated tests)
- Enabled only when env `LIVE_URL` + `LIVE_TOKEN` are set (runner sets them for the live test's **first attempt only**; retries run headless → requirement "retries not shown live").
- Opens a sync WebSocket (`websockets.sync.client`) to the ingest URL; on any error it disables itself and the test continues headless.
- **Frames:**
  - Chromium: `cdp = context.new_cdp_session(page)`; `Page.startScreencast {format:"jpeg", quality:60, maxWidth:1280, everyNthFrame:1}`; on `Page.screencastFrame` → forward + `Page.screencastFrameAck`. Throttled to ≤ 10 fps.
  - Firefox / WebKit: `page.screenshot(type="jpeg", quality=60)` every ~300 ms during waits (≈ 2–5 fps).
  - Playwright's sync API dispatches events only inside Playwright calls, so all waiting (slow-mo, pause) uses `page.wait_for_timeout(…)` in small slices, which keeps frames flowing.
- **`step()` context manager** (from runtime):
  1. Before: send `step running`; for element actions resolve the locator, get `bounding_box()`, inject a temporary outline overlay (`position:fixed` div in a closed shadow root, `pointer-events:none`), wait slow-mo ms, **remove the overlay**, then perform the action — so the highlight never affects what the test reads or clicks.
  2. After: send `step passed`; on exception send `step failed` with the box, re-add the overlay, push one final frame, then re-raise. → **freeze on failure frame**.
  3. Between steps, drain control messages: `pause` blocks (in 250 ms `wait_for_timeout` slices) until `resume` or **5 minutes**, then auto-resumes and sends `resumed reason:"timeout"`.
- **Password masking:** for `type` steps, if the target element's `type` attribute is `password` (or the locator/description matches `/pass(word)?|pwd|secret|pin/i`), the `value` field sent is `"••••"`. Also applied when the same value is written to execution logs.
- **Timeout:** the runner's subprocess timeout for the live attempt is `TEST_EXECUTION_TIMEOUT_SECONDS + 300 s` (max pause) + `steps × 2 s` (max slow-mo).

### 2.6 Runner / orchestration changes
- `runner.run_pytest_attempt(..., live: LiveConfig | None = None)`: when given, set `LIVE_URL`, `LIVE_TOKEN`, `LIVE_SLOWMO_MS` env and extend timeout; register/unregister the session in the hub.
- `_run_test_run_execution_task`: run the live test case and the headless ones **in parallel** — `ThreadPoolExecutor(max_workers=settings.EXECUTION_CONCURRENCY)` (default 3), each thread with its own DB session. Live test's `Execution.mode="live"`.
- Flakiness: the live attempt's `duration_ms` is excluded from timing-based flake stats (FR9) — `attempts[0].live = true`.
- New `_run_generate_and_execute_task`: generation task as today, then execution task, with `PipelineEvent`s `live_started`, `live_paused`, `live_resumed`, `live_finished`.

### 2.7 Dashboard (`test-agent-dashboard/src`)
- `components/ScenarioReviewModal.tsx`: "Watch live" radio per approved scenario (default first); primary button becomes **"Approve, generate & watch live"** → `approveScenariosBatch(rid, ids, {live_scenario_id, auto_run:true})` → `navigate(/live/${rid})`. The existing separate "Generate" button stays for non-live use.
- New route `/live/:runId` → `pages/LiveRun.tsx`:
  - polls `GET /test-runs/{rid}/live` until an `execution_id` exists (shows "Generating tests…" meanwhile), then opens the viewer WS.
  - **Browser pane**: `<img>` updated per frame (object URL from base64), aspect ratio from `hello.viewport`.
  - **Step list**: from `hello.steps`; running = spinner, passed = ✓, failed = ✗; masked values shown as sent.
  - **Highlight**: overlay box drawn over the `<img>` from `step.box` (scaled), in addition to the in-page outline.
  - **Console & network tabs**: append-only lists, errors and status ≥ 400 in red.
  - **Controls**: pause/resume button, slow-mo slider 0–2000 ms (default 500).
  - **States**: "Already being watched" (close 4409), "Stream lost — result will appear when finished" (unexpected close → fall back to polling the execution), **failure**: frozen last frame + error text + **Investigate** button → `/investigations?executionId=…`; **pass**: banner + link to the Execution.
- `api/client.ts`: `getLiveStatus`, `openLiveSocket(eid)` building `ws(s)://` from `BASE_URL`, `approveScenariosBatch` extra options.
- `Sidebar.tsx`: "Live" entry shown while a live run is active.

### 2.8 Deployment
- `deploy/nginx.conf`: new block before `/api/`:
  ```
  location ~ ^/api/v1/executions/[^/]+/live$ {
      proxy_pass http://fastapi_backend;
      proxy_http_version 1.1;
      proxy_set_header Upgrade $http_upgrade;
      proxy_set_header Connection "upgrade";
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
      proxy_read_timeout 900s;
      proxy_send_timeout 900s;
  }
  location /internal/ { return 404; }
  ```
- Uvicorn: `--workers 1` (hub is in-memory). Browsers installed with `playwright install --with-deps`.
- Local dev needs no proxy change: the dashboard already calls `http://localhost:8000` directly, so the WS goes there too.

### 2.9 Settings (`config/settings.py`, `.env.example`)
`LIVE_VIEW_ENABLED=true`, `LIVE_MAX_FPS=10`, `LIVE_JPEG_QUALITY=60`, `LIVE_MAX_WIDTH=1280`, `LIVE_DEFAULT_SLOWMO_MS=500`, `LIVE_MAX_PAUSE_SECONDS=300`, `EXECUTION_CONCURRENCY=3`, `BROWSER_ENGINE=chromium`.
`LIVE_VIEW_ENABLED=false` → `auto_run` still chains generate → execute but everything runs headless; `/live` page shows "Live view disabled".

### 2.10 Tests
- **Unit** (`backend/tests/test_live.py`): hub single-viewer rule (second viewer gets 4409); ingest rejects non-localhost and bad token; password masking; control queue (pause → 5-min auto-resume, with time mocked); frames dropped, not queued, when viewer is slow.
- **Codegen**: compiled code wraps each step in `step(...)`; validator rejects `new_cdp_session`/`evaluate` in generated code.
- **Integration** (`tests/test_section12_live.py`): start `target_app`, approve with `auto_run` and a live scenario → viewer WS receives `hello`, ≥ 1 `frame`, step events in order, `done`; a deliberately failing scenario ends with `step failed` + `done failed` and the Execution has evidence.
- **Parallelism**: run with 3 scenarios; live + 2 headless executions overlap in time.
- **Manual**: watch a run in the dashboard locally and through nginx (`docker`/VM), on Chromium and Firefox.

---

## Risks & mitigations
| Risk | Mitigation |
|---|---|
| Locator semantics differ (Selenium `link_text`, `.text` whitespace) → regenerated tests fail where Selenium passed | Phase 1 gate: run regenerated suite against `target_app`, compare pass/fail per test with the last Selenium executions; fix mapping before Phase 2 |
| Parallel browsers overload the server (several live runs + concurrency 3 each) | `EXECUTION_CONCURRENCY` setting; load check on the deploy box before enabling for others |
| In-memory hub breaks with multiple uvicorn workers | Documented single-worker requirement |
| Sync Playwright starves screencast events during long Python-side work | All waits go through `wait_for_timeout` slices; frame rate checked in integration test |
| Highlight overlay alters page | Removed before the action; inside a closed shadow root with `pointer-events:none` |

## Out of scope
Recording/replay, multiple tests live per run, multiple viewers per live run, viewer controlling the page, showing retries live, multi-worker/Redis hub.

## Rollback
- Phase 2: `LIVE_VIEW_ENABLED=false`.
- Phase 1: separate branch; DB backup taken before running `regenerate_playwright.py`; `TestCase.framework` identifies converted rows.
