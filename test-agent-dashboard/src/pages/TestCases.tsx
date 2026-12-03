import { useState, useEffect, useCallback } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import {
  FlaskConical,
  Play,
  Loader2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RefreshCw,
  Filter,
  ArrowRight,
  Layers,
  Search,
  Code2,
} from "lucide-react";
import {
  api,
  type TestCase,
  type TestRun,
  type ExecutionResult,
  type FlakeRateResponse,
  DEFAULT_TARGET_URL,
} from "../api/client";
import { CodeViewer } from "../components/CodeViewer";

export default function TestCases() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const runIdFromUrl = searchParams.get("runId") || "";

  const [testCases, setTestCases] = useState<TestCase[]>([]);
  const [testRuns, setTestRuns] = useState<TestRun[]>([]);
  const [flakeRates, setFlakeRates] = useState<Record<string, FlakeRateResponse>>({});
  const [selectedRunId, setSelectedRunId] = useState<string>(runIdFromUrl);
  const [selectedTestCaseId, setSelectedTestCaseId] = useState<string | null>(null);
  const [searchFilter, setSearchFilter] = useState<string>("");
  const [activeInspectorTab, setActiveInspectorTab] = useState<"code" | "selectors">("code");
  const [loading, setLoading] = useState<boolean>(true);
  const [executing, setExecuting] = useState<boolean>(false);
  const [executionResult, setExecutionResult] = useState<ExecutionResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [targetUrl, setTargetUrl] = useState<string>(DEFAULT_TARGET_URL);
  const [maxRetries, setMaxRetries] = useState<number>(2);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [runs, cases] = await Promise.all([
        api.getTestRuns(),
        api.getTestCases(selectedRunId || undefined),
      ]);
      setTestRuns(runs);
      setTestCases(cases);

      if (cases.length > 0) {
        setSelectedTestCaseId((prev) =>
          prev && cases.some((c) => c.id === prev) ? prev : cases[0].id
        );
      } else {
        setSelectedTestCaseId(null);
      }

      // Load flakiness data
      const flakeMap: Record<string, FlakeRateResponse> = {};
      await Promise.all(
        cases.map(async (tc) => {
          try {
            const fr = await api.getFlakeRate(tc.id);
            flakeMap[tc.id] = fr;
          } catch {
            // ignore if not yet recorded
          }
        })
      );
      setFlakeRates(flakeMap);
    } catch (err: any) {
      setError(err?.message || "Failed to load test cases");
    } finally {
      setLoading(false);
    }
  }, [selectedRunId]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getTestRuns(),
      api.getTestCases(selectedRunId || undefined),
    ])
      .then(async ([runs, cases]) => {
        if (cancelled) return;
        setTestRuns(runs);
        setTestCases(cases);
        setError(null);
        if (cases.length > 0) {
          setSelectedTestCaseId((prev) =>
            prev && cases.some((c) => c.id === prev) ? prev : cases[0].id
          );
        } else {
          setSelectedTestCaseId(null);
        }
        const flakeMap: Record<string, FlakeRateResponse> = {};
        await Promise.all(
          cases.map(async (tc) => {
            try {
              const fr = await api.getFlakeRate(tc.id);
              flakeMap[tc.id] = fr;
            } catch {
              // ignore if not yet recorded
            }
          })
        );
        if (!cancelled) setFlakeRates(flakeMap);
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load test cases");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRunId]);

  const handleSelectRun = (runId: string) => {
    setSelectedRunId(runId);
    if (runId) {
      setSearchParams({ runId });
    } else {
      setSearchParams({});
    }
  };

  const selectedTestCase = testCases.find((c) => c.id === selectedTestCaseId);

  const handleExecute = async () => {
    if (!selectedTestCase) return;
    try {
      setExecuting(true);
      setError(null);
      setExecutionResult(null);

      const result = await api.executeTestCase(
        selectedTestCase.id,
        targetUrl,
        maxRetries
      );
      setExecutionResult(result);

      const updatedCases = await api.getTestCases(selectedRunId || undefined);
      setTestCases(updatedCases);
    } catch (err: any) {
      setError(err?.message || "Execution failed");
    } finally {
      setExecuting(false);
    }
  };

  const filteredCases = testCases.filter((tc) => {
    if (!searchFilter.trim()) return true;
    const q = searchFilter.toLowerCase();
    return (
      tc.title.toLowerCase().includes(q) ||
      tc.framework.toLowerCase().includes(q) ||
      tc.id.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Test Cases Workbench
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Automated test scripts with DOM-grounded multi-strategy locators and self-healing telemetry.
          </p>
        </div>

        {/* Filter by Test Run & Refresh */}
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
                  {r.requirement?.slice(0, 32) || "Run"}... ({r.status})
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

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-xs text-rose-600 dark:text-rose-400 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && testCases.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface">
          <Loader2 className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
          <p className="text-xs text-text-secondary">Loading test cases...</p>
        </div>
      ) : testCases.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface p-6 space-y-3">
          <FlaskConical className="w-10 h-10 text-text-muted mx-auto opacity-50" />
          <h3 className="text-sm font-semibold text-text-primary">
            No Test Cases Generated
          </h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Test cases are generated from approved scenarios. Go to Requirements, review scenarios, and click "Generate Automation Tests".
          </p>
          <button
            onClick={() => navigate("/")}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-colors cursor-pointer"
          >
            <span>Go to Requirements</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : (
        /* ── Split Workbench ───────────────────────────────── */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* ── Left Column: Test Cases Directory (4 cols) ──── */}
          <div className="lg:col-span-4 rounded-xl border border-border bg-surface overflow-hidden shadow-xs flex flex-col">
            <div className="p-3 border-b border-border bg-surface-elevated/40 space-y-2">
              <div className="flex items-center justify-between text-xs font-semibold text-text-primary">
                <span>Test Catalog</span>
                <span className="font-mono text-[11px] text-text-muted">
                  {filteredCases.length} tests
                </span>
              </div>
              <div className="relative">
                <Search className="absolute left-2.5 top-2 w-3.5 h-3.5 text-text-muted" />
                <input
                  type="text"
                  placeholder="Filter tests..."
                  value={searchFilter}
                  onChange={(e) => setSearchFilter(e.target.value)}
                  className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md bg-surface border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong"
                />
              </div>
            </div>

            <div className="divide-y divide-border max-h-[700px] overflow-y-auto">
              {filteredCases.map((tc) => {
                const isSelected = tc.id === selectedTestCaseId;
                const fr = flakeRates[tc.id];

                return (
                  <button
                    key={tc.id}
                    onClick={() => {
                      setSelectedTestCaseId(tc.id);
                      setExecutionResult(null);
                    }}
                    className={`w-full text-left p-3 transition-colors cursor-pointer flex flex-col gap-1.5 ${
                      isSelected
                        ? "bg-surface-elevated border-l-2 border-l-accent"
                        : "hover:bg-surface-hover/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-mono uppercase bg-surface-elevated text-text-secondary border border-border">
                          {tc.framework}
                        </span>

                        {fr && fr.total_executions > 1 ? (
                          fr.flake_rate === 0 ? (
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono text-emerald-600 dark:text-emerald-400 bg-emerald-500/10">
                              0% Flake
                            </span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono text-amber-600 dark:text-amber-400 bg-amber-500/10">
                              {Math.round(fr.flake_rate * 100)}% Flake
                            </span>
                          )
                        ) : null}
                      </div>

                      <span
                        className={`text-[10px] font-mono capitalize ${
                          tc.status === "executed"
                            ? "text-emerald-600 dark:text-emerald-400"
                            : "text-text-muted"
                        }`}
                      >
                        {tc.status}
                      </span>
                    </div>

                    <h4 className="text-xs font-medium text-text-primary line-clamp-2 leading-snug">
                      {tc.title}
                    </h4>

                    <div className="flex items-center justify-between text-[10px] text-text-muted font-mono">
                      <span>{tc.selectors?.length || 0} locators</span>
                      <span>
                        {tc.created_at
                          ? new Date(tc.created_at).toLocaleDateString()
                          : ""}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* ── Right Column: Inspector & Execution Console (8 cols) ─ */}
          {selectedTestCase ? (
            <div className="lg:col-span-8 space-y-4">
              {/* Test Header & Runner Strip */}
              <div className="rounded-xl border border-border bg-surface p-4 shadow-xs space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 border-b border-border pb-3">
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-surface-elevated text-accent border border-border">
                        {selectedTestCase.framework}
                      </span>
                      <span className="text-[11px] font-mono text-text-muted">
                        ID: {selectedTestCase.id.slice(0, 8)}
                      </span>
                    </div>
                    <h2 className="text-sm font-semibold text-text-primary leading-tight">
                      {selectedTestCase.title}
                    </h2>
                  </div>

                  <button
                    id="run-test-case-btn"
                    onClick={handleExecute}
                    disabled={executing}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors cursor-pointer shrink-0 ${
                      executing
                        ? "bg-surface-elevated border border-border text-text-muted cursor-not-allowed"
                        : "bg-emerald-600 hover:bg-emerald-500 text-white shadow-xs"
                    }`}
                  >
                    {executing ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>Running Script...</span>
                      </>
                    ) : (
                      <>
                        <Play className="w-3.5 h-3.5 fill-white" />
                        <span>Execute Test</span>
                      </>
                    )}
                  </button>
                </div>

                {/* Execution parameters */}
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 text-xs items-center">
                  <div className="sm:col-span-8">
                    <label className="block text-[11px] text-text-muted mb-1 font-mono">
                      Target Staging URL
                    </label>
                    <input
                      type="text"
                      value={targetUrl}
                      onChange={(e) => setTargetUrl(e.target.value)}
                      className="w-full px-2.5 py-1.5 text-xs rounded bg-surface-elevated border border-border text-text-primary font-mono focus:outline-none focus:border-border-strong"
                    />
                  </div>

                  <div className="sm:col-span-4">
                    <label className="block text-[11px] text-text-muted mb-1 font-mono">
                      Max Retries
                    </label>
                    <select
                      value={maxRetries}
                      onChange={(e) => setMaxRetries(Number(e.target.value))}
                      className="w-full px-2 py-1.5 text-xs rounded bg-surface-elevated border border-border text-text-primary focus:outline-none cursor-pointer"
                    >
                      <option value={0}>0 retries</option>
                      <option value={1}>1 retry</option>
                      <option value={2}>2 retries (standard)</option>
                      <option value={3}>3 retries</option>
                    </select>
                  </div>
                </div>

                {/* Execution result feedback banner */}
                {executionResult && (
                  <div
                    className={`p-3 rounded-lg border flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs ${
                      executionResult.status === "passed"
                        ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                        : "bg-rose-500/10 border-rose-500/20 text-rose-700 dark:text-rose-300"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      {executionResult.status === "passed" ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                      ) : (
                        <XCircle className="w-4 h-4 text-rose-500 shrink-0" />
                      )}
                      <div>
                        <span className="font-semibold uppercase tracking-wider font-mono text-[11px]">
                          Result: {executionResult.status}
                        </span>{" "}
                        <span className="text-text-muted font-mono">
                          ({executionResult.duration_ms}ms · {executionResult.retry_count} retries)
                        </span>
                        {executionResult.error_message && (
                          <p className="text-[11px] mt-0.5 font-mono line-clamp-1">
                            {executionResult.error_message}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {(executionResult.status === "failed" ||
                        executionResult.status === "error") && (
                        <button
                          onClick={() =>
                            navigate(
                              `/investigations?executionId=${executionResult.id}`
                            )
                          }
                          className="px-2.5 py-1 rounded bg-rose-600 hover:bg-rose-500 text-white font-medium text-[11px] transition-colors cursor-pointer"
                        >
                          Investigate Failure
                        </button>
                      )}
                      <button
                        onClick={() => navigate(`/executions?runId=${selectedTestCase.test_run_id}`)}
                        className="px-2.5 py-1 rounded border border-border bg-surface text-text-primary text-[11px] font-medium hover:bg-surface-hover transition-colors cursor-pointer"
                      >
                        All Executions
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Inspector Tabs (Code & Grounded Locators) */}
              <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
                <div className="flex items-center gap-1 px-4 py-2 border-b border-border bg-surface-elevated/40 text-xs">
                  <button
                    onClick={() => setActiveInspectorTab("code")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md font-medium transition-colors cursor-pointer ${
                      activeInspectorTab === "code"
                        ? "bg-surface border border-border text-text-primary shadow-xs font-semibold"
                        : "text-text-muted hover:text-text-primary border border-transparent"
                    }`}
                  >
                    <Code2 className="w-3.5 h-3.5" />
                    <span>Automation Script</span>
                  </button>
                  <button
                    onClick={() => setActiveInspectorTab("selectors")}
                    className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md font-medium transition-colors cursor-pointer ${
                      activeInspectorTab === "selectors"
                        ? "bg-surface border border-border text-text-primary shadow-xs font-semibold"
                        : "text-text-muted hover:text-text-primary border border-transparent"
                    }`}
                  >
                    <Layers className="w-3.5 h-3.5" />
                    <span>Grounded Locators ({selectedTestCase.selectors?.length || 0})</span>
                  </button>
                </div>

                <div className="p-4">
                  {activeInspectorTab === "code" ? (
                    <CodeViewer
                      code={selectedTestCase.test_code}
                      language={
                        selectedTestCase.framework === "pytest" ||
                        selectedTestCase.framework === "selenium"
                          ? "python"
                          : "typescript"
                      }
                      title={
                        selectedTestCase.file_path
                          ? `backend/generated_tests/${selectedTestCase.file_path.replace(/\\/g, "/").split("/").pop()}`
                          : undefined
                      }
                      selectors={selectedTestCase.selectors}
                      executionLogs={executionResult?.logs}
                      executionStatus={executionResult?.status}
                    />
                  ) : (
                    /* Grounded Locators Table */
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-border text-[10px] font-mono text-text-muted uppercase">
                            <th className="pb-2 font-medium">Element</th>
                            <th className="pb-2 font-medium">Primary Selector</th>
                            <th className="pb-2 font-medium">Fallback Strategies</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {selectedTestCase.selectors && selectedTestCase.selectors.length > 0 ? (
                            selectedTestCase.selectors.map((sel, sIdx) => (
                              <tr key={sIdx} className="hover:bg-surface-hover/30">
                                <td className="py-2.5 font-semibold text-text-primary font-mono text-[11px]">
                                  {sel.name}
                                </td>
                                <td className="py-2.5 font-mono text-accent text-[11px]">
                                  {sel.primary}
                                </td>
                                <td className="py-2.5 font-mono text-text-muted text-[11px]">
                                  {sel.fallbacks && sel.fallbacks.length > 0 ? (
                                    <div className="flex flex-wrap gap-1">
                                      {sel.fallbacks.map((fb, fIdx) => (
                                        <span
                                          key={fIdx}
                                          className="px-1.5 py-0.5 rounded bg-surface-elevated border border-border text-[10px]"
                                        >
                                          {fb}
                                        </span>
                                      ))}
                                    </div>
                                  ) : (
                                    <span className="text-text-muted/60">—</span>
                                  )}
                                </td>
                              </tr>
                            ))
                          ) : (
                            <tr>
                              <td colSpan={3} className="py-6 text-center text-text-muted">
                                No DOM selectors extracted for this test case.
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
