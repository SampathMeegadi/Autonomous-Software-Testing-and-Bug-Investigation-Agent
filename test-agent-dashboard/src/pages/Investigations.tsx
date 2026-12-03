import { useState, useEffect, useCallback } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import {
  ShieldAlert,
  Cpu,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  Camera,
  Terminal,
  RefreshCw,
  Maximize2,
  X,
  Bug,
  ChevronDown,
  ChevronUp,
  FileText,
  Filter,
  Check,
  AlertCircle,
} from "lucide-react";
import {
  api,
  getMediaUrl,
  type Investigation,
  type ExecutionResult,
} from "../api/client";

export default function Investigations() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const executionIdFromUrl = searchParams.get("executionId") || "";
  const investigationIdFromUrl = searchParams.get("id") || "";

  const [investigations, setInvestigations] = useState<Investigation[]>([]);
  const [executions, setExecutions] = useState<ExecutionResult[]>([]);
  const [selectedInvId, setSelectedInvId] = useState<string | null>(
    investigationIdFromUrl || null
  );
  const [loading, setLoading] = useState<boolean>(true);
  const [investigating, setInvestigating] = useState<boolean>(false);
  const [creatingBugReport, setCreatingBugReport] = useState<boolean>(false);
  const [updatingAccuracy, setUpdatingAccuracy] = useState<boolean>(false);
  const [reviewerName, setReviewerName] = useState<string>(() => {
    try {
      return localStorage.getItem("test_agent_reviewer") || "";
    } catch {
      return "";
    }
  });
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [showRawLogs, setShowRawLogs] = useState<boolean>(false);
  const [zoomedScreenshot, setZoomedScreenshot] = useState<string | null>(null);
  const [brokenScreenshots, setBrokenScreenshots] = useState<Record<string, boolean>>({});
  const [selectedExecutionToInvestigate, setSelectedExecutionToInvestigate] =
    useState<string>(executionIdFromUrl || "");

  const applyLoadedData = useCallback(
    (invs: Investigation[], execs: ExecutionResult[]) => {
      setInvestigations(invs);
      setExecutions(execs);
      if (investigationIdFromUrl) {
        setSelectedInvId(investigationIdFromUrl);
      } else if (executionIdFromUrl) {
        const matching = invs.find((i) => i.execution_id === executionIdFromUrl);
        if (matching) {
          setSelectedInvId(matching.id);
        } else if (invs.length > 0) {
          setSelectedInvId(invs[0].id);
        }
      } else if (invs.length > 0) {
        setSelectedInvId((prev) =>
          prev && invs.some((i) => i.id === prev) ? prev : invs[0].id
        );
      } else {
        setSelectedInvId(null);
      }
    },
    [investigationIdFromUrl, executionIdFromUrl]
  );

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [invs, execs] = await Promise.all([
        api.getInvestigations(),
        api.getExecutions(),
      ]);
      applyLoadedData(invs, execs);
    } catch (err: any) {
      setError(err?.message || "Failed to load investigations");
    } finally {
      setLoading(false);
    }
  }, [applyLoadedData]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getInvestigations(), api.getExecutions()])
      .then(([invs, execs]) => {
        if (!cancelled) {
          applyLoadedData(invs, execs);
          setError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load investigations");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [applyLoadedData]);

  useEffect(() => {
    if (!zoomedScreenshot) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomedScreenshot(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomedScreenshot]);

  const handleTriggerInvestigation = async (execId: string) => {
    if (!execId) return;
    try {
      setInvestigating(true);
      setError(null);
      setSuccessMsg(null);
      const newInv = await api.createInvestigation(execId);
      setSuccessMsg(
        `Investigation completed via ${newInv.source === "rule" ? "Rule Engine signature matching" : "LLM forensic reasoning"}.`
      );
      await loadData();
      setSelectedInvId(newInv.id);
      setSearchParams({ id: newInv.id });
    } catch (err: any) {
      setError(err?.message || "Investigation failed");
    } finally {
      setInvestigating(false);
    }
  };

  const handleDraftBugReport = async (invId: string) => {
    try {
      setCreatingBugReport(true);
      setError(null);
      const bug = await api.createBugReport(invId);
      navigate(`/bug-reports?id=${bug.id}`);
    } catch (err: any) {
      setError(err?.message || "Failed to draft bug report");
    } finally {
      setCreatingBugReport(false);
    }
  };

  const handleUpdateAccuracy = async (invId: string, wasCorrect: boolean) => {
    try {
      if (!reviewerName.trim()) {
        setError("Enter your name as reviewer before recording a verdict.");
        return;
      }
      setUpdatingAccuracy(true);
      try {
        localStorage.setItem("test_agent_reviewer", reviewerName.trim());
      } catch {
        // per-browser convenience only
      }
      await api.updateInvestigation(invId, wasCorrect, reviewerName.trim());
      setSuccessMsg(
        `Root cause marked ${wasCorrect ? "correct" : "incorrect"} by ${reviewerName.trim()}. ` +
          "This verdict calibrates future confidence for the same rule."
      );
      await loadData();
    } catch (err: any) {
      setError(err?.message || "Failed to record verdict");
    } finally {
      setUpdatingAccuracy(false);
    }
  };

  const selectedInvestigation = investigations.find((i) => i.id === selectedInvId);
  const correspondingExecution = selectedInvestigation
    ? executions.find((e) => e.id === selectedInvestigation.execution_id)
    : null;

  const failedExecutions = executions.filter(
    (e) => e.status === "failed" || e.status === "error"
  );
  const investigatedExecutionIds = new Set(investigations.map((i) => i.execution_id));
  const uninvestigatedExecutions = failedExecutions.filter(
    (e) => !investigatedExecutionIds.has(e.id)
  );

  const filteredInvestigations = investigations.filter((inv) => {
    if (sourceFilter === "all") return true;
    return inv.source === sourceFilter;
  });

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Forensic Root-Cause Analysis
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Rule-based signature matching, AI causal inference, multi-modal evidence citations, and ground-truth validation.
          </p>
        </div>

        {/* Trigger uninvestigated failure dropdown & refresh */}
        <div className="flex flex-wrap items-center gap-2">
          {uninvestigatedExecutions.length > 0 && (
            <div className="flex items-center gap-1.5 bg-surface border border-border rounded-lg px-2.5 py-1 text-xs">
              <span className="text-[11px] text-text-muted">New Failure:</span>
              <select
                value={selectedExecutionToInvestigate}
                onChange={(e) => setSelectedExecutionToInvestigate(e.target.value)}
                className="bg-transparent text-text-primary focus:outline-none cursor-pointer text-xs max-w-[200px] truncate"
              >
                <option value="" className="bg-surface text-text-primary">
                  Select failure to investigate...
                </option>
                {uninvestigatedExecutions.map((e) => (
                  <option
                    key={e.id}
                    value={e.id}
                    className="bg-surface text-text-primary"
                  >
                    {e.test_case_title || e.id.slice(0, 8)} ({e.status})
                  </option>
                ))}
              </select>
              <button
                onClick={() => handleTriggerInvestigation(selectedExecutionToInvestigate)}
                disabled={!selectedExecutionToInvestigate || investigating}
                className="px-2 py-0.5 rounded bg-accent hover:bg-accent-hover text-white text-[11px] font-medium transition-colors disabled:opacity-40 cursor-pointer"
              >
                {investigating ? "Analyzing..." : "Analyze"}
              </button>
            </div>
          )}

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

      {successMsg && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-600 dark:text-emerald-400 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {loading && investigations.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface">
          <RefreshCw className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
          <p className="text-xs text-text-secondary">Loading forensic investigations...</p>
        </div>
      ) : investigations.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface p-6 space-y-3">
          <ShieldAlert className="w-10 h-10 text-text-muted mx-auto opacity-50" />
          <h3 className="text-sm font-semibold text-text-primary">
            No Investigations Conducted
          </h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            When automated test executions fail, the forensic agent analyzes console logs, DOM states, and error signatures.
          </p>
          {failedExecutions.length > 0 && (
            <button
              onClick={() => handleTriggerInvestigation(failedExecutions[0].id)}
              disabled={investigating}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium cursor-pointer"
            >
              <span>Investigate Latest Failure ({failedExecutions[0].id.slice(0, 8)})</span>
            </button>
          )}
        </div>
      ) : (
        /* ── Split Forensic Workbench ───────────────────────── */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* ── Left Column: Investigation Catalog (4 cols) ─── */}
          <div className="lg:col-span-4 rounded-xl border border-border bg-surface overflow-hidden shadow-xs flex flex-col">
            <div className="p-3 border-b border-border bg-surface-elevated/40 flex items-center justify-between text-xs">
              <span className="font-semibold text-text-primary">
                Investigation Index ({investigations.length})
              </span>
              <div className="flex items-center gap-1">
                <Filter className="w-3 h-3 text-text-muted" />
                <select
                  value={sourceFilter}
                  onChange={(e) => setSourceFilter(e.target.value)}
                  className="bg-surface border border-border rounded px-1.5 py-0.5 text-text-secondary text-[11px] focus:outline-none cursor-pointer"
                >
                  <option value="all">All Engines</option>
                  <option value="rule">Rule-Based</option>
                  <option value="llm">LLM Reasoning</option>
                </select>
              </div>
            </div>

            <div className="divide-y divide-border max-h-[700px] overflow-y-auto">
              {filteredInvestigations.map((inv) => {
                const isSelected = inv.id === selectedInvId;
                const isRule = inv.source === "rule";

                return (
                  <button
                    key={inv.id}
                    onClick={() => {
                      setSelectedInvId(inv.id);
                      setSearchParams({ id: inv.id });
                    }}
                    className={`w-full text-left p-3 transition-colors cursor-pointer flex flex-col gap-1.5 ${
                      isSelected
                        ? "bg-surface-elevated border-l-2 border-l-accent"
                        : "hover:bg-surface-hover/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono uppercase ${
                            isRule
                              ? "bg-cyan-500/10 text-cyan-600 dark:text-cyan-400 border border-cyan-500/20"
                              : "bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/20"
                          }`}
                        >
                          {isRule ? <Cpu className="w-2.5 h-2.5" /> : <Sparkles className="w-2.5 h-2.5" />}
                          {isRule ? "Rule" : "LLM"}
                        </span>

                        <span className="text-[10px] font-mono text-text-muted">
                          {inv.confidence_score}% conf
                        </span>
                      </div>

                      <span className="text-[10px] text-text-muted font-mono">
                        {inv.created_at
                          ? new Date(inv.created_at).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })
                          : ""}
                      </span>
                    </div>

                    <h4 className="text-xs font-medium text-text-primary line-clamp-2 leading-snug">
                      {inv.root_cause}
                    </h4>

                    {inv.failure_category && (
                      <span className="text-[10px] font-mono text-text-muted capitalize">
                        {inv.failure_category.replace(/_/g, " ")}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          {/* ── Right Column: Forensic RCA Canvas (8 cols) ──── */}
          {selectedInvestigation ? (
            <div className="lg:col-span-8 space-y-4">
              {(() => {
                const screenshotSrc = getMediaUrl(
                  selectedInvestigation.screenshot_analyzed ||
                    correspondingExecution?.screenshot_path ||
                    correspondingExecution?.screenshot_url
                );

                return (
                  <>
                    {/* Header & Primary Actions */}
                    <div className="rounded-xl border border-border bg-surface p-4 shadow-xs space-y-3">
                      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 border-b border-border pb-3">
                        <div className="space-y-1 min-w-0">
                          <div className="flex items-center gap-2">
                            <span
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono uppercase font-semibold ${
                                selectedInvestigation.source === "rule"
                                  ? "bg-cyan-500/10 text-cyan-600 dark:text-cyan-400 border border-cyan-500/20"
                                  : "bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/20"
                              }`}
                            >
                              {selectedInvestigation.source === "rule" ? (
                                <>
                                  <Cpu className="w-3 h-3" />
                                  Rule {selectedInvestigation.rule_id || "Match"}
                                </>
                              ) : selectedInvestigation.source === "llm" ? (
                                <>
                                  <Sparkles className="w-3 h-3" />
                                  LLM Inference
                                </>
                              ) : (
                                <>
                                  <AlertCircle className="w-3 h-3" />
                                  No automated diagnosis
                                </>
                              )}
                            </span>
                            <span className="text-[11px] font-mono text-text-muted">
                              ID: {selectedInvestigation.id.slice(0, 8)}
                            </span>
                          </div>
                          <h2 className="text-sm font-semibold text-text-primary">
                            Root Cause: {selectedInvestigation.root_cause}
                          </h2>
                        </div>

                        {/* Actions */}
                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            onClick={() => handleDraftBugReport(selectedInvestigation.id)}
                            disabled={creatingBugReport}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium transition-colors cursor-pointer shadow-xs"
                          >
                            <Bug className="w-3.5 h-3.5" />
                            <span>Draft Bug Report</span>
                          </button>
                        </div>
                      </div>

                      {/* Accuracy Verdict Gate (PRD §8.3 Ground Truth) */}
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-lg bg-surface-elevated text-xs border border-border">
                        <div className="space-y-0.5">
                          <span className="font-medium text-text-primary block">
                            Ground-Truth Validation Gate
                          </span>
                          <span className="text-[11px] text-text-muted">
                            {selectedInvestigation.was_correct === true || selectedInvestigation.was_correct === false
                              ? `Reviewed by ${selectedInvestigation.reviewed_by || "unknown"}: ${selectedInvestigation.was_correct ? "correct" : "incorrect"}.`
                              : selectedInvestigation.needs_human_review
                              ? "Mandatory review (FR14): confirm the root cause before a bug report can be drafted."
                              : "Is this root cause accurate? Your verdict feeds the accuracy metric and calibrates future confidence."}
                          </span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <input
                            value={reviewerName}
                            onChange={(e) => setReviewerName(e.target.value)}
                            placeholder="Reviewer name"
                            aria-label="Reviewer name"
                            className="w-32 px-2 py-1 rounded border border-border bg-surface text-[11px] text-text-primary"
                          />
                          <button
                            onClick={() => handleUpdateAccuracy(selectedInvestigation.id, true)}
                            disabled={updatingAccuracy}
                            className="flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600/15 hover:bg-emerald-600/25 border border-emerald-500/30 text-emerald-700 dark:text-emerald-300 font-medium text-[11px] transition-colors cursor-pointer"
                          >
                            <Check className="w-3 h-3" />
                            <span>Correct</span>
                          </button>
                          <button
                            onClick={() => handleUpdateAccuracy(selectedInvestigation.id, false)}
                            disabled={updatingAccuracy}
                            className="flex items-center gap-1 px-2.5 py-1 rounded bg-rose-600/15 hover:bg-rose-600/25 border border-rose-500/30 text-rose-700 dark:text-rose-300 font-medium text-[11px] transition-colors cursor-pointer"
                          >
                            <X className="w-3 h-3" />
                            <span>Incorrect</span>
                          </button>
                        </div>
                      </div>

                      {/* Confidence Meter */}
                      <div className="p-3 rounded-lg border border-border bg-surface-elevated/40 space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-text-muted font-mono text-[11px]">
                            Engine Confidence Calibration
                          </span>
                          <span className="font-mono font-bold text-text-primary text-xs">
                            {selectedInvestigation.confidence_score}%
                          </span>
                        </div>
                        <div className="w-full h-1.5 rounded-full bg-border overflow-hidden">
                          <div
                            className="h-full bg-accent rounded-full transition-all duration-500"
                            style={{ width: `${selectedInvestigation.confidence_score}%` }}
                          />
                        </div>
                        {selectedInvestigation.confidence_basis && (
                          <div className="text-[10px] font-mono text-text-muted space-y-0.5 pt-1">
                            {"evidence_strength" in selectedInvestigation.confidence_basis && (
                              <div>
                                evidence strength {selectedInvestigation.confidence_basis.evidence_strength} · human verdicts{" "}
                                {selectedInvestigation.confidence_basis.human_verdicts?.correct ?? 0}/
                                {selectedInvestigation.confidence_basis.human_verdicts?.reviewed ?? 0} correct
                              </div>
                            )}
                            {(selectedInvestigation.confidence_basis.adjustments || []).map((a: string, i: number) => (
                              <div key={i}>{a}</div>
                            ))}
                            {selectedInvestigation.confidence_basis.citations_dropped_as_unverifiable > 0 && (
                              <div>
                                {selectedInvestigation.confidence_basis.citations_dropped_as_unverifiable} LLM citation(s)
                                dropped: not found in the evidence
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Suggested Remediation Action */}
                    {selectedInvestigation.suggested_action && (
                      <div className="p-4 rounded-xl border border-border bg-surface shadow-xs space-y-1.5">
                        <div className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                          <FileText className="w-3.5 h-3.5 text-accent" />
                          <span>Suggested Remediation</span>
                        </div>
                        <p className="text-xs text-text-secondary font-mono leading-relaxed bg-surface-elevated p-2.5 rounded border border-border">
                          {selectedInvestigation.suggested_action}
                        </p>
                      </div>
                    )}

                    {/* Evidence Citations */}
                    {selectedInvestigation.evidence_citations &&
                      selectedInvestigation.evidence_citations.length > 0 && (
                        <div className="p-4 rounded-xl border border-border bg-surface shadow-xs space-y-2">
                          <span className="text-xs font-semibold text-text-primary block">
                            Evidence Citations & Signatures ({selectedInvestigation.evidence_citations.length})
                          </span>
                          <div className="space-y-1.5">
                            {selectedInvestigation.evidence_citations.map((cite, idx) => (
                              <div
                                key={idx}
                                className="p-2 rounded bg-surface-elevated border border-border text-xs font-mono text-text-secondary flex items-start gap-2"
                              >
                                <span className="text-text-muted text-[10px] w-4 pt-0.5">
                                  #{idx + 1}
                                </span>
                                <span className="flex-1">{cite}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                    {/* Visual Screenshot Evidence */}
                    {screenshotSrc && (
                      <div className="p-4 rounded-xl border border-border bg-surface shadow-xs space-y-2">
                        <div className="flex items-center justify-between text-xs font-semibold text-text-primary">
                          <span className="flex items-center gap-1.5">
                            <Camera className="w-3.5 h-3.5 text-accent" />
                            Visual Failure Evidence
                          </span>
                          {!brokenScreenshots[selectedInvestigation.id] && (
                            <button
                              onClick={() => setZoomedScreenshot(screenshotSrc)}
                              className="text-[11px] text-accent hover:underline flex items-center gap-1 cursor-pointer"
                            >
                              <Maximize2 className="w-3 h-3" /> Full Resolution
                            </button>
                          )}
                        </div>
                        {!brokenScreenshots[selectedInvestigation.id] ? (
                          <div
                            onClick={() => setZoomedScreenshot(screenshotSrc)}
                            className="relative max-h-56 overflow-hidden rounded border border-border cursor-pointer group"
                          >
                            <img
                              src={screenshotSrc}
                              alt="Analyzed failure screenshot"
                              onError={() =>
                                setBrokenScreenshots((prev) => ({
                                  ...prev,
                                  [selectedInvestigation.id]: true,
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
                          </div>
                        )}
                      </div>
                    )}

                    {/* Raw Logs Accordion */}
                    <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
                      <button
                        onClick={() => setShowRawLogs(!showRawLogs)}
                        className="w-full flex items-center justify-between p-3 bg-surface-elevated/40 text-xs font-medium text-text-secondary hover:text-text-primary cursor-pointer"
                      >
                        <span className="flex items-center gap-1.5 font-mono text-[11px]">
                          <Terminal className="w-3.5 h-3.5" />
                          Runtime Logs & Stack Trace
                        </span>
                        {showRawLogs ? (
                          <ChevronUp className="w-4 h-4" />
                        ) : (
                          <ChevronDown className="w-4 h-4" />
                        )}
                      </button>

                      {showRawLogs && (
                        <div className="p-3 border-t border-border bg-[var(--code-bg)]">
                          <pre className="text-[11px] font-mono text-text-secondary overflow-x-auto max-h-64 leading-relaxed">
                            {selectedInvestigation.logs_analyzed ||
                              correspondingExecution?.logs ||
                              "No logs available."}
                          </pre>
                        </div>
                      )}
                    </div>
                  </>
                );
              })()}
            </div>
          ) : null}
        </div>
      )}

      {/* ── Zoomed Screenshot Modal ───────────────────────────── */}
      {zoomedScreenshot && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-black/80 backdrop-blur-xs"
            onClick={() => setZoomedScreenshot(null)}
          />
          <div className="relative max-w-5xl max-h-[90vh] bg-surface rounded-xl border border-border overflow-hidden z-10 shadow-2xl flex flex-col">
            <div className="flex items-center justify-between px-4 py-2.5 border-b border-border bg-surface-elevated text-xs font-semibold text-text-primary">
              <span>Failure Execution Artifact</span>
              <button
                onClick={() => setZoomedScreenshot(null)}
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
