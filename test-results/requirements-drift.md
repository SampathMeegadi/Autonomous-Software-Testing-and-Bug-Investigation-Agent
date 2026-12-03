> **Historical document (superseded 2026-12-02).** It describes the codebase before the de-hardcoding rewrite: template generators, seeded metrics, manual mutation entry and the UI-editable allow-list no longer exist. See `test-report.md` for current results.

# Requirements Freshness Audit: PRD vs. Shipped Codebase (Section 14)

**Document:** `requirements-drift.md`  
**Generated:** 2026-09-28  
**Auditor:** QA Lead / Antigravity Agent  
**Target:** Autonomous Testing & Bug Investigation Agent (Phases 0–4)

---

## 1. Functional Requirement (FR) to Code Traceability

| Requirement | Description | Implementing Backend File & Function | Implementing Frontend Component | Status |
|---|---|---|---|---|
| **FR1** | Parse NL requirement into structured test scenarios (functional, negative, boundary, security) | `backend/agents/requirement_agent.py` (`RequirementAgent.run`, `_generate_via_template`, `_generate_via_openai`), `backend/api/routes.py` (`create_requirement`) | `test-agent-dashboard/src/pages/Requirements.tsx` | **Implemented** |
| **FR2** | Ambiguity detection & clarifying questions | `backend/agents/requirement_agent.py` (`detect_ambiguity`) | `test-agent-dashboard/src/pages/Requirements.tsx` (`clarifying_questions` card) | **Implemented (Defect in keyword set & scenario suppression)** |
| **FR3** | Human review, edit & approval of scenarios | `backend/api/routes.py` (`update_scenario`, `approve_scenarios_batch`) | `test-agent-dashboard/src/pages/Requirements.tsx` (Approve/Edit modal) | **Implemented** |
| **FR4** | Convert approved scenarios to automation code (Selenium + PyTest) | `backend/agents/test_generation_agent.py` (`generate_test_code`), `backend/api/routes.py` (`generate_test_cases`) | `test-agent-dashboard/src/pages/TestCases.tsx` | **Implemented** |
| **FR5** | DOM-grounded selectors retrieved at generation time | `backend/agents/test_generation_agent.py` (`inspect_dom`, `_build_selector_chain`) | `test-agent-dashboard/src/pages/TestCases.tsx` (DOM Selectors Table) | **Implemented** |
| **FR6** | Self-healing locator fallback chain (ID → NAME → CSS → XPath) | `backend/execution/locators.py` (`find_element`, `LocatorChain`, `build_locator_chain`) | `test-agent-dashboard/src/pages/TestCases.tsx` (Fallback Chain column) | **Partially Implemented (Generator omits `find_element` call in script bodies)** |
| **FR7** | Execution against designated test/staging environment | `backend/execution/runner.py` (`run_test_file`), `backend/api/routes.py` (`execute_test_case`) | `test-agent-dashboard/src/pages/Executions.tsx` | **Implemented** |
| **FR8** | Enforce environment allow-list | `backend/execution/runner.py` (`validate_target_url`), `backend/config/settings.py` (`ALLOWED_TEST_ENVIRONMENTS`) | `test-agent-dashboard/src/pages/TestCases.tsx` (Target input validation) | **Implemented (Security bypass defect in prefix match)** |
| **FR9** | Auto-retry on failure (default 1–2) & failure screenshot capture | `backend/execution/runner.py` (`run_test_file`, `take_failure_screenshot`) | `test-agent-dashboard/src/pages/Executions.tsx` (Retry count badge & Screenshot modal) | **Implemented** |
| **FR10** | Track flakiness score per test case over time (`2 × min(pass, fail) / total`) | `backend/api/routes.py` (`_compute_flake_rate`, `get_flake_rate`) | `test-agent-dashboard/src/pages/TestCases.tsx` (Flakiness widget) | **Implemented** |
| **FR11** | Multi-source failure correlation (logs, screenshots, network) | `backend/agents/investigation_agent.py` (`InvestigationAgent.run`), `backend/api/routes.py` (`create_investigation`) | `test-agent-dashboard/src/pages/Investigations.tsx` | **Implemented** |
| **FR12** | Root cause with confidence score and explicit evidence citations | `backend/agents/investigation_agent.py` (`evidence_citations`, `confidence_score`) | `test-agent-dashboard/src/pages/Investigations.tsx` (Confidence bar & Evidence list) | **Implemented** |
| **FR13** | Deterministic rule matching preferred over open-ended LLM inference | `backend/agents/investigation_agent.py` (`FAILURE_RULES`, `_match_rules`) | `test-agent-dashboard/src/pages/Investigations.tsx` (Source badge: Rule vs LLM) | **Implemented** |
| **FR14** | Low-confidence root cause (< threshold) flagged for mandatory human review | `backend/agents/investigation_agent.py` (`needs_human_review = confidence < CONFIDENCE_THRESHOLD`) | `test-agent-dashboard/src/pages/Investigations.tsx` (Review Needed warning badge) | **Implemented** |
| **FR15** | Structured bug report drafting (title, severity, steps, root cause, evidence, owner) | `backend/agents/bug_report_agent.py` (`BugReportAgent.run`), `backend/api/routes.py` (`create_bug_report`) | `test-agent-dashboard/src/pages/BugReports.tsx` | **Implemented** |
| **FR16** | Suggested owner grounded in repository metadata (`OWNERS.yaml`) | `backend/agents/bug_report_agent.py` (`_resolve_owner`), `backend/config/OWNERS.yaml` | `test-agent-dashboard/src/pages/BugReports.tsx` (Assigned Team pill) | **Implemented** |
| **FR17** | Explicit human approval gate for bug filing (draft status; approve/reject actions) | `backend/api/routes.py` (`update_bug_report`) | `test-agent-dashboard/src/pages/BugReports.tsx` (Approve/Reject buttons & sign-off modal) | **Implemented** |
| **FR18** | Regression test auto-generation on bug marked "fixed" | `backend/agents/regression_agent.py` (`RegressionAgent.run`), `backend/api/routes.py` (`_generate_regression_for_bug`) | `test-agent-dashboard/src/pages/RegressionSuite.tsx` | **Implemented** |
| **FR19** | Knowledge grounding via RAG vector store over project docs | `backend/rag/vector_store.py` (`VectorStore.query`), `backend/rag/ingest.py` (`ingest_corpus`), `backend/api/routes.py` (`rag_query`, `rag_ingest`) | `test-agent-dashboard/src/pages/CompareView.tsx` | **Implemented** |
| **FR20** | RAG versioning and staleness detection against current build | `backend/rag/vector_store.py` (`is_stale = chunk_build != current_build`, `staleness_warning`) | `test-agent-dashboard/src/pages/Settings.tsx` (Build Version Staleness Simulator) | **Implemented** |

---

## 2. Shipped Features Not Mentioned in PRD (Code to FR Gaps)

1. **RAG Compare View (`/compare`):**  
   - *Shipped:* A full dual-pane comparison UI allowing side-by-side generation of requirements with RAG on vs. RAG off, displaying delta scenario counts and specific domain citations.  
   - *Recommendation:* Add as **FR19.1 (RAG Comparative Audit View)** in PRD.
2. **Build Version Staleness Simulator (`/settings`):**  
   - *Shipped:* Interactive build version selector on Settings page that dynamically evaluates chunk staleness across the corpus.  
   - *Recommendation:* Add to **FR20 (RAG Staleness Management UI)**.
3. **Mutation Testing Tracking Endpoints (`/api/v1/mutations`):**  
   - *Shipped:* Endpoints to log manual mutant IDs, descriptions, caught status, and dynamically compute mutation score in PRD §8.2.  
   - *Recommendation:* Formally specify API contract in PRD §8.2.
4. **Approval Sign-Off Identity Modal:**  
   - *Shipped:* Human approver name capture dialog on bug approval, stored in `BugReport.approved_by` and `approved_at`.  
   - *Recommendation:* Clarify as **FR17.1 (Approver Identity Capture)**.

---

## 3. Resolved Decisions to Write Back to PRD

1. **Automation Framework:** Playwright was evaluated; Selenium WebDriver + PyTest was selected and implemented across all agents and test execution runners. Update PRD §4.2 and §9 accordingly.
2. **Human Approval Location:** Approval was implemented as an interactive review queue with modal sign-offs in the web dashboard (`Requirements.tsx` and `BugReports.tsx`), rather than Slack or external bots.
3. **Confidence Threshold:** The mandatory human review threshold is configured at `70%` in `config/settings.py` (`CONFIDENCE_THRESHOLD = 70`).
4. **Phasing Completion:** All phases (MVP, Phase 2, Phase 3, Phase 4) are implemented in version `v0.4.0`.

---

## 4. Gaps and Governance Needs

1. **Path Leakage (NFR-17):** Test case files store host absolute filesystem paths (e.g. `D:\Autonomous Testing & Bug Investigation Agent\backend\...`) which leak into the frontend UI title bar. Paths should be sanitized to relative paths (e.g. `generated_tests/test_login.py`).
2. **Strict Origin URL Allow-Listing (FR8 Security):** `validate_target_url` currently uses `target_url.startswith(allowed_clean)`, allowing domain prefix bypasses (e.g. `https://the-internet.herokuapp.com.evil.com`). Must be changed to exact netloc/hostname equality.
3. **Scenario Suppression on Ambiguity (FR2):** When ambiguity is detected, scenarios are still generated and persisted in the database; the status is set to `needs_clarification`, but scenarios should not be created until the clarification is answered.
4. **Bug Report "Fixed" Status Badge in UI:** Missing badge handler in `BugReports.tsx` causes fixed bugs to fall back to displaying "Draft (Pending Review)".

---

## 5. Ambiguous Requirements (REQ-GAPs)

- **REQ-GAP-01 (FR2 - Clarification Resume Workflow):** PRD FR2 states "generate a clarifying question rather than silently assuming behavior," but does not define the API endpoint or schema for submitting answers to clarifying questions to resume scenario generation.
- **REQ-GAP-02 (FR10 - Flakiness Calculation on Few Runs):** The flakiness formula `2 × min(pass, fail) / total` yields `0.0` when total runs is 1 (e.g. 1 fail). The PRD does not specify minimum sample size thresholds before flakiness is considered statistically valid.
- **REQ-GAP-03 (PRD §8.4 - False-Positive Bug Rate Denominator):** PRD §8.4 defines False-Positive Rate as `% of generated bug reports rejected by developers`. It does not specify whether pending `draft` reports are included in the denominator or only closed/decided reports (`approved + rejected + fixed`).
