import { useState, useEffect, useCallback } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import {
  Play,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Clock,
  RotateCcw,
  Camera,
  Terminal,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  Filter,
  Copy,
  Check,
  Maximize2,
  X,
  ShieldAlert,
} from "lucide-react";
import {
  api,
  getMediaUrl,
  type ExecutionResult,
  type TestRun,
} from "../api/client";

export default function Executions() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const runIdFromUrl = searchParams.get("runId") || "";

  const [executions, setExecutions] = useState<ExecutionResult[]>([]);
  const [testRuns, setTestRuns] = useState<TestRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>(runIdFromUrl);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedLogId, setExpandedLogId] = useState<string | null>(null);
  const [zoomedScreenshot, setZoomedScreenshot] = useState<string | null>(null);
  const [copiedLogId, setCopiedLogId] = useState<string | null>(null);
  const [brokenScreenshots, setBrokenScreenshots] = useState<Record<string, boolean>>({});

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [runs, execs] = await Promise.all([
        api.getTestRuns(),
        api.getExecutions(selectedRunId || undefined),
      ]);
      setTestRuns(runs);
      setExecutions(execs);
    } catch (err: any) {
      setError(err?.message || "Failed to load execution results");
    } finally {
      setLoading(false);
    }
  }, [selectedRunId]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getTestRuns(),
      api.getExecutions(selectedRunId || undefined),
    ])
      .then(([runs, execs]) => {
        if (!cancelled) {
          setTestRuns(runs);
          setExecutions(execs);
          setError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load execution results");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRunId]);

  useEffect(() => {
    if (!zoomedScreenshot) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomedScreenshot(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomedScreenshot]);

  const handleSelectRun = (runId: string) => {
    setSelectedRunId(runId);
    if (runId) {
      setSearchParams({ runId });
    } else {
      setSearchParams({});
    }
  };

  const handleCopyLogs = (id: string, logs: string) => {
    navigator.clipboard.writeText(logs);
    setCopiedLogId(id);
    setTimeout(() => setCopiedLogId(null), 2000);
  };

  const filteredExecutions = executions.filter((ex) => {
    if (statusFilter === "all") return true;
    return ex.status === statusFilter;
  });

  const totalExecs = executions.length;
  const passedExecs = executions.filter((e) => e.status === "passed").length;
  const failedExecs = executions.filter((e) => e.status === "failed" || e.status === "error").length;
  const passRate = totalExecs > 0 ? Math.round((passedExecs / totalExecs) * 100) : 0;
  const avgDuration =
    totalExecs > 0
      ? Math.round(
          executions.reduce((acc, curr) => acc + (curr.duration_ms || 0), 0) /
            totalExecs
        )
      : 0;

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Executions & Observability
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Test runner execution traces, retry analytics, telemetry timelines, and DOM failure evidence.
          </p>
        </div>

        {/* Controls */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-2.5 py-1.5 text-xs">
            <Filter className="w-3.5 h-3.5 text-text-muted" />
            <select
              value={selectedRunId}
              onChange={(e) => handleSelectRun(e.target.value)}
              className="bg-transparent text-text-primary focus:outline-none cursor-pointer text-xs"
            >
              <option value="" className="bg-surface text-text-primary">
                All Test Runs ({testRuns.length})
              </option>
              {testRuns.map((r) => (
                <option
                  key={r.id}
                  value={r.id}
                  className="bg-surface text-text-primary"
                >
                  {r.requirement?.slice(0, 32) || "Run"}...
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={loadData}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${loading ? "animate-spin text-accent" : ""}`}
            />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* ── Observability Telemetry Strip ─────────────────────── */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Total Executions
          </span>
          <div className="text-xl font-bold font-mono text-text-primary">
            {totalExecs}
          </div>
          <span className="text-[11px] text-text-muted block">
            Across {testRuns.length} specifications
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Pass Rate
          </span>
          <div className="text-xl font-bold font-mono text-emerald-600 dark:text-emerald-400">
            {passRate}%
          </div>
          <span className="text-[11px] text-text-muted block">
            {passedExecs} passed · {failedExecs} failed
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Average Latency
          </span>
          <div className="text-xl font-bold font-mono text-text-primary">
            {avgDuration}
            <span className="text-xs text-text-muted font-normal ml-1">ms</span>
          </div>
          <span className="text-[11px] text-text-muted block">
            Per execution cycle
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Auto-Retries Triggered
          </span>
          <div className="text-xl font-bold font-mono text-text-primary">
            {executions.filter((e) => e.retry_count > 0).length}
          </div>
          <span className="text-[11px] text-text-muted block">
            Flakiness mitigation events
          </span>
        </div>
      </div>

      {/* ── Status Filters ────────────────────────────────────── */}
      <div className="flex items-center gap-1.5 border-b border-border pb-2 text-xs">
        <span className="text-text-muted font-medium mr-1 text-[11px]">Filter:</span>
        {(["all", "passed", "failed", "error"] as const).map((st) => {
          const count =
            st === "all"
              ? executions.length
              : executions.filter((e) => e.status === st).length;
          const isSelected = statusFilter === st;
          return (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors cursor-pointer capitalize flex items-center gap-1.5 ${
                isSelected
                  ? "bg-surface border border-border-strong text-text-primary shadow-xs font-semibold"
                  : "text-text-muted hover:text-text-secondary hover:bg-surface-elevated border border-transparent"
              }`}
            >
              <span>{st}</span>
              <span className="font-mono text-[10px] text-text-muted">({count})</span>
            </button>
          );
        })}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-xs text-rose-600 dark:text-rose-400 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* ── Execution Records Timeline ────────────────────────── */}
      {loading ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface">
          <RefreshCw className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
          <p className="text-xs text-text-secondary">Loading execution records...</p>
        </div>
      ) : filteredExecutions.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface p-6 space-y-3">
          <Play className="w-10 h-10 text-text-muted mx-auto opacity-50" />
          <h3 className="text-sm font-semibold text-text-primary">
            No Execution Records Found
          </h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Execute a test case from the Test Cases page to inspect live execution telemetry and failure traces here.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {filteredExecutions.map((exec) => {
            const isPassed = exec.status === "passed";
            const isExpanded = expandedLogId === exec.id;
            const hasScreenshot = Boolean(
              exec.screenshot_url || exec.screenshot_path
            );
            const screenshotSrc = exec.screenshot_url
              ? getMediaUrl(exec.screenshot_url)
              : "";

            return (
              <div
                key={exec.id}
                className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs hover:border-border-strong transition-colors"
              >
                {/* ── Execution Row Summary ────────────────────── */}
                <div className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-medium uppercase ${
                          isPassed
                            ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                            : "bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20"
                        }`}
                      >
                        {isPassed ? (
                          <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                        ) : (
                          <XCircle className="w-3 h-3 text-rose-500" />
                        )}
                        {exec.status}
                      </span>

                      <span className="text-[11px] text-text-muted font-mono flex items-center gap-1">
                        <Clock className="w-3 h-3" />
                        {exec.created_at
                          ? new Date(exec.created_at).toLocaleString()
                          : "Recently"}
                      </span>

                      {exec.retry_count > 0 && (
                        <span className="px-1.5 py-0.2 rounded text-[10px] font-mono text-amber-600 dark:text-amber-400 bg-amber-500/10 border border-amber-500/20 flex items-center gap-1">
                          <RotateCcw className="w-2.5 h-2.5" />
                          {exec.retry_count} retries
                        </span>
                      )}
                    </div>

                    <h3 className="text-sm font-semibold text-text-primary flex items-center gap-2 flex-wrap">
                      <span>{exec.test_case_title || "Automated Test Case"}</span>
                      {exec.mode === "live" && (
                        <button
                          onClick={() => navigate(`/live/${exec.test_run_id}`)}
                          className="px-1.5 py-0.5 rounded border border-accent/40 bg-accent/10 text-accent text-[10px] font-semibold uppercase tracking-wide hover:bg-accent/20 cursor-pointer"
                          title={exec.status === "running" ? "Watch this test live" : "Open the live view of this run"}
                        >
                          {exec.status === "running" ? "Live · Watch" : "Live"}
                        </button>
                      )}
                    </h3>

                    <p className="text-[11px] font-mono text-text-muted truncate">
                      {exec.target_url}
                    </p>
                  </div>

                  {/* Telemetry numbers & contextual actions */}
                  <div className="flex items-center gap-4 shrink-0">
                    <div className="text-right">
                      <span className="block text-[10px] font-mono text-text-muted uppercase">
                        Duration
                      </span>
                      <span className="text-xs font-mono font-bold text-text-primary">
                        {exec.duration_ms} ms
                      </span>
                    </div>

                    <div className="text-right border-l border-border pl-4">
                      <span className="block text-[10px] font-mono text-text-muted uppercase">
                        Flake Score
                      </span>
                      <span className="text-xs font-mono font-bold text-text-primary">
                        {exec.flakiness_score.toFixed(2)}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 border-l border-border pl-4">
                      {!isPassed && (
                        <button
                          onClick={() =>
                            navigate(`/investigations?executionId=${exec.id}`)
                          }
                          className="px-2.5 py-1.5 rounded-md bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium transition-colors cursor-pointer flex items-center gap-1.5 shadow-xs"
                        >
                          <ShieldAlert className="w-3.5 h-3.5" />
                          <span>Investigate</span>
                        </button>
                      )}

                      <button
                        onClick={() =>
                          setExpandedLogId(isExpanded ? null : exec.id)
                        }
                        className="px-2.5 py-1.5 rounded-md border border-border bg-surface-elevated hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer flex items-center gap-1"
                      >
                        <Terminal className="w-3.5 h-3.5" />
                        <span>Logs</span>
                        {isExpanded ? (
                          <ChevronUp className="w-3 h-3 ml-0.5" />
                        ) : (
                          <ChevronDown className="w-3 h-3 ml-0.5" />
                        )}
                      </button>
                    </div>
                  </div>
                </div>

                {/* ── Error Details & Inline Evidence ─────────── */}
                {!isPassed && exec.error_message && (
                  <div className="px-4 py-2.5 border-t border-border bg-rose-500/5 text-xs text-rose-700 dark:text-rose-300">
                    <div className="flex items-start gap-2">
                      <AlertTriangle className="w-3.5 h-3.5 text-rose-500 shrink-0 mt-0.5" />
                      <div className="font-mono text-[11px] leading-relaxed break-all">
                        {exec.error_message}
                      </div>
                    </div>
                  </div>
                )}

                {/* ── Expanded Console Logs & Screenshot Evidence ─ */}
                {isExpanded && (
                  <div className="p-4 border-t border-border bg-surface-elevated/40 space-y-3">
                    {/* Every attempt (FR9) — a pass after a failure is flakiness, not success */}
                    {exec.attempts && exec.attempts.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono">
                        <span className="text-text-muted">Attempts:</span>
                        {exec.attempts.map((a) => (
                          <span
                            key={a.attempt}
                            title={a.error_message || undefined}
                            className={`px-1.5 py-0.5 rounded border ${
                              a.status === "passed"
                                ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                                : "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20"
                            }`}
                          >
                            #{a.attempt} {a.status} · {(a.duration_ms / 1000).toFixed(1)}s
                          </span>
                        ))}
                      </div>
                    )}

                    {/* Browser evidence captured at the moment of failure (FR11) */}
                    {!isPassed && (exec.page_url || (exec.network_log?.length ?? 0) > 0 || (exec.console_logs?.length ?? 0) > 0) && (
                      <div className="p-3 rounded-lg border border-border bg-surface space-y-1.5 text-[11px] font-mono">
                        {exec.page_url && (
                          <div className="text-text-secondary">
                            Page at failure: {exec.page_url}
                            {exec.page_title ? ` — “${exec.page_title}”` : ""}
                          </div>
                        )}
                        {(exec.network_log || []).map((n, i) => (
                          <div key={`n${i}`} className="text-rose-600 dark:text-rose-400 break-all">
                            [network] {n.method} {n.url} → {n.type === "http_error" ? `HTTP ${n.status}` : n.error}
                          </div>
                        ))}
                        {(exec.console_logs || []).map((c, i) => (
                          <div key={`c${i}`} className="text-amber-600 dark:text-amber-400 break-all">
                            [console {c.level}] {c.message}
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Failure screenshot if captured */}
                    {hasScreenshot && (
                      <div className="p-3 rounded-lg border border-border bg-surface space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-text-primary">
                          <span className="flex items-center gap-1.5">
                            <Camera className="w-3.5 h-3.5 text-accent" />
                            DOM State Screenshot (Failure Artifact)
                          </span>
                          {screenshotSrc && (
                            <button
                              onClick={() => setZoomedScreenshot(screenshotSrc)}
                              className="text-[11px] text-accent hover:underline flex items-center gap-1 cursor-pointer"
                            >
                              <Maximize2 className="w-3 h-3" /> Full View
                            </button>
                          )}
                        </div>

                        {screenshotSrc && !brokenScreenshots[exec.id] ? (
                          <div
                            onClick={() => setZoomedScreenshot(screenshotSrc)}
                            className="relative max-h-48 overflow-hidden rounded border border-border cursor-pointer group"
                          >
                            <img
                              src={screenshotSrc}
                              alt="Failure screenshot"
                              onError={() =>
                                setBrokenScreenshots((prev) => ({
                                  ...prev,
                                  [exec.id]: true,
                                }))
                              }
                              className="w-full object-cover object-top transition-transform group-hover:scale-[1.01]"
                            />
                            <div className="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 flex items-center justify-center transition-opacity text-white text-xs font-medium">
                              Click to expand screenshot
                            </div>
                          </div>
                        ) : (
                          <div className="p-4 rounded border border-dashed border-border bg-surface-elevated/50 text-center space-y-1">
                            <Camera className="w-5 h-5 text-text-muted mx-auto opacity-60" />
                            <p className="text-[11px] text-text-muted">
                              Screenshot preview unavailable on server
                            </p>
                            {exec.screenshot_path && (
                              <p className="text-[10px] text-text-muted font-mono">
                                Artifact: {exec.screenshot_path}
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Console Execution Logs */}
                    <div className="rounded-lg border border-border bg-[var(--code-bg)] overflow-hidden">
                      <div className="flex items-center justify-between px-3 py-1.5 border-b border-border bg-surface-elevated text-[11px]">
                        <span className="font-mono text-text-muted flex items-center gap-1.5">
                          <Terminal className="w-3.5 h-3.5 text-text-secondary" />
                          Playwright / PyTest Output Logs
                        </span>
                        {exec.logs && (
                          <button
                            onClick={() => handleCopyLogs(exec.id, exec.logs!)}
                            className="flex items-center gap-1 text-text-muted hover:text-text-primary cursor-pointer text-[10px]"
                          >
                            {copiedLogId === exec.id ? (
                              <>
                                <Check className="w-3 h-3 text-emerald-500" />
                                <span>Copied</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3" />
                                <span>Copy</span>
                              </>
                            )}
                          </button>
                        )}
                      </div>

                      <pre className="p-3 text-[11px] font-mono text-text-secondary overflow-x-auto max-h-64 leading-relaxed select-text">
                        {exec.logs || "No stdout/stderr recorded for this execution."}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* ── Zoomed Screenshot Modal ───────────────────────────── */}
      {zoomedScreenshot && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Failure Execution Screenshot"
        >
          <div
            className="fixed inset-0 bg-black/80 backdrop-blur-xs"
            onClick={() => setZoomedScreenshot(null)}
          />
          <div className="relative max-w-5xl max-h-[90vh] bg-surface rounded-xl border border-border overflow-hidden z-10 shadow-2xl flex flex-col">
            <div className="flex items-center justify-between px-4 py-2.5 border-b border-border bg-surface-elevated text-xs font-semibold text-text-primary">
              <span>Failure Execution Screenshot</span>
              <button
                onClick={() => setZoomedScreenshot(null)}
                aria-label="Close screenshot preview"
                className="p-1 rounded text-text-muted hover:text-text-primary cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-3 overflow-auto max-h-[80vh]">
              <img
                src={zoomedScreenshot}
                alt="Enlarged failure evidence"
                className="max-w-full h-auto rounded border border-border"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
