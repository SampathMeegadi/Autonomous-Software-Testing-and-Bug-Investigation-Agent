/**
 * Typed API client for the Autonomous Testing Agent backend.
 * Conforms to CONTRACT.md (Phase 1 MVP).
 */

export const BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

// ── Types ──────────────────────────────────────────────────────

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  llm_available?: Record<string, boolean>;
}

/** Default target for new runs — configure VITE_DEFAULT_TARGET_URL (e.g. the bundled demo app). */
export const DEFAULT_TARGET_URL: string = import.meta.env.VITE_DEFAULT_TARGET_URL ?? "";

export type TestRunStatus =
  | "analyzing"
  | "needs_clarification"
  | "scenarios_ready"
  | "generating"
  | "generation_failed"
  | "ready_to_execute"
  | "running"
  | "completed"
  | "completed_with_failures"
  | "needs_human";

export interface ClarifyingQuestion {
  question: string;
  context?: string;
  source?: "rule" | "llm";
}

export interface GenerationError {
  scenario_id: string | null;
  title: string;
  error: string;
}

export interface TestRun {
  id: string;
  requirement: string;
  requirement_text?: string;
  target_url: string | null;
  status: TestRunStatus;
  clarifying_questions: ClarifyingQuestion[];
  scenario_count: number;
  pass_count: number;
  fail_count: number;
  escalation_reason?: string | null;
  generation_errors?: GenerationError[];
  live_test_case_id?: string | null;
  analysis_meta?: { llm?: string | null; rag_enabled?: boolean; rag_sources?: string[]; rag_has_stale?: boolean };
  created_at: string;
  updated_at: string;
}

export type ScenarioCategory =
  | "functional"
  | "negative"
  | "boundary"
  | "security";

export type ScenarioPriority = "critical" | "high" | "medium" | "low";

export interface ScenarioStep {
  order: number;
  action: string;
  expected: string;
}

export interface Scenario {
  id: string;
  test_run_id: string;
  title: string;
  category: ScenarioCategory;
  description: string;
  preconditions: string[];
  steps: ScenarioStep[];
  priority: ScenarioPriority;
  is_approved: boolean;
  watch_live?: boolean;
  source_citations?: string[] | null;
  rag_grounded?: boolean | null;
  created_at: string;
}

export interface ScenarioUpdatePayload {
  title?: string;
  category?: ScenarioCategory;
  description?: string;
  preconditions?: string[];
  steps?: ScenarioStep[];
  priority?: ScenarioPriority;
  is_approved?: boolean;
}

export interface SelectorInfo {
  name: string;
  primary: string;
  fallbacks: string[];
}

export interface TestCase {
  id: string;
  test_run_id: string;
  scenario_id: string;
  title: string;
  framework: "playwright" | "selenium" | "pytest";
  test_code: string;
  selectors: SelectorInfo[];
  file_path?: string;
  status: "generating" | "generated" | "edited" | "executed";
  generation_url?: string | null;
  generation_context?: Record<string, any> | null;
  plan?: Record<string, any> | null;
  created_at: string;
}

export type ExecutionStatus =
  | "running"
  | "passed"
  | "failed"
  | "error"
  | "skipped";

export interface ExecutionResult {
  id: string;
  test_run_id: string;
  test_case_id: string;
  test_case_title?: string;
  target_url: string;
  status: ExecutionStatus;
  mode?: "headless" | "live";
  duration_ms: number;
  retry_count: number;
  flakiness_score: number;
  error_message?: string | null;
  logs?: string | null;
  screenshot_path?: string | null;
  screenshot_url?: string | null;
  attempts?: ExecutionAttempt[];
  console_logs?: Array<{ level: string; message: string }>;
  network_log?: NetworkEntry[];
  page_url?: string | null;
  page_title?: string | null;
  investigation_id?: string | null;
  created_at: string;
  finished_at?: string | null;
}

export interface ExecutionAttempt {
  attempt: number;
  status: string;
  duration_ms: number;
  error_message?: string | null;
}

export interface NetworkEntry {
  type: "http_error" | "request_failed";
  status?: number;
  status_text?: string;
  error?: string;
  url: string;
  method?: string;
  resource_type?: string;
}

// ── Phase 2 Types (FR10–FR17) ──────────────────────────────────

export interface Investigation {
  id: string;
  execution_id: string;
  test_run_id: string;
  root_cause: string;
  confidence_score: number;
  evidence_citations: string[];
  source: "rule" | "llm" | "none" | string;
  rule_id?: string | null;
  confidence_basis?: Record<string, any> | null;
  was_correct?: boolean | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  failure_category?: string | null;
  suggested_action?: string | null;
  needs_human_review: boolean;
  human_review_reason?: string | null;
  logs_analyzed?: string | null;
  screenshot_analyzed?: string | null;
  network_trace?: Record<string, any> | null;
  status: string;
  created_at: string;
}

export type BugReportSeverity = "critical" | "high" | "medium" | "low";
export type BugReportStatus = "draft" | "approved" | "rejected" | "fixed";

export interface BugReportStep {
  step?: number;
  action?: string;
  expected?: string;
  [key: string]: any;
}

export interface BugReportEvidence {
  type?: string;
  summary?: string;
  url?: string;
  content?: string;
  [key: string]: any;
}

export interface BugReport {
  id: string;
  investigation_id: string;
  test_run_id: string;
  title: string;
  severity: BugReportSeverity;
  environment?: string | null;
  steps_to_reproduce: BugReportStep[];
  expected_behavior?: string | null;
  actual_behavior?: string | null;
  root_cause?: string | null;
  evidence: BugReportEvidence[];
  suggested_owner?: string | null;
  owner_source: string;
  status: BugReportStatus;
  approved_by?: string | null;
  created_at: string;
  updated_at: string;
}

export interface BugReportUpdatePayload {
  status?: BugReportStatus;
  approved_by?: string;
  title?: string;
  severity?: BugReportSeverity;
  steps_to_reproduce?: BugReportStep[];
  expected_behavior?: string;
  actual_behavior?: string;
}

export interface FlakeRateResponse {
  test_case_id: string;
  test_case_title: string;
  total_executions: number;
  passed: number;
  failed: number;
  flake_rate: number;
  total_attempts?: number;
  passed_on_retry?: number;
  reliable?: boolean;
  min_samples?: number;
}

// ── Phase 4 Types (FR18, §8 Metrics) ──────────────────────────

export interface RegressionTest {
  id: string;
  bug_report_id: string;
  test_run_id: string;
  title: string;
  framework: string;
  test_code: string;
  selectors: SelectorInfo[];
  file_path?: string | null;
  suggested_owner?: string | null;
  owner_source: string;
  status: "pending_approval" | "approved" | "rejected" | string;
  approved_by?: string | null;
  approved_at?: string | null;
  last_run_status?: string | null;
  last_run_at?: string | null;
  created_at: string;
}

export interface MutationCampaign {
  id: string;
  status: "running" | "completed" | "failed";
  test_case_count: number;
  total_mutants: number;
  killed: number;
  survived: number;
  baseline_passed?: boolean | null;
  error?: string | null;
  started_at: string;
  finished_at?: string | null;
}

export interface MutationResult {
  id: string;
  campaign_id?: string | null;
  operator?: string | null;
  file?: string | null;
  line?: number | null;
  mutant_id: string;
  test_case_id?: string | null;
  description?: string | null;
  caught: boolean;
  created_at: string;
}

export interface CoverageMetrics {
  total_scenarios: number;
  scenarios_with_test_cases: number;
  scenarios_with_passing_execution: number;
  coverage_rate: number;
}

export interface AccuracyVsConfidence {
  investigation_id: string;
  confidence_score: number;
  was_correct: boolean | null;
  source: string;
  failure_category?: string | null;
}

export interface AccuracyMetrics {
  total_investigations: number;
  reviewed_count: number;
  correct_count: number;
  incorrect_count: number;
  accuracy_rate: number;
  avg_confidence_correct: number;
  avg_confidence_incorrect: number;
  data_points: AccuracyVsConfidence[];
}

export interface FalsePositiveMetrics {
  total_bug_reports: number;
  approved_count: number;
  rejected_count: number;
  fixed_count: number;
  draft_count: number;
  decided_count?: number;
  false_positive_rate: number;
}

export interface TimeToDiagnosisEntry {
  execution_id: string;
  investigation_id: string;
  time_seconds: number;
}

export interface TimeToDiagnosisMetrics {
  total_diagnosed: number;
  avg_time_seconds: number;
  min_time_seconds: number;
  max_time_seconds: number;
  median_time_seconds: number;
  entries: TimeToDiagnosisEntry[];
  automated_count?: number;
  automated_median_seconds?: number;
  manual_baseline_seconds?: number | null;
}

export interface MutationScoreMetrics {
  total_mutants: number;
  caught_count: number;
  missed_count: number;
  mutation_score: number;
  campaign_id?: string | null;
  test_case_count?: number;
  measured_at?: string | null;
}

export interface AllMetrics {
  coverage: CoverageMetrics;
  accuracy: AccuracyMetrics;
  false_positive: FalsePositiveMetrics;
  time_to_diagnosis: TimeToDiagnosisMetrics;
  mutation_score: MutationScoreMetrics;
}

// ── Phase 3 Types (RAG & Compare) ─────────────────────────────

export interface RAGDocumentStatus {
  source: string;
  filename: string;
  doc_type: "app_flow" | "coding_standards" | "past_bug" | string;
  applies_to?: string;
  chunk_count: number;
  ingested_at: string | null;
  build_version: string;
  is_stale: boolean;
  staleness_warning: string | null;
}

export interface RAGStatusResponse {
  collection_size: number;
  build_version: string;
  corpus_dir: string;
  corpus_files: string[];
  documents: RAGDocumentStatus[];
}

export interface RAGIngestResponse {
  files_processed: number;
  total_chunks: number;
  collection_size: number;
  corpus_dir: string;
}

export interface RAGChunk {
  content: string;
  source: string;
  doc_type?: string;
  score: number;
  is_stale: boolean;
  staleness_warning?: string | null;
}

export interface RAGQueryResponse {
  query: string;
  chunks: RAGChunk[];
  total_in_collection: number;
  has_stale: boolean;
}

export interface RAGCompareSet {
  scenarios: Array<{
    title: string;
    category: string;
    description: string;
    preconditions: string[];
    steps: Array<{ order: number; action: string; expected: string }>;
    priority: string;
    rag_grounded?: boolean;
    source_citations?: string[];
  }>;
  scenario_count: number;
  rag_enabled: boolean;
  chunks_used: number;
  chunk_sources: string[];
  chunks: Array<{
    content: string;
    source: string;
    doc_type?: string;
    score: number;
    is_stale?: boolean;
  }>;
  has_stale: boolean;
}

export interface RAGCompareDifference {
  baseline_count: number;
  grounded_count: number;
  added_count: number;
  rag_added_titles: string[];
  key_insights: string[];
}

export interface RAGCompareResponse {
  requirement: string;
  target_url: string | null;
  rag_off: RAGCompareSet;
  rag_on: RAGCompareSet;
  comparison: RAGCompareDifference;
}

export interface AllowedEnvironmentItem {
  id: string;
  origin: string;
  label?: string | null;
  added_by?: string | null;
  source: "env" | "ui";
  created_at?: string | null;
}

export interface EnvironmentsResponse {
  environments: AllowedEnvironmentItem[];
  blocked_production_domains: string[];
}

export interface PipelineEvent {
  id: string;
  test_run_id: string | null;
  step: string;
  subject_id: string | null;
  status: "succeeded" | "failed" | "timed_out" | "escalated";
  attempt: number;
  duration_ms: number;
  error: string | null;
  created_at: string;
}

export class ApiError extends Error {
  code?: string;
  status?: number;
  details?: Record<string, any>;

  constructor(
    message: string,
    code?: string,
    details?: Record<string, any>,
    status?: number
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.details = details;
    this.status = status;
  }
}

// ── Runtime API Key Storage (session-only, never baked into bundle) ──

const API_KEY_STORAGE_KEY = "test_agent_api_key";

export function getStoredApiKey(): string {
  try {
    return sessionStorage.getItem(API_KEY_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredApiKey(key: string): void {
  try {
    const trimmed = key.trim();
    if (trimmed) {
      sessionStorage.setItem(API_KEY_STORAGE_KEY, trimmed);
    } else {
      sessionStorage.removeItem(API_KEY_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted browser contexts
  }
}

// ── HTTP Helpers ───────────────────────────────────────────────

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const apiKey = getStoredApiKey();
  if (apiKey && !headers.has("X-API-Key") && !headers.has("Authorization")) {
    headers.set("X-API-Key", apiKey);
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorDetail = "Unknown error";
    let errorCode: string | undefined;
    let errorDetails: Record<string, any> | undefined;
    try {
      const errorJson = await response.json();
      if (errorJson.error?.message) {
        errorDetail = errorJson.error.message;
        errorCode = errorJson.error.code;
        errorDetails = errorJson.error.details;
      } else if (errorJson.detail) {
        if (typeof errorJson.detail === "string") {
          errorDetail = errorJson.detail;
        } else if (errorJson.detail.error?.message) {
          errorDetail = errorJson.detail.error.message;
          errorCode = errorJson.detail.error.code;
          errorDetails = errorJson.detail.error.details;
        } else {
          errorDetail = JSON.stringify(errorJson.detail);
        }
      }
    } catch {
      errorDetail = await response.text().catch(() => "Unknown error");
    }
    throw new ApiError(errorDetail, errorCode, errorDetails, response.status);
  }

  return response.json() as Promise<T>;
}

export async function pollUntil<T>(
  fn: () => Promise<T>,
  isDone: (value: T) => boolean,
  intervalMs: number = 1500,
  timeoutMs: number = 300000,
  signal?: AbortSignal
): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  while (true) {
    if (signal?.aborted) {
      throw new ApiError("Polling aborted", "aborted");
    }
    const value = await fn();
    if (isDone(value)) {
      return value;
    }
    if (Date.now() >= deadline) {
      throw new ApiError("Operation timed out while polling status", "timeout");
    }
    await new Promise<void>((resolve, reject) => {
      const onAbort = () => {
        clearTimeout(timer);
        reject(new ApiError("Polling aborted", "aborted"));
      };
      const timer = setTimeout(() => {
        signal?.removeEventListener("abort", onAbort);
        resolve();
      }, intervalMs);
      signal?.addEventListener("abort", onAbort, { once: true });
    });
  }
}

export function getMediaUrl(pathOrUrl?: string | null): string {
  if (!pathOrUrl) return "";
  if (pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")) {
    return pathOrUrl;
  }
  // Handle Windows or POSIX absolute file paths (e.g. D:\path\to\screenshots\abc.png)
  if (pathOrUrl.includes("\\") || (pathOrUrl.includes("/") && !pathOrUrl.startsWith("/screenshots"))) {
    const filename = pathOrUrl.replace(/\\/g, "/").split("/").pop();
    return `${BASE_URL}/screenshots/${filename}`;
  }
  return `${BASE_URL}${pathOrUrl.startsWith("/") ? "" : "/"}${pathOrUrl}`;
}

// ── API Methods ───────────────────────────────────────────────

// ── Live view ──────────────────────────────────────────────────
export interface ApproveOptions {
  live_scenario_id?: string;
  auto_run?: boolean;
  target_url?: string;
  max_retries?: number;
}

export type LiveRunStatus =
  | "none" | "generating" | "waiting" | "running" | "paused" | "passed" | "failed" | "error";

export interface LiveStatus {
  test_run_id: string;
  enabled: boolean;
  run_status: TestRunStatus;
  live_test_case_id: string | null;
  live_test_case_title: string | null;
  execution_id: string | null;
  status: LiveRunStatus;
  viewer_attached: boolean;
}

export interface LiveBox { x: number; y: number; width: number; height: number }
export interface LiveStepInfo { idx: number; action: string; description: string }

export type LiveMessage =
  | { type: "state"; status: LiveRunStatus; paused: boolean; slowmo_ms: number | null; execution_id: string }
  | { type: "hello"; engine: string; viewport: { w: number; h: number }; steps: LiveStepInfo[]; title: string;
      slowmo_ms: number; max_pause_seconds: number }
  | { type: "frame"; data: string }
  | { type: "step"; idx: number; state: "running" | "passed" | "failed"; action: string; description: string;
      value?: string | null; box?: LiveBox | null; error?: string }
  | { type: "console"; level: string; text: string }
  | { type: "network"; method: string; url: string; status: number | null; error?: string; resource_type?: string }
  | { type: "paused" }
  | { type: "resumed"; reason: "user" | "timeout" }
  | { type: "done"; status: "passed" | "failed" | "error"; error?: string | null; retrying?: boolean;
      final_status?: string; execution_id: string }
  | { type: "final"; status: string; execution_id: string }
  | { type: "rejected"; reason: string };

export interface LiveActive {
  test_run_id: string;
  execution_id: string;
  status: LiveRunStatus;
  title: string | null;
  viewer_attached: boolean;
}

export type LiveControl =
  | { type: "pause" } | { type: "resume" } | { type: "slowmo"; ms: number };

/** Viewer socket for a live execution. The API key (if any) travels as the "apikey.<key>" subprotocol. */
export function openLiveSocket(executionId: string): WebSocket {
  const base = BASE_URL.replace(/\/$/, "");
  const wsBase = base.startsWith("https://")
    ? "wss://" + base.slice(8)
    : base.startsWith("http://")
      ? "ws://" + base.slice(7)
      : `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${base}`;
  const key = getStoredApiKey();
  const protocols = key ? [`apikey.${key}`] : undefined;
  return new WebSocket(`${wsBase}/api/v1/executions/${encodeURIComponent(executionId)}/live`, protocols);
}

export const api = {
  // System
  health: () => request<HealthResponse>("/health"),

  // Target Environments (FR8 Hybrid Allow-List)
  getEnvironments: () => request<EnvironmentsResponse>("/api/v1/environments"),
  // Allow-list changes require the admin key (X-Admin-Key); it is never stored.
  addEnvironment: (adminKey: string, url: string, label?: string, added_by?: string) =>
    request<AllowedEnvironmentItem>("/api/v1/environments", {
      method: "POST",
      headers: { "X-Admin-Key": adminKey },
      body: JSON.stringify({ url, label, added_by }),
    }),
  deleteEnvironment: (adminKey: string, id: string) =>
    request<{ deleted: boolean; id: string }>(`/api/v1/environments/${id}`, {
      method: "DELETE",
      headers: { "X-Admin-Key": adminKey },
    }),

  // Requirements / Test Runs (CONTRACT.md §1, §2, §3)
  getTestRuns: () => request<TestRun[]>("/api/v1/test-runs"),
  getTestRun: (id: string) => request<TestRun>(`/api/v1/test-runs/${id}`),
  createTestRun: (requirement: string, target_url?: string, rag_enabled: boolean = true) =>
    request<TestRun>("/api/v1/test-runs", {
      method: "POST",
      body: JSON.stringify({
        requirement,
        target_url: target_url || undefined,
        rag_enabled,
      }),
    }),
  clarifyTestRun: (
    runId: string,
    answers: string[],
    clarification?: string,
    rag_enabled: boolean = true
  ) =>
    request<TestRun>(`/api/v1/test-runs/${runId}/clarify`, {
      method: "POST",
      body: JSON.stringify({
        answers,
        clarification: clarification || undefined,
        rag_enabled,
      }),
    }),

  retryTestRun: (runId: string) =>
    request<TestRun>(`/api/v1/test-runs/${runId}/retry`, { method: "POST" }),
  getPipelineEvents: (testRunId?: string) => {
    const query = testRunId ? `?test_run_id=${encodeURIComponent(testRunId)}` : "";
    return request<PipelineEvent[]>(`/api/v1/pipeline/events${query}`);
  },

  // Scenarios (CONTRACT.md §4, §5, §6)
  getScenarios: (runId: string) =>
    request<Scenario[]>(`/api/v1/test-runs/${runId}/scenarios`),
  updateScenario: (
    runId: string,
    scenarioId: string,
    patch: ScenarioUpdatePayload
  ) =>
    request<Scenario>(`/api/v1/test-runs/${runId}/scenarios/${scenarioId}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  approveScenariosBatch: (runId: string, scenarioIds: string[], options: ApproveOptions = {}) =>
    request<{
      approved_count: number;
      test_run_status: string;
      message: string;
      live_scenario_id?: string | null;
      auto_run?: boolean;
    }>(
      `/api/v1/test-runs/${runId}/scenarios/approve`,
      {
        method: "POST",
        body: JSON.stringify({ scenario_ids: scenarioIds, ...options }),
      }
    ),

  getLiveStatus: (runId: string) => request<LiveStatus>(`/api/v1/test-runs/${runId}/live`),

  getActiveLiveRuns: () => request<LiveActive[]>(`/api/v1/live/active`),

  generateTestCases: async (
    testRunId: string,
    targetUrl: string,
    framework: string = "pytest"
  ): Promise<{
    test_run_id: string;
    generated_count: number;
    test_cases: TestCase[];
    status: string;
  }> => {
    const res = await request<any>("/api/v1/test-cases/generate", {
      method: "POST",
      body: JSON.stringify({
        test_run_id: testRunId,
        target_url: targetUrl,
        framework,
      }),
    });
    if (Array.isArray(res)) {
      return {
        test_run_id: testRunId,
        generated_count: res.length,
        test_cases: res,
        status: "ready_to_execute",
      };
    }
    return res;
  },
  getTestCases: (testRunId?: string) => {
    const query = testRunId ? `?test_run_id=${encodeURIComponent(testRunId)}` : "";
    return request<TestCase[]>(`/api/v1/test-cases${query}`);
  },

  // Executions (CONTRACT.md §9, §10, §11)
  executeTestCase: (
    testCaseId: string,
    targetUrl: string,
    maxRetries: number = 2
  ) =>
    request<ExecutionResult>("/api/v1/executions", {
      method: "POST",
      body: JSON.stringify({
        test_case_id: testCaseId,
        target_url: targetUrl,
        max_retries: maxRetries,
      }),
    }),
  executeTestRun: (
    runId: string,
    targetUrl?: string,
    maxRetries: number = 2
  ) =>
    request<{
      test_run_id: string;
      test_case_count: number;
      status: string;
      target_url: string;
      executions: ExecutionResult[];
      message: string;
    }>(`/api/v1/test-runs/${runId}/execute`, {
      method: "POST",
      body: JSON.stringify({
        target_url: targetUrl,
        max_retries: maxRetries,
      }),
    }),
  getExecutions: (testRunId?: string) => {
    const query = testRunId ? `?test_run_id=${encodeURIComponent(testRunId)}` : "";
    return request<ExecutionResult[]>(`/api/v1/executions${query}`);
  },
  getExecution: (id: string) =>
    request<ExecutionResult>(`/api/v1/executions/${id}`),

  // Investigations (Phase 2 FR11–FR14)
  getInvestigations: (executionId?: string) => {
    const query = executionId ? `?execution_id=${encodeURIComponent(executionId)}` : "";
    return request<Investigation[]>(`/api/v1/investigations${query}`);
  },
  getInvestigation: (id: string) =>
    request<Investigation>(`/api/v1/investigations/${id}`),
  createInvestigation: (executionId: string) =>
    request<Investigation>("/api/v1/investigations", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    }),

  // Bug Reports (Phase 2 FR15–FR17)
  getBugReports: (status?: string) => {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<BugReport[]>(`/api/v1/bug-reports${query}`);
  },
  getBugReport: (id: string) =>
    request<BugReport>(`/api/v1/bug-reports/${id}`),
  createBugReport: (investigationId: string) =>
    request<BugReport>("/api/v1/bug-reports", {
      method: "POST",
      body: JSON.stringify({ investigation_id: investigationId }),
    }),
  updateBugReport: (id: string, payload: BugReportUpdatePayload) =>
    request<BugReport>(`/api/v1/bug-reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Flakiness (Phase 2 FR10)
  getFlakeRate: (testCaseId: string) =>
    request<FlakeRateResponse>(`/api/v1/test-cases/${testCaseId}/flake-rate`),

  // Phase 3 RAG & Comparison (FR19, FR20)
  getRagStatus: () => request<RAGStatusResponse>("/api/v1/rag/status"),
  ragIngest: () =>
    request<RAGIngestResponse>("/api/v1/rag/ingest", {
      method: "POST",
    }),
  ragQuery: (query: string, top_k: number = 5, doc_type?: string) =>
    request<RAGQueryResponse>("/api/v1/rag/query", {
      method: "POST",
      body: JSON.stringify({
        query,
        top_k,
        doc_type: doc_type || undefined,
      }),
    }),
  ragReset: (adminKey: string) =>
    request<{ status: string; count: number }>("/api/v1/rag/reset", {
      method: "POST",
      headers: { "X-Admin-Key": adminKey },
    }),
  compareRequirement: (requirement: string, target_url?: string) =>
    request<RAGCompareResponse>("/api/v1/rag/compare", {
      method: "POST",
      body: JSON.stringify({
        requirement,
        target_url: target_url || undefined,
      }),
    }),

  // Phase 4: Regression Tests (FR18)
  getRegressionTests: () =>
    request<RegressionTest[]>("/api/v1/regression-tests"),
  getRegressionTest: (id: string) =>
    request<RegressionTest>(`/api/v1/regression-tests/${id}`),
  executeRegressionTest: (id: string, targetUrl?: string, maxRetries: number = 2) =>
    request<{
      regression_test: RegressionTest;
      execution: {
        status: string;
        duration_ms: number;
        retry_count: number;
        error_message?: string | null;
        logs?: string;
        screenshot_path?: string | null;
      };
    }>(`/api/v1/regression-tests/${id}/execute`, {
      method: "POST",
      body: JSON.stringify({
        target_url: targetUrl || undefined,
        max_retries: maxRetries,
      }),
    }),

  approveRegressionTest: (id: string, approved_by: string, approve: boolean = true) =>
    request<RegressionTest>(`/api/v1/regression-tests/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ approved_by, approve }),
    }),

  // Phase 4: Automated mutation testing against the bundled target app
  runMutationCampaign: () =>
    request<MutationCampaign>("/api/v1/mutations/run", { method: "POST" }),
  getMutationCampaigns: () =>
    request<MutationCampaign[]>("/api/v1/mutations/campaigns"),
  getMutations: (campaignId?: string) => {
    const query = campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : "";
    return request<MutationResult[]>(`/api/v1/mutations${query}`);
  },

  // Human verdict on a root cause (calibrates confidence; ends time-to-diagnosis)
  updateInvestigation: (id: string, was_correct: boolean, reviewed_by: string) =>
    request<Investigation>(`/api/v1/investigations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ was_correct, reviewed_by }),
    }),

  // Phase 4: Metrics (PRD §8)
  getAllMetrics: () =>
    request<AllMetrics>("/api/v1/metrics"),
  getCoverageMetrics: () =>
    request<CoverageMetrics>("/api/v1/metrics/coverage"),
  getAccuracyMetrics: () =>
    request<AccuracyMetrics>("/api/v1/metrics/accuracy"),
  getFalsePositiveMetrics: () =>
    request<FalsePositiveMetrics>("/api/v1/metrics/false-positive-rate"),
  getTimeToDiagnosisMetrics: () =>
    request<TimeToDiagnosisMetrics>("/api/v1/metrics/time-to-diagnosis"),
  getMutationScoreMetrics: () =>
    request<MutationScoreMetrics>("/api/v1/metrics/mutation-score"),
};


