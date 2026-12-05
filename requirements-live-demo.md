# Live Browser Demonstration — Expanded Requirements (grill-me)

**Feature request (original):** "After taking the user's requirements, show the live demonstration of testing, i.e. the browser."

**Status:** Answers confirmed by the user on 2026-12-05. Items marked *(assumed)* were not asked and need a yes/no.

---

## 1. Scope & Constraints

- **What is shown:** a live view of ONE selected test case executing in a real browser, streamed into the React dashboard (`test-agent-dashboard`). All other test cases in the run keep running headless in the background, as today.
- **Where:** inside the dashboard (new "Live run" panel), not a pop-up Chrome window.
- **Environments:** must work both locally (backend :8000 + Vite :5173) **and** on the deployed setup behind `deploy/nginx.conf`. The server has no display, so the browser stays headless and frames are streamed.
- **Engine:** migrate test execution from **Selenium → Playwright** (user decision). See §6: this is the largest part of the work.
- **Stream quality:** ~5–10 fps JPEG screencast.
- **Viewers:** one viewer, view-only (no taking over the page).
- **Persistence:** live only. No video/frame recording is stored.
- **Hard constraints:** existing FR8 allow-list (`extract_safe_origin`) still applies to the live run; FR11 failure evidence (screenshot, console, network) still captured and saved as today.
- **Users:** QA engineers / demo audiences watching the agent test an app they described in plain language. Tolerance: a dropped stream must never fail or hang the test itself.

## 2. Data Model

- **Entities touched:** `TestRun` 1→many `Scenario` 1→1 `TestCase` 1→many `Execution`.
- **New field:** `Scenario.watch_live` (bool) *or* `TestRun.live_test_case_id` (nullable FK) — exactly 0 or 1 live test per run. *(assumed: `TestRun.live_test_case_id`, simpler invariant)*
- **New field:** `Execution.mode` = `headless | live` so the Executions page can label it.
- **`TestCase.framework`** default changes from `"selenium"` to `"playwright"`. The existing 205 Selenium files in `backend/generated_tests/` are **regenerated as Playwright from their stored `TestCase.plan`**; old Selenium files are deleted. Rows without a plan are regenerated from their scenario.
- **No frame storage** (live only). Live session state (current step, status) is in memory on the backend, keyed by execution id; lost on backend restart — acceptable.

## 3. Behavior & Workflows

**Happy path**
1. User submits a requirement on the Requirements page.
2. Requirement agent produces scenarios → `ScenarioReviewModal` opens.
3. Modal shows a **"Watch live" radio** per scenario; the first is selected by default.
4. User approves → tests are generated → execution starts automatically.
5. Dashboard navigates straight to the **Live run** panel for the chosen test.
6. Panel shows:
   - browser frames (~5–10 fps),
   - **step list** (e.g. "Open /login", "Type username", "Click Login") with the active step highlighted and ✓/✗ per step,
   - **element highlight**: the target element is outlined just before each click/type,
   - **console & network log** streaming beside the browser,
   - **slow-motion slider** (0–2 s between actions, default 0.5 s) and **pause/resume**.
7. On pass: final frame stays, banner "Passed in N s", link to the Execution record.

**Failure**
- Stream **freezes on the failure frame** with the error message and the failing element highlighted, plus an **"Investigate"** button linking to the investigation agent result for that execution.
- Automatic retries (FR9) run **headless in the background**, not in the live view; their outcomes appear in the Execution record as today.

**Edge cases**
- Viewer closes the tab mid-run → test continues; the slot is freed, and reopening shows the live view again if still running, otherwise the result. *(assumed)*
- Second browser tab opens the same live view → **first viewer keeps it**; the second sees "Already being watched" and only the final result.
- Pause → the test's timeout clock is suspended while paused; **a pause lasts at most 5 minutes**, then the test resumes automatically.
- Generation fails for the chosen test → live panel shows the error and offers to watch the next scenario instead. *(assumed)*
- Approval with zero scenarios selected for live is not possible (radio always has one selected).

**Side-effects / notifications:** new `PipelineEvent` rows for `live_started`, `live_paused`, `live_finished`. No email/webhook.

## 4. Integration & Dependencies

- **Playwright (Python)** replaces Selenium in `execution/browser.py`, `codegen.py`, `locators.py`, `runtime.py`, `pytest_evidence.py`, `test_generation_agent.py`, `regression_agent.py`, and test suites `backend/tests/test_api.py`, `test_hardening.py`, `tests/test_section3_exe.py`, `tests/test_section4_inv.py`, `tests/pipeline_helpers.py`. Requires `playwright install chromium` in setup and deploy.
- **Streaming path:** generated test runs in a pytest **subprocess** → Playwright CDP session `Page.startScreencast` + action hooks → frames/steps/console sent to the backend (local WebSocket or HTTP POST to an internal endpoint with a per-run token) → backend fans out over **WebSocket** `GET /api/v1/executions/{id}/live` → dashboard.
- **Control path (pause/slow-mo):** dashboard → WebSocket message → backend → subprocess (polls a control channel between steps).
- **Sequencing:** approve → generate all tests → live test and headless tests start **in parallel**.
- **Failure handling:** if the stream channel breaks, the test keeps running headless and the panel shows "stream lost — result will appear when finished". Never retry the test because of a stream failure.
- **nginx:** add a `location /api/v1/executions/~/live` block with `proxy_set_header Upgrade/Connection` and long `proxy_read_timeout` for WebSockets.

## 5. Non-Functional

- **Performance:** first frame visible ≤ 3 s after execution start; 5–10 fps; JPEG quality ~60, max width 1280 px; ≤ ~1 Mbps per viewer.
- **Security:** live socket requires the same auth as the API (if any) plus run id; internal frame-ingest endpoint bound to localhost or token-protected so outsiders cannot inject frames. **Values typed into password fields show as `••••` in the step list and logs** (frames show the page as rendered, where password inputs are already masked).
- **Concurrency:** one live browser per run; **several runs may each have their own live view at the same time** (no server-wide limit). Each run's live view has its own single-viewer slot.
- **Browser:** not restricted to Chromium. Chromium uses CDP `Page.startScreencast`; Firefox/WebKit have no screencast API, so they fall back to screenshot polling (~2–5 fps).
- **Observability:** log stream start/stop, fps, dropped frames; `PipelineEvent` entries above.
- **Tests:** unit tests for the step/highlight hooks and control channel; integration test that a live run against `target_app/` emits ≥ 1 frame and a final status; existing suites re-pass after the Playwright migration.

## 6. Trade-offs & Assumptions

**Out of scope**
- Recording / replay of live sessions (user chose live only).
- Watching more than one test live, or a grid of browsers.
- Viewer taking control of the page.
- Live view of automatic retries.

**Key assumptions (confidence)**
- Playwright's CDP screencast works headless on the deploy server — HIGH.
- Running several live runs at once fits the server's CPU/RAM (each is a full browser plus ~1 Mbps of frames) — MEDIUM; worth a load check on the deploy box.
- Every existing generated test has a usable `TestCase.plan` to regenerate from — MEDIUM; ones without fall back to scenario-based regeneration.
- Regression tests replay from `TestCase.plan` (step JSON), so they can be recompiled to Playwright — HIGH (plan column exists).

**Cost-benefit / biggest risk**
- The Playwright migration is most of the effort (≈10 backend files + 5 test files + codegen templates), while the live view itself is a smaller add-on. A cheaper path exists: keep Selenium and connect to the same Chrome's DevTools port for `Page.startScreencast`. The user chose Playwright; recommend doing it as **Phase 1 (migration, all existing tests green)** and **Phase 2 (live view)** so the migration can be verified on its own.

**Blind spots**
- Element highlight changes the DOM/CSS briefly — it must be removed before the action so it can't affect what the test asserts.
- Slow-mo and pause change timing; flaky-test detection (FR9/flakiness_score) should ignore the live run's duration.
- Vite dev proxy must forward WebSockets (`ws: true`) for local use.

**Rollback plan**
- Phase 2 behind a setting `LIVE_VIEW_ENABLED` (default on); turning it off falls back to all-headless.
- Phase 1 on its own branch; `TestCase.framework` keeps the value per test so old Selenium rows remain identifiable.

---

## Decisions log (2026-12-05)
| Question | Decision |
|---|---|
| Existing Selenium tests | Regenerate as Playwright from stored plans; delete old files |
| Live vs headless ordering | In parallel |
| Second viewer | First viewer keeps it; others see "Already being watched" |
| Pause limit | Max 5 minutes, then auto-resume |
| Password masking | Yes, in step list and logs |
| Server-wide live limit | None — several runs may be live at once |
| Live browser | Not limited to Chromium (Firefox/WebKit use screenshot polling) |
