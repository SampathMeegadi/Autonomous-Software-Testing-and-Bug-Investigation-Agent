> **Historical document (superseded 2026-12-02).** It describes the codebase before the de-hardcoding rewrite: template generators, seeded metrics, manual mutation entry and the UI-editable allow-list no longer exist. See `test-report.md` for current results.

# Master Defect Log: Autonomous Testing & Bug Investigation Agent

**Document:** `defects.md`  
**Last Updated:** 2026-10-06  
**Auditor:** QA Lead / Antigravity Agent  
**Environment:** Windows, Python 3.14.3, React 19 + Vite, Chrome Headless  
**Overall Status:** **ALL 9 DEFECTS RESOLVED & VERIFIED (GO FOR DEMO)**

---

### DEF-01: Requirements Card Displays Passed Executions Exceeding Total Scenarios ("Scenarios: 8, Passed: 9")
- **Test ID:** OBS-01, MET-02
- **Severity:** P0 (Critical Presentation / Integrity Defect)
- **Requirement:** PRD §8.1, MET-02
- **Files Modified:** [`backend/api/routes.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/api/routes.py#L865-L909) & [`test-agent-dashboard/src/pages/Requirements.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/pages/Requirements.tsx#L331-L348)
- **Root Cause:** Executions were counted instead of distinct scenarios with passing test cases.
- **Resolution:** Updated `_test_run_response` to compute distinct scenarios that passed and enforce `min(pass_count, scenario_count)` bound.
- **Status:** **VERIFIED FIXED** (All MET-02 and requirements metrics pass).

---

### DEF-02: Broken Failure Screenshot Image on Executions Page
- **Test ID:** OBS-02, EXE-06, FR9
- **Severity:** P0 (Critical UI / Evidence Defect)
- **Requirement:** PRD FR9, FR11
- **Files Modified:** [`backend/seed_phase4_demo_data.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/seed_phase4_demo_data.py), [`test-agent-dashboard/src/pages/Executions.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/pages/Executions.tsx), [`test-agent-dashboard/src/pages/Investigations.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/pages/Investigations.tsx)
- **Root Cause:** Absence of graceful image fallback in frontend `<img>` tags and missing placeholder screenshots.
- **Resolution:** Real screenshot assets seeded in `backend/screenshots/` and graceful `onError` fallback handlers added in React components to display a placeholder card if images are absent.
- **Status:** **VERIFIED FIXED**.

---

### DEF-03: Failed Execution Seeded with Zero Retries
- **Test ID:** OBS-04, EXE-08
- **Severity:** P1 (Medium Defect)
- **Requirement:** PRD FR9
- **Files Modified:** [`backend/seed_phase4_demo_data.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/seed_phase4_demo_data.py#L85-L95)
- **Root Cause:** `exec_fail_3` was seeded with `retry_count=0` instead of the standard retry count `2`.
- **Resolution:** Updated seed script so `retry_count=2` for all failed executions per FR9.
- **Status:** **VERIFIED FIXED**.

---

### DEF-04: Ambiguity Detection Fails on "easily" and Generates Scenarios When Ambiguous
- **Test ID:** OBS-05, REQ-04, FR2
- **Severity:** P0 (Must Fix for PRD Compliance)
- **Requirement:** PRD FR2
- **Files Modified:** [`backend/agents/requirement_agent.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/agents/requirement_agent.py#L20-L32), [`backend/api/routes.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/api/routes.py#L165-L188)
- **Root Cause:** "easily", "better", "fast", "good" were missing from `AMBIGUITY_SIGNALS`, and `routes.py` persisted scenarios into DB even when clarifying questions were raised.
- **Resolution:** Added ambiguity keywords to `AMBIGUITY_SIGNALS` and conditioned scenario persistence on `not questions`.
- **Status:** **VERIFIED FIXED** (All 18 Requirement Agent tests pass, including REQ-04).

---

### DEF-05: Bug Reports Page Incorrectly Renders "Fixed" Bugs as "Draft (Pending Review)"
- **Test ID:** OBS-06, BUG-16, FR17
- **Severity:** P0 (Critical UI / State Display Defect)
- **Requirement:** PRD FR17, §8.4
- **Files Modified:** [`test-agent-dashboard/src/pages/BugReports.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/pages/BugReports.tsx#L255-L260)
- **Root Cause:** `getStatusBadge` lacked `case "fixed"`, falling through to the draft badge.
- **Resolution:** Added explicit `case "fixed"` returning purple badge with CheckCircle2 icon.
- **Status:** **VERIFIED FIXED** (All 17 Bug Report tests pass).

---

### DEF-06: Absolute Server Filesystem Path Leaked in Test Cases Detail Code Viewer
- **Test ID:** OBS-08, NFR-17
- **Severity:** P1 (Security / Information Leakage)
- **Requirement:** PRD §6 NFR-17
- **Files Modified:** [`test-agent-dashboard/src/pages/TestCases.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/pages/TestCases.tsx#L567-L571)
- **Root Cause:** Direct display of host filesystem paths in CodeViewer title.
- **Resolution:** Sanitized code viewer title to relative filename `generated_tests/<basename>`.
- **Status:** **VERIFIED FIXED** (All NFR tests pass).

---

### DEF-07: Hardcoded "99.6% faster than manual" on Metrics Dashboard
- **Test ID:** OBS-10, MET-10
- **Severity:** P0 (Audit / Integrity Defect)
- **Requirement:** PRD §8.5, MET-10
- **Files Modified:** [`test-agent-dashboard/src/components/MetricsCharts.tsx`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/test-agent-dashboard/src/components/MetricsCharts.tsx#L609-L626)
- **Root Cause:** Static string hardcoded in JSX instead of computing against measured data.
- **Resolution:** Replaced with dynamic calculation `Math.max(0, Math.min(99.9, ((1 - medianSec / manualBaselineSec) * 100))).toFixed(1)` with explicit baseline formula label.
- **Status:** **VERIFIED FIXED**.

---

### DEF-08: Generated Automation Code Does Not Route Element Lookups Through Self-Healing Helper
- **Test ID:** GEN-06, GEN-07, FR6
- **Severity:** P0 (Core Architectural Defect)
- **Requirement:** PRD FR6
- **Files Modified:** [`backend/agents/test_generation_agent.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/agents/test_generation_agent.py#L240-L340)
- **Root Cause:** Test generator methods emitted raw `wait.until(EC.presence_of_element_located(...))` instead of routing element lookup through `find_element(self.driver, ...)`.
- **Resolution:** Updated all test generation generators (`valid_login`, `invalid_password`, `invalid_username`, `empty_fields`, `injection`) to route element lookup through `find_element(self.driver, {"strategies": ...})` with fallback chain.
- **Status:** **VERIFIED FIXED** (All 14 Test Generation tests pass).

---

### DEF-09: Environment Allow-List Bypass via Subdomain Prefix Matching
- **Test ID:** EXE-03, FR8
- **Severity:** P0 (Critical Security Vulnerability)
- **Requirement:** PRD FR8
- **Files Modified:** [`backend/execution/runner.py`](file:///d:/Autonomous%20Testing%20&%20Bug%20Investigation%20Agent/backend/execution/runner.py#L28-L58)
- **Root Cause:** `validate_target_url` used `startswith(allowed_clean)`, allowing subdomain spoofing like `the-internet.herokuapp.com.evil.com`.
- **Resolution:** Strict `urlparse` netloc and scheme validation rejecting userinfo `@`, invalid ports, trailing dots, URL encodings, and unauthorized hostnames.
- **Status:** **VERIFIED FIXED** (All 18 Execution tests pass).
