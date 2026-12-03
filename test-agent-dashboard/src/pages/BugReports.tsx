import { useState, useEffect, useCallback } from "react";
import { useSearchParams, useNavigate, Link } from "react-router-dom";
import {
  Bug,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Clock,
  UserCheck,
  Edit3,
  Save,
  X,
  Camera,
  RefreshCw,
  ArrowRight,
  ShieldCheck,
  Search,
  RotateCcw,
} from "lucide-react";
import {
  api,
  type BugReport,
  type BugReportStatus,
  type BugReportSeverity,
  type BugReportStep,
} from "../api/client";

export default function BugReports() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const bugIdFromUrl = searchParams.get("id") || "";

  const [reports, setReports] = useState<BugReport[]>([]);
  const [selectedBugId, setSelectedBugId] = useState<string | null>(
    bugIdFromUrl || null
  );
  const [activeTab, setActiveTab] = useState<string>("all");
  const [searchFilter, setSearchFilter] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [updating, setUpdating] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Edit Mode state
  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [editTitle, setEditTitle] = useState<string>("");
  const [editSeverity, setEditSeverity] = useState<BugReportSeverity>("medium");
  const [editExpected, setEditExpected] = useState<string>("");
  const [editActual, setEditActual] = useState<string>("");
  const [editSteps, setEditSteps] = useState<string>("");

  // Approval Modal state
  const [showApprovalModal, setShowApprovalModal] = useState<boolean>(false);
  const [approverName, setApproverName] = useState<string>(
    "Lead QA Engineer"
  );

  const applyReports = useCallback(
    (data: BugReport[]) => {
      setReports(data);
      if (bugIdFromUrl) {
        setSelectedBugId(bugIdFromUrl);
      } else if (data.length > 0) {
        setSelectedBugId((prev) =>
          prev && data.some((b) => b.id === prev) ? prev : data[0].id
        );
      } else {
        setSelectedBugId(null);
      }
    },
    [bugIdFromUrl]
  );

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await api.getBugReports();
      applyReports(data);
    } catch (err: any) {
      setError(err?.message || "Failed to load bug reports");
    } finally {
      setLoading(false);
    }
  }, [applyReports]);

  useEffect(() => {
    let cancelled = false;
    api
      .getBugReports()
      .then((data) => {
        if (!cancelled) {
          applyReports(data);
          setError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load bug reports");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [applyReports]);

  const selectedReport = reports.find((b) => b.id === selectedBugId);

  const startEditingReport = (report: BugReport) => {
    setEditTitle(report.title || "");
    setEditSeverity(report.severity || "medium");
    setEditExpected(report.expected_behavior || "");
    setEditActual(report.actual_behavior || "");
    setEditSteps(
      Array.isArray(report.steps_to_reproduce)
        ? report.steps_to_reproduce
            .map((s: any, idx: number) => {
              if (typeof s === "string") return `${idx + 1}. ${s}`;
              return `${s.step || idx + 1}. ${s.action || JSON.stringify(s)}`;
            })
            .join("\n")
        : ""
    );
    setIsEditing(true);
  };

  useEffect(() => {
    if (!showApprovalModal) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowApprovalModal(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showApprovalModal]);

  const handleSaveEdits = async () => {
    if (!selectedReport) return;
    try {
      setUpdating(true);
      setError(null);

      const parsedSteps: BugReportStep[] = editSteps
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line, idx) => {
          const cleaned = line.replace(/^\d+[.)]\s*/, "");
          return { step: idx + 1, action: cleaned };
        });

      const updated = await api.updateBugReport(selectedReport.id, {
        title: editTitle,
        severity: editSeverity,
        expected_behavior: editExpected,
        actual_behavior: editActual,
        steps_to_reproduce: parsedSteps,
      });

      setReports((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setIsEditing(false);
      setSuccessMsg("Bug report updated successfully.");
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || "Failed to update bug report");
    } finally {
      setUpdating(false);
    }
  };

  const handleApprove = async () => {
    if (!selectedReport) return;
    try {
      setUpdating(true);
      setError(null);
      const updated = await api.updateBugReport(selectedReport.id, {
        status: "approved",
        approved_by: approverName.trim() || "Lead QA Engineer",
      });

      setReports((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setShowApprovalModal(false);
      setSuccessMsg(`Bug report approved by ${updated.approved_by}. Mark as Fixed once resolved to auto-generate a regression test.`);
      setTimeout(() => setSuccessMsg(null), 5000);
    } catch (err: any) {
      setError(err?.message || "Failed to approve bug report");
    } finally {
      setUpdating(false);
    }
  };

  const handleMarkFixed = async () => {
    if (!selectedReport) return;
    try {
      setUpdating(true);
      setError(null);
      const updated = await api.updateBugReport(selectedReport.id, {
        status: "fixed",
      });
      setReports((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setSuccessMsg("Bug marked as Fixed — permanent regression test generated in Regression Suite.");
      setTimeout(() => setSuccessMsg(null), 5000);
    } catch (err: any) {
      setError(err?.message || "Failed to mark bug as fixed");
    } finally {
      setUpdating(false);
    }
  };

  const handleReject = async () => {
    if (!selectedReport) return;
    try {
      setUpdating(true);
      setError(null);
      const updated = await api.updateBugReport(selectedReport.id, {
        status: "rejected",
      });

      setReports((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setSuccessMsg("Bug report marked as rejected (false positive).");
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || "Failed to reject bug report");
    } finally {
      setUpdating(false);
    }
  };

  const handleRevertToDraft = async () => {
    if (!selectedReport) return;
    try {
      setUpdating(true);
      setError(null);
      const updated = await api.updateBugReport(selectedReport.id, {
        status: "draft",
        approved_by: undefined,
      });

      setReports((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setSuccessMsg("Report reverted to Draft for further review.");
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setError(err?.message || "Failed to revert bug report");
    } finally {
      setUpdating(false);
    }
  };

  const filteredReports = reports.filter((r) => {
    const matchesTab = activeTab === "all" || r.status === activeTab;
    if (!matchesTab) return false;
    if (!searchFilter.trim()) return true;
    const q = searchFilter.toLowerCase();
    return (
      r.title.toLowerCase().includes(q) ||
      (r.root_cause && r.root_cause.toLowerCase().includes(q)) ||
      r.id.toLowerCase().includes(q)
    );
  });

  const draftCount = reports.filter((r) => r.status === "draft").length;
  const approvedCount = reports.filter((r) => r.status === "approved").length;
  const fixedCount = reports.filter((r) => r.status === "fixed").length;
  const rejectedCount = reports.filter((r) => r.status === "rejected").length;

  const getSeverityBadge = (sev: BugReportSeverity) => {
    switch (sev) {
      case "critical":
        return "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20 font-semibold";
      case "high":
        return "bg-orange-500/10 text-orange-600 dark:text-orange-400 border-orange-500/20 font-medium";
      case "medium":
        return "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20";
      case "low":
        return "bg-zinc-500/10 text-zinc-600 dark:text-zinc-400 border-zinc-500/20";
      default:
        return "bg-surface-elevated text-text-muted border-border";
    }
  };

  const getStatusBadge = (status: BugReportStatus) => {
    switch (status) {
      case "approved":
        return {
          badge: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20",
          icon: CheckCircle2,
          text: "Approved",
        };
      case "rejected":
        return {
          badge: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20",
          icon: XCircle,
          text: "Rejected",
        };
      case "fixed":
        return {
          badge: "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/20",
          icon: CheckCircle2,
          text: "Fixed",
        };
      default:
        return {
          badge: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20",
          icon: Clock,
          text: "Draft (Review Required)",
        };
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Defect Tracking & Human Review Gate
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Review, edit, and approve AI-generated bug tickets. Approving automatically synthesizes regression tests.
          </p>
        </div>

        <button
          onClick={loadData}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${loading ? "animate-spin text-accent" : ""}`}
          />
          <span>Refresh</span>
        </button>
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

      {/* ── Filter Tabs & Search Bar ─────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3 text-xs">
        <div className="flex items-center gap-1.5 overflow-x-auto">
          {[
            { id: "all", label: "All Tickets", count: reports.length },
            { id: "draft", label: "Review Required", count: draftCount },
            { id: "approved", label: "Approved", count: approvedCount },
            { id: "fixed", label: "Fixed", count: fixedCount },
            { id: "rejected", label: "Rejected (FP)", count: rejectedCount },
          ].map(({ id, label, count }) => {
            const isSelected = activeTab === id;
            return (
              <button
                key={id}
                onClick={() => setActiveTab(id)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors cursor-pointer flex items-center gap-1.5 ${
                  isSelected
                    ? "bg-surface border border-border-strong text-text-primary shadow-xs font-semibold"
                    : "text-text-muted hover:text-text-secondary hover:bg-surface-elevated border border-transparent"
                }`}
              >
                <span>{label}</span>
                <span className="font-mono text-[10px] text-text-muted">({count})</span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="absolute left-2.5 top-2 w-3.5 h-3.5 text-text-muted" />
          <input
            type="text"
            placeholder="Search tickets..."
            value={searchFilter}
            onChange={(e) => setSearchFilter(e.target.value)}
            className="w-full pl-8 pr-3 py-1.5 text-xs rounded-md bg-surface border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong"
          />
        </div>
      </div>

      {loading && reports.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface">
          <RefreshCw className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
          <p className="text-xs text-text-secondary">Loading bug reports...</p>
        </div>
      ) : reports.length === 0 ? (
        <div className="text-center py-16 rounded-xl border border-border bg-surface p-6 space-y-3">
          <Bug className="w-10 h-10 text-text-muted mx-auto opacity-50" />
          <h3 className="text-sm font-semibold text-text-primary">
            No Bug Reports Recorded
          </h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            When investigations conclude with verified root causes, click "Draft Bug Report" to populate the review queue.
          </p>
          <button
            onClick={() => navigate("/investigations")}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium cursor-pointer"
          >
            <span>Go to Investigations</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      ) : (
        /* ── Split Issue Tracker ─────────────────────────────── */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* ── Left Column: Tickets List (4 cols) ──────────── */}
          <div className="lg:col-span-4 rounded-xl border border-border bg-surface overflow-hidden shadow-xs flex flex-col">
            <div className="p-3 border-b border-border bg-surface-elevated/40 flex items-center justify-between text-xs font-semibold text-text-primary">
              <span>Defect Queue</span>
              <span className="font-mono text-[11px] text-text-muted">
                {filteredReports.length} tickets
              </span>
            </div>

            <div className="divide-y divide-border max-h-[720px] overflow-y-auto">
              {filteredReports.map((b) => {
                const isSelected = b.id === selectedBugId;
                const statusMeta = getStatusBadge(b.status);
                const StatusIcon = statusMeta.icon;

                return (
                  <button
                    key={b.id}
                    onClick={() => {
                      setIsEditing(false);
                      setSelectedBugId(b.id);
                      setSearchParams({ id: b.id });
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
                          className={`px-1.5 py-0.2 rounded text-[10px] font-mono uppercase border ${getSeverityBadge(
                            b.severity
                          )}`}
                        >
                          {b.severity}
                        </span>
                        <span className="font-mono text-[10px] text-text-muted">
                          #{b.id.slice(0, 6)}
                        </span>
                      </div>

                      <span
                        className={`inline-flex items-center gap-1 px-1.5 py-0.2 rounded text-[10px] font-mono border ${statusMeta.badge}`}
                      >
                        <StatusIcon className="w-2.5 h-2.5" />
                        {b.status}
                      </span>
                    </div>

                    <h4 className="text-xs font-medium text-text-primary line-clamp-2 leading-snug">
                      {b.title}
                    </h4>

                    <div className="flex items-center justify-between text-[10px] text-text-muted font-mono">
                      <span>{b.suggested_owner || "Unassigned"}</span>
                      <span>
                        {b.created_at
                          ? new Date(b.created_at).toLocaleDateString()
                          : ""}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* ── Right Column: Selected Ticket Details (8 cols) ── */}
          {selectedReport ? (
            <div className="lg:col-span-8 space-y-4">
              {(() => {
                const statusMeta = getStatusBadge(selectedReport.status);
                const StatusIcon = statusMeta.icon;

                return (
                  <div className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-5">
                    {/* Header Strip & Actions */}
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 border-b border-border pb-4">
                      <div className="space-y-1.5 min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-medium border ${statusMeta.badge}`}
                          >
                            <StatusIcon className="w-3 h-3" />
                            {statusMeta.text}
                          </span>

                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase border ${getSeverityBadge(
                              selectedReport.severity
                            )}`}
                          >
                            Severity: {selectedReport.severity}
                          </span>

                          <span className="text-[11px] font-mono text-text-muted">
                            Ticket #{selectedReport.id.slice(0, 8)}
                          </span>
                        </div>

                        {isEditing ? (
                          <div className="space-y-2 pt-2">
                            <input
                              type="text"
                              value={editTitle}
                              onChange={(e) => setEditTitle(e.target.value)}
                              className="w-full px-3 py-1.5 text-sm font-semibold rounded bg-surface-elevated border border-border text-text-primary"
                            />
                            <div className="flex items-center gap-2">
                              <span className="text-[11px] text-text-muted font-mono">Severity:</span>
                              <select
                                value={editSeverity}
                                onChange={(e) => setEditSeverity(e.target.value as any)}
                                className="px-2 py-1 text-xs rounded bg-surface-elevated border border-border text-text-primary"
                              >
                                <option value="critical">Critical</option>
                                <option value="high">High</option>
                                <option value="medium">Medium</option>
                                <option value="low">Low</option>
                              </select>
                            </div>
                          </div>
                        ) : (
                          <h2 className="text-base font-semibold text-text-primary leading-tight">
                            {selectedReport.title}
                          </h2>
                        )}

                        <div className="flex flex-wrap items-center gap-3 text-xs text-text-muted font-mono pt-1">
                          <span>Env: {selectedReport.environment || "Staging"}</span>
                          <span>•</span>
                          <span>
                            Owner: <span className="text-text-primary font-medium">{selectedReport.suggested_owner || "Unassigned"}</span> ({selectedReport.owner_source})
                          </span>
                          {selectedReport.approved_by && (
                            <>
                              <span>•</span>
                              <span className="text-emerald-600 dark:text-emerald-400">
                                Approved by {selectedReport.approved_by}
                              </span>
                            </>
                          )}
                        </div>
                      </div>

                      {/* Top Action Buttons */}
                      <div className="flex items-center gap-2 shrink-0">
                        {isEditing ? (
                          <>
                            <button
                              onClick={() => setIsEditing(false)}
                              className="px-2.5 py-1.5 rounded text-xs text-text-secondary hover:text-text-primary cursor-pointer"
                            >
                              Cancel
                            </button>
                            <button
                              onClick={handleSaveEdits}
                              disabled={updating}
                              className="flex items-center gap-1 px-3 py-1.5 rounded bg-accent hover:bg-accent-hover text-white text-xs font-medium cursor-pointer"
                            >
                              <Save className="w-3.5 h-3.5" /> Save
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              onClick={() => startEditingReport(selectedReport)}
                              className="p-1.5 rounded-lg border border-border text-text-muted hover:text-text-primary hover:bg-surface-elevated transition-colors cursor-pointer"
                              title="Edit ticket"
                              aria-label="Edit bug report"
                            >
                              <Edit3 className="w-3.5 h-3.5" />
                            </button>

                            {selectedReport.status === "draft" && (
                              <>
                                <button
                                  onClick={() => setShowApprovalModal(true)}
                                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer shadow-xs"
                                >
                                  <UserCheck className="w-3.5 h-3.5" />
                                  <span>Approve Ticket</span>
                                </button>
                                <button
                                  onClick={handleReject}
                                  className="px-2.5 py-1.5 rounded-lg border border-border hover:bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs font-medium transition-colors cursor-pointer"
                                >
                                  Reject
                                </button>
                              </>
                            )}

                            {selectedReport.status === "approved" && (
                              <div className="flex items-center gap-2">
                                <button
                                  onClick={handleMarkFixed}
                                  disabled={updating}
                                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-500 text-white text-xs font-medium transition-colors cursor-pointer shadow-xs disabled:opacity-60"
                                >
                                  <CheckCircle2 className="w-3.5 h-3.5" />
                                  <span>Mark Fixed &amp; Gen Regression</span>
                                </button>
                                <button
                                  onClick={handleRevertToDraft}
                                  className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-border hover:bg-surface-elevated text-text-muted hover:text-text-primary text-xs font-medium transition-colors cursor-pointer"
                                  title="Revert status to draft"
                                >
                                  <RotateCcw className="w-3 h-3" />
                                  <span>Revert</span>
                                </button>
                              </div>
                            )}

                            {selectedReport.status === "fixed" && (
                              <Link
                                to="/regression"
                                className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-purple-500/10 hover:bg-purple-500/20 border border-purple-500/30 text-xs font-medium text-purple-600 dark:text-purple-400 transition-colors"
                              >
                                <ShieldCheck className="w-3.5 h-3.5" />
                                <span>View Regression Test</span>
                              </Link>
                            )}

                            {selectedReport.status === "rejected" && (
                              <button
                                onClick={handleRevertToDraft}
                                className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-border hover:bg-surface-elevated text-text-muted hover:text-text-primary text-xs font-medium transition-colors cursor-pointer"
                              >
                                <RotateCcw className="w-3 h-3" />
                                <span>Reopen Ticket</span>
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </div>

                    {/* Root Cause Section */}
                    {selectedReport.root_cause && (
                      <div className="space-y-1">
                        <span className="text-[10px] font-mono text-text-muted uppercase font-medium">
                          Root Cause Hypothesis
                        </span>
                        <div className="p-3 rounded-lg bg-surface-elevated border border-border text-xs text-text-secondary font-mono leading-relaxed">
                          {selectedReport.root_cause}
                        </div>
                      </div>
                    )}

                    {/* Expected vs Actual Behaviors */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                      <div className="space-y-1">
                        <span className="text-[10px] font-mono text-text-muted uppercase font-medium">
                          Expected Behavior
                        </span>
                        {isEditing ? (
                          <textarea
                            rows={3}
                            value={editExpected}
                            onChange={(e) => setEditExpected(e.target.value)}
                            className="w-full p-2.5 text-xs rounded bg-surface-elevated border border-border text-text-primary"
                          />
                        ) : (
                          <div className="p-3 rounded-lg bg-surface-elevated border border-border text-text-secondary leading-relaxed min-h-[70px]">
                            {selectedReport.expected_behavior || "Not specified"}
                          </div>
                        )}
                      </div>

                      <div className="space-y-1">
                        <span className="text-[10px] font-mono text-text-muted uppercase font-medium">
                          Actual Behavior
                        </span>
                        {isEditing ? (
                          <textarea
                            rows={3}
                            value={editActual}
                            onChange={(e) => setEditActual(e.target.value)}
                            className="w-full p-2.5 text-xs rounded bg-surface-elevated border border-border text-text-primary"
                          />
                        ) : (
                          <div className="p-3 rounded-lg bg-surface-elevated border border-border text-text-secondary leading-relaxed min-h-[70px]">
                            {selectedReport.actual_behavior || "Not specified"}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Steps to Reproduce */}
                    <div className="space-y-1.5">
                      <span className="text-[10px] font-mono text-text-muted uppercase font-medium">
                        Reproduction Steps
                      </span>
                      {isEditing ? (
                        <textarea
                          rows={4}
                          value={editSteps}
                          onChange={(e) => setEditSteps(e.target.value)}
                          className="w-full p-2.5 text-xs font-mono rounded bg-surface-elevated border border-border text-text-primary"
                        />
                      ) : (
                        <div className="rounded-lg border border-border bg-surface-elevated overflow-hidden divide-y divide-border">
                          {selectedReport.steps_to_reproduce && selectedReport.steps_to_reproduce.length > 0 ? (
                            selectedReport.steps_to_reproduce.map((st: any, idx: number) => {
                              const stepText = typeof st === "string" ? st : st.action || JSON.stringify(st);
                              return (
                                <div
                                  key={idx}
                                  className="px-3 py-2 text-xs flex items-start gap-2.5"
                                >
                                  <span className="font-mono text-text-muted text-[11px] pt-0.5">
                                    {idx + 1}.
                                  </span>
                                  <span className="text-text-primary flex-1">
                                    {stepText}
                                  </span>
                                </div>
                              );
                            })
                          ) : (
                            <div className="p-3 text-xs text-text-muted">
                              No sequential steps documented.
                            </div>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Attached Evidence Artifacts */}
                    {selectedReport.evidence && selectedReport.evidence.length > 0 && (
                      <div className="space-y-1.5 pt-2 border-t border-border">
                        <span className="text-[10px] font-mono text-text-muted uppercase font-medium">
                          Attached Evidence ({selectedReport.evidence.length})
                        </span>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          {selectedReport.evidence.map((ev: any, idx: number) => (
                            <div
                              key={idx}
                              className="p-2.5 rounded-lg border border-border bg-surface-elevated text-xs font-mono text-text-secondary flex items-start gap-2"
                            >
                              <Camera className="w-3.5 h-3.5 text-accent shrink-0 mt-0.5" />
                              <div className="min-w-0">
                                <span className="font-semibold text-text-primary block text-[11px] truncate">
                                  {ev.type || "Evidence Artifact"}
                                </span>
                                <span className="text-[10px] text-text-muted truncate block">
                                  {ev.summary || ev.url || JSON.stringify(ev)}
                                </span>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}
            </div>
          ) : null}
        </div>
      )}

      {/* ── Approval Modal (Human Gate) ───────────────────────── */}
      {showApprovalModal && selectedReport && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Approve Defect Ticket ${selectedReport.id.slice(0, 8)}`}
        >
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setShowApprovalModal(false)}
          />
          <div className="relative w-full max-w-md bg-surface rounded-xl border border-border-strong p-5 shadow-2xl z-10 space-y-4">
            <div className="flex items-start justify-between border-b border-border pb-3">
              <div className="space-y-0.5">
                <span className="text-[10px] font-mono text-text-muted uppercase">
                  Human Gate Verification
                </span>
                <h3 className="text-sm font-semibold text-text-primary">
                  Approve Defect Ticket #{selectedReport.id.slice(0, 8)}
                </h3>
              </div>
              <button
                onClick={() => setShowApprovalModal(false)}
                aria-label="Close approval modal"
                className="p-1 rounded text-text-muted hover:text-text-primary cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-text-secondary">
              Approving confirms this defect report for developer triage. Once the bug is resolved, mark it as Fixed to auto-generate a permanent regression test.
            </p>

            <div>
              <label
                htmlFor="approver-name-input"
                className="block text-xs font-medium text-text-secondary mb-1"
              >
                Reviewer Signature / Engineer Name
              </label>
              <input
                id="approver-name-input"
                type="text"
                value={approverName}
                onChange={(e) => setApproverName(e.target.value)}
                placeholder="e.g. Lead QA Engineer"
                className="w-full px-3 py-1.5 text-xs rounded bg-surface-elevated border border-border text-text-primary focus:outline-none focus:border-border-strong"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
              <button
                onClick={() => setShowApprovalModal(false)}
                className="px-3 py-1.5 rounded text-xs text-text-secondary hover:text-text-primary cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={handleApprove}
                disabled={updating}
                className="px-3.5 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer"
              >
                Confirm Approval
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
