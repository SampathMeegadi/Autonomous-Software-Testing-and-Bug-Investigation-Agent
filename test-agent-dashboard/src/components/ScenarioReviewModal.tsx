import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  X,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Edit3,
  Save,
  Plus,
  Trash2,
  Check,
  ShieldAlert,
  Loader2,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Eye,
  MonitorPlay,
} from "lucide-react";
import {
  api,
  pollUntil,
  type Scenario,
  type TestRun,
  DEFAULT_TARGET_URL,
} from "../api/client";
import { useNavigate } from "react-router-dom";

interface ScenarioReviewModalProps {
  testRun: TestRun;
  isOpen: boolean;
  onClose: () => void;
  onUpdateTestRun?: () => void;
}

export const ScenarioReviewModal: React.FC<ScenarioReviewModalProps> = ({
  testRun,
  isOpen,
  onClose,
  onUpdateTestRun,
}) => {
  const navigate = useNavigate();
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [editingScenarioId, setEditingScenarioId] = useState<string | null>(null);
  const [editFormData, setEditFormData] = useState<Partial<Scenario>>({});
  const [expandedScenarios, setExpandedScenarios] = useState<Record<string, boolean>>({});
  const [generating, setGenerating] = useState<boolean>(false);
  const [generationSuccess, setGenerationSuccess] = useState<string | null>(null);
  const [liveScenarioId, setLiveScenarioId] = useState<string | null>(null);
  const [startingLive, setStartingLive] = useState<boolean>(false);
  const generationAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      generationAbortRef.current?.abort();
    };
  }, [isOpen]);

  const loadScenarios = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await api.getScenarios(testRun.id);
      setScenarios(data);
      // Auto-expand first 2 scenarios
      const initialExpanded: Record<string, boolean> = {};
      data.slice(0, 2).forEach((s) => {
        initialExpanded[s.id] = true;
      });
      setExpandedScenarios(initialExpanded);
    } catch (err: any) {
      setError(err?.message || "Failed to load scenarios");
    } finally {
      setLoading(false);
    }
  }, [testRun.id]);

  useEffect(() => {
    if (!isOpen || !testRun?.id) return;
    let cancelled = false;
    api
      .getScenarios(testRun.id)
      .then((data) => {
        if (cancelled) return;
        setScenarios(data);
        setGenerationSuccess(null);
        setError(null);
        const initialExpanded: Record<string, boolean> = {};
        data.slice(0, 2).forEach((s) => {
          initialExpanded[s.id] = true;
        });
        setExpandedScenarios(initialExpanded);
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load scenarios");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [isOpen, testRun?.id]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const approvedCount = scenarios.filter((s) => s.is_approved).length;
  const isGatePassed = approvedCount > 0;
  const approvedScenarios = scenarios.filter((s) => s.is_approved);
  // The one test that runs live: the user's pick if still approved, else the first approved scenario
  const effectiveLiveId =
    (liveScenarioId && approvedScenarios.some((s) => s.id === liveScenarioId) && liveScenarioId) ||
    approvedScenarios[0]?.id ||
    null;

  const handleApproveAndWatchLive = async () => {
    if (!isGatePassed || !effectiveLiveId || startingLive) return;
    const targetUrl = testRun.target_url || DEFAULT_TARGET_URL;
    if (!targetUrl) {
      setError("This run has no target URL. Create the requirement with an allow-listed target URL.");
      return;
    }
    try {
      setStartingLive(true);
      setError(null);
      await api.approveScenariosBatch(
        testRun.id,
        approvedScenarios.map((s) => s.id),
        { live_scenario_id: effectiveLiveId, auto_run: true, target_url: targetUrl }
      );
      if (onUpdateTestRun) onUpdateTestRun();
      onClose();
      navigate(`/live/${testRun.id}`);
    } catch (err: any) {
      setError(err?.message || "Could not start the live run");
    } finally {
      setStartingLive(false);
    }
  };

  const filteredScenarios = scenarios.filter((s) => {
    if (categoryFilter === "all") return true;
    return s.category === categoryFilter;
  });

  const toggleExpand = (id: string) => {
    setExpandedScenarios((prev) => ({
      ...prev,
      [id]: !prev[id],
    }));
  };

  const handleToggleApproval = async (scenario: Scenario) => {
    try {
      const nextApproved = !scenario.is_approved;
      const updated = await api.updateScenario(testRun.id, scenario.id, {
        is_approved: nextApproved,
      });
      setScenarios((prev) =>
        prev.map((s) => (s.id === scenario.id ? updated : s))
      );
      if (onUpdateTestRun) onUpdateTestRun();
    } catch (err: any) {
      alert(`Error updating scenario: ${err?.message || "Unknown error"}`);
    }
  };

  const handleApproveAll = async () => {
    try {
      const unapprovedIds = scenarios.map((s) => s.id);
      if (unapprovedIds.length === 0) return;
      await api.approveScenariosBatch(testRun.id, unapprovedIds);
      await loadScenarios();
      if (onUpdateTestRun) onUpdateTestRun();
    } catch (err: any) {
      alert(`Batch approval error: ${err?.message || "Unknown error"}`);
    }
  };

  const handleUnapproveAll = async () => {
    try {
      for (const sc of scenarios) {
        if (sc.is_approved) {
          await api.updateScenario(testRun.id, sc.id, { is_approved: false });
        }
      }
      await loadScenarios();
      if (onUpdateTestRun) onUpdateTestRun();
    } catch (err: any) {
      alert(`Error resetting scenarios: ${err?.message || "Unknown error"}`);
    }
  };

  const startEditing = (scenario: Scenario) => {
    setEditingScenarioId(scenario.id);
    setEditFormData({
      title: scenario.title,
      description: scenario.description,
      category: scenario.category,
      priority: scenario.priority,
      preconditions: [...(scenario.preconditions || [])],
      steps: scenario.steps.map((st) => ({ ...st })),
    });
    setExpandedScenarios((prev) => ({ ...prev, [scenario.id]: true }));
  };

  const cancelEditing = () => {
    setEditingScenarioId(null);
    setEditFormData({});
  };

  const saveEditing = async (scenarioId: string) => {
    try {
      const updated = await api.updateScenario(
        testRun.id,
        scenarioId,
        editFormData
      );
      setScenarios((prev) =>
        prev.map((s) => (s.id === scenarioId ? updated : s))
      );
      setEditingScenarioId(null);
      setEditFormData({});
      if (onUpdateTestRun) onUpdateTestRun();
    } catch (err: any) {
      alert(`Failed to save edits: ${err?.message || "Unknown error"}`);
    }
  };

  const handleStepChange = (
    index: number,
    field: "action" | "expected",
    value: string
  ) => {
    if (!editFormData.steps) return;
    const newSteps = [...editFormData.steps];
    newSteps[index] = { ...newSteps[index], [field]: value };
    setEditFormData({ ...editFormData, steps: newSteps });
  };

  const addStep = () => {
    const currentSteps = editFormData.steps || [];
    const nextOrder = currentSteps.length + 1;
    setEditFormData({
      ...editFormData,
      steps: [
        ...currentSteps,
        { order: nextOrder, action: "", expected: "" },
      ],
    });
  };

  const removeStep = (index: number) => {
    if (!editFormData.steps) return;
    const newSteps = editFormData.steps
      .filter((_, i) => i !== index)
      .map((st, i) => ({ ...st, order: i + 1 }));
    setEditFormData({ ...editFormData, steps: newSteps });
  };

  const handleTriggerGeneration = async () => {
    if (!isGatePassed) return;
    generationAbortRef.current?.abort();
    const controller = new AbortController();
    generationAbortRef.current = controller;

    try {
      setGenerating(true);
      setGenerationSuccess(null);
      setError(null);
      const targetUrl = testRun.target_url || DEFAULT_TARGET_URL;
      if (!targetUrl) {
        setError("This run has no target URL. Create the requirement with an allow-listed target URL.");
        return;
      }

      const res = await api.generateTestCases(testRun.id, targetUrl, "pytest");

      if (res.status === "generating") {
        const finalRun = await pollUntil(
          () => api.getTestRun(testRun.id),
          (run) => run.status !== "generating",
          1500,
          300000,
          controller.signal
        );

        if (finalRun.status === "needs_human" || finalRun.status === "generation_failed") {
          const details = (finalRun.generation_errors || [])
            .map((g) => `• ${g.title}: ${g.error}`)
            .join("\n");
          setError(
            `${finalRun.escalation_reason || "Test generation failed."}${details ? "\n" + details : ""}`
          );
          if (onUpdateTestRun) onUpdateTestRun();
          return;
        }

        const cases = await api.getTestCases(testRun.id);
        const skipped = finalRun.generation_errors?.length || 0;
        setGenerationSuccess(
          `Generated ${cases.length} automated test case(s).` +
            (skipped ? ` ${skipped} scenario(s) could not be automated: ${finalRun.generation_errors!.map((g) => g.title).join(", ")}.` : "")
        );
      } else {
        setGenerationSuccess(
          `Generated ${res.generated_count} automated test case(s) successfully.`
        );
      }
      if (onUpdateTestRun) onUpdateTestRun();
    } catch (err: any) {
      if (err?.code === "aborted") return;
      setError(err?.message || "Failed to generate test automation code");
    } finally {
      if (generationAbortRef.current === controller) {
        generationAbortRef.current = null;
      }
      setGenerating(false);
    }
  };

  const categoryBadgeColors: Record<string, string> = {
    functional: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20",
    negative: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20",
    boundary: "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/20",
    security: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20",
  };

  const priorityBadgeColors: Record<string, string> = {
    critical: "bg-red-500/15 text-red-600 dark:text-red-400 border-red-500/30 font-semibold",
    high: "bg-orange-500/15 text-orange-600 dark:text-orange-400 border-orange-500/30",
    medium: "bg-yellow-500/15 text-yellow-600 dark:text-yellow-400 border-yellow-500/30",
    low: "bg-zinc-500/15 text-zinc-600 dark:text-zinc-400 border-zinc-500/30",
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Scenario Review Gate"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-xs transition-opacity"
        onClick={onClose}
      />

      {/* Modal Dialog */}
      <div className="relative w-full max-w-5xl max-h-[90vh] flex flex-col rounded-xl border border-border-strong bg-surface shadow-2xl overflow-hidden z-10 animate-in fade-in zoom-in-98 duration-150">
        {/* ── Header ─────────────────────────────────────────── */}
        <div className="flex items-start justify-between px-6 py-4 border-b border-border bg-surface-elevated">
          <div className="space-y-1 max-w-3xl">
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-surface border border-border text-text-muted">
                Scenario Review Gate
              </span>
              <span className="text-[11px] font-mono text-text-muted">
                Run ID: {testRun.id.slice(0, 8)}
              </span>
            </div>
            <h2 className="text-base font-semibold text-text-primary line-clamp-1">
              {testRun.requirement || testRun.requirement_text}
            </h2>
            <div className="flex items-center gap-3 text-xs text-text-secondary">
              <span className="font-mono text-[11px] text-text-muted">
                {testRun.target_url || "Default Staging"}
              </span>
              <span>•</span>
              <span className="capitalize">{testRun.status.replace(/_/g, " ")}</span>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-text-muted hover:text-text-primary hover:bg-surface transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* ── Human Gate & Action Bar ─────────────────────────── */}
        <div className="px-6 py-3 border-b border-border bg-surface flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div
              className={`flex items-center justify-center w-7 h-7 rounded-md border ${
                isGatePassed
                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                  : "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20"
              }`}
            >
              {isGatePassed ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <ShieldAlert className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              )}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-text-primary">
                  Approval Gate Status
                </span>
                <span
                  className={`px-1.5 py-0.2 rounded text-[11px] font-mono font-medium ${
                    isGatePassed
                      ? "text-emerald-600 dark:text-emerald-400 bg-emerald-500/10"
                      : "text-amber-600 dark:text-amber-400 bg-amber-500/10"
                  }`}
                >
                  {approvedCount} / {scenarios.length} Approved
                </span>
              </div>
              <p className="text-[11px] text-text-muted">
                {isGatePassed
                  ? "Gate satisfied. Automation generation unlocked for approved scenarios."
                  : "Approve at least 1 scenario to unlock automated code synthesis."}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={handleApproveAll}
              className="px-2.5 py-1.5 rounded-md border border-border bg-surface-elevated hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
            >
              Approve All
            </button>
            <button
              onClick={handleUnapproveAll}
              className="px-2.5 py-1.5 rounded-md border border-border bg-surface-elevated hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
            >
              Reset
            </button>

            <button
              onClick={handleTriggerGeneration}
              disabled={!isGatePassed || generating || startingLive}
              title="Generate tests only; run them later from Executions"
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors border ${
                isGatePassed && !generating && !startingLive
                  ? "border-border bg-surface-elevated hover:bg-surface-hover text-text-primary cursor-pointer"
                  : "bg-surface-elevated text-text-muted border-border cursor-not-allowed opacity-60"
              }`}
            >
              {generating ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Synthesizing Tests...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Generate Only</span>
                </>
              )}
            </button>

            <button
              onClick={handleApproveAndWatchLive}
              disabled={!isGatePassed || generating || startingLive}
              title="Generate and run the approved tests; the one marked 'Watch live' streams into the dashboard"
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                isGatePassed && !generating && !startingLive
                  ? "bg-accent hover:bg-accent-hover text-white cursor-pointer shadow-xs"
                  : "bg-surface-elevated text-text-muted border border-border cursor-not-allowed opacity-60"
              }`}
            >
              {startingLive ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <MonitorPlay className="w-3.5 h-3.5" />
              )}
              <span>Approve, generate &amp; watch live</span>
            </button>
          </div>
        </div>

        {/* Feedback Messages */}
        {generationSuccess && (
          <div className="mx-6 mt-3 p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-between text-xs text-emerald-600 dark:text-emerald-400">
            <div className="flex items-center gap-2 font-medium">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{generationSuccess}</span>
            </div>
            <button
              onClick={() => {
                onClose();
                navigate(`/test-cases?runId=${testRun.id}`);
              }}
              className="flex items-center gap-1 font-semibold text-accent hover:underline cursor-pointer"
            >
              <span>View Generated Tests</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {error && (
          <div className="mx-6 mt-3 p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-xs text-rose-600 dark:text-rose-400 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span className="whitespace-pre-line">{error}</span>
          </div>
        )}

        {/* ── Category Tabs ───────────────────────────────────── */}
        <div className="flex items-center gap-1.5 px-6 py-2 border-b border-border bg-surface-elevated/40 text-xs overflow-x-auto">
          <span className="text-[11px] text-text-muted font-medium mr-1">Filter:</span>
          {(["all", "functional", "negative", "boundary", "security"] as const).map(
            (cat) => {
              const count =
                cat === "all"
                  ? scenarios.length
                  : scenarios.filter((s) => s.category === cat).length;
              const isSelected = categoryFilter === cat;
              return (
                <button
                  key={cat}
                  onClick={() => setCategoryFilter(cat)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors cursor-pointer capitalize flex items-center gap-1.5 ${
                    isSelected
                      ? "bg-surface border border-border-strong text-text-primary shadow-xs font-semibold"
                      : "text-text-muted hover:text-text-secondary hover:bg-surface-elevated border border-transparent"
                  }`}
                >
                  <span>{cat}</span>
                  <span className="font-mono text-[10px] text-text-muted">
                    ({count})
                  </span>
                </button>
              );
            }
          )}
        </div>

        {/* ── Scenario List & Editor ───────────────────────────── */}
        <div className="flex-1 overflow-y-auto p-6 space-y-3">
          {loading ? (
            <div className="text-center py-16">
              <Loader2 className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
              <p className="text-xs text-text-secondary">Loading scenarios...</p>
            </div>
          ) : filteredScenarios.length === 0 ? (
            <div className="text-center py-12 text-xs text-text-muted">
              No scenarios match the selected category filter.
            </div>
          ) : (
            filteredScenarios.map((sc, index) => {
              const isEditing = editingScenarioId === sc.id;
              const isExpanded = !!expandedScenarios[sc.id];

              return (
                <div
                  key={sc.id}
                  className={`rounded-lg border transition-all ${
                    sc.is_approved
                      ? "border-emerald-500/30 bg-surface shadow-xs"
                      : "border-border bg-surface"
                  }`}
                >
                  {/* Scenario Header Row */}
                  <div className="flex items-center justify-between p-3.5 gap-3">
                    <div className="flex items-center gap-3 min-w-0 flex-1">
                      {/* Checkbox for Approval */}
                      <button
                        onClick={() => handleToggleApproval(sc)}
                        className={`flex items-center justify-center w-5 h-5 rounded border transition-colors cursor-pointer shrink-0 ${
                          sc.is_approved
                            ? "bg-emerald-600 border-emerald-600 text-white"
                            : "border-border hover:border-border-strong text-transparent"
                        }`}
                        title={sc.is_approved ? "Approved (Click to Revoke)" : "Click to Approve"}
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>

                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-mono text-[10px] text-text-muted">
                            #{String(index + 1).padStart(2, "0")}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] uppercase font-mono border ${
                              categoryBadgeColors[sc.category] || "border-border"
                            }`}
                          >
                            {sc.category}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] uppercase font-mono border ${
                              priorityBadgeColors[sc.priority] || "border-border"
                            }`}
                          >
                            {sc.priority}
                          </span>
                          <h4 className="text-xs font-semibold text-text-primary truncate">
                            {sc.title}
                          </h4>
                        </div>
                        {sc.description && (
                          <p className="text-[11px] text-text-secondary line-clamp-1 mt-0.5">
                            {sc.description}
                          </p>
                        )}
                      </div>
                    </div>

                    {/* Quick controls */}
                    <div className="flex items-center gap-1.5 shrink-0">
                      {sc.is_approved && (
                        <label
                          className={`relative flex items-center gap-1 px-2 py-0.5 rounded-md border text-[10px] font-medium cursor-pointer transition-colors ${
                            effectiveLiveId === sc.id
                              ? "border-accent/50 bg-accent/10 text-accent"
                              : "border-border text-text-muted hover:text-text-secondary"
                          }`}
                          title="Stream this test's browser live into the dashboard (one per run)"
                        >
                          <input
                            type="radio"
                            name={`watch-live-${testRun.id}`}
                            className="sr-only"
                            checked={effectiveLiveId === sc.id}
                            onChange={() => setLiveScenarioId(sc.id)}
                          />
                          <Eye className="w-3 h-3" />
                          <span>Watch live</span>
                        </label>
                      )}
                      {!isEditing && (
                        <button
                          onClick={() => startEditing(sc)}
                          className="p-1 rounded text-text-muted hover:text-text-primary hover:bg-surface-elevated transition-colors cursor-pointer"
                          title="Edit Scenario"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                      )}
                      <button
                        onClick={() => toggleExpand(sc.id)}
                        className="p-1 rounded text-text-muted hover:text-text-primary hover:bg-surface-elevated transition-colors cursor-pointer"
                        title={isExpanded ? "Collapse" : "Expand"}
                      >
                        {isExpanded ? (
                          <ChevronUp className="w-4 h-4" />
                        ) : (
                          <ChevronDown className="w-4 h-4" />
                        )}
                      </button>
                    </div>
                  </div>

                  {/* Expanded Body / Inline Edit Mode */}
                  {isExpanded && (
                    <div className="px-4 pb-4 pt-1 border-t border-border/60 space-y-3 text-xs bg-surface-elevated/30">
                      {isEditing ? (
                        /* Edit Form */
                        <div className="space-y-3 pt-2">
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                            <div>
                              <label className="block text-[11px] font-medium text-text-secondary mb-1">
                                Title
                              </label>
                              <input
                                type="text"
                                value={editFormData.title || ""}
                                onChange={(e) =>
                                  setEditFormData({
                                    ...editFormData,
                                    title: e.target.value,
                                  })
                                }
                                className="w-full px-2.5 py-1.5 text-xs rounded bg-surface border border-border text-text-primary"
                              />
                            </div>
                            <div className="grid grid-cols-2 gap-2">
                              <div>
                                <label className="block text-[11px] font-medium text-text-secondary mb-1">
                                  Category
                                </label>
                                <select
                                  value={editFormData.category || "functional"}
                                  onChange={(e) =>
                                    setEditFormData({
                                      ...editFormData,
                                      category: e.target.value as any,
                                    })
                                  }
                                  className="w-full px-2 py-1.5 text-xs rounded bg-surface border border-border text-text-primary"
                                >
                                  <option value="functional">Functional</option>
                                  <option value="negative">Negative</option>
                                  <option value="boundary">Boundary</option>
                                  <option value="security">Security</option>
                                </select>
                              </div>
                              <div>
                                <label className="block text-[11px] font-medium text-text-secondary mb-1">
                                  Priority
                                </label>
                                <select
                                  value={editFormData.priority || "medium"}
                                  onChange={(e) =>
                                    setEditFormData({
                                      ...editFormData,
                                      priority: e.target.value as any,
                                    })
                                  }
                                  className="w-full px-2 py-1.5 text-xs rounded bg-surface border border-border text-text-primary"
                                >
                                  <option value="critical">Critical</option>
                                  <option value="high">High</option>
                                  <option value="medium">Medium</option>
                                  <option value="low">Low</option>
                                </select>
                              </div>
                            </div>
                          </div>

                          <div>
                            <label className="block text-[11px] font-medium text-text-secondary mb-1">
                              Description
                            </label>
                            <textarea
                              rows={2}
                              value={editFormData.description || ""}
                              onChange={(e) =>
                                setEditFormData({
                                  ...editFormData,
                                  description: e.target.value,
                                })
                              }
                              className="w-full px-2.5 py-1.5 text-xs rounded bg-surface border border-border text-text-primary resize-y"
                            />
                          </div>

                          {/* Editable Steps */}
                          <div>
                            <div className="flex items-center justify-between mb-1.5">
                              <label className="text-[11px] font-semibold text-text-primary">
                                Execution Steps
                              </label>
                              <button
                                type="button"
                                onClick={addStep}
                                className="flex items-center gap-1 text-[11px] text-accent hover:underline cursor-pointer"
                              >
                                <Plus className="w-3 h-3" /> Add Step
                              </button>
                            </div>
                            <div className="space-y-2">
                              {editFormData.steps?.map((st, sIdx) => (
                                <div
                                  key={sIdx}
                                  className="flex items-center gap-2 p-2 rounded bg-surface border border-border"
                                >
                                  <span className="font-mono text-[10px] text-text-muted w-4">
                                    {sIdx + 1}.
                                  </span>
                                  <input
                                    type="text"
                                    placeholder="Action..."
                                    value={st.action}
                                    onChange={(e) =>
                                      handleStepChange(sIdx, "action", e.target.value)
                                    }
                                    className="flex-1 px-2 py-1 text-xs rounded bg-surface-elevated border border-border text-text-primary"
                                  />
                                  <input
                                    type="text"
                                    placeholder="Expected..."
                                    value={st.expected}
                                    onChange={(e) =>
                                      handleStepChange(sIdx, "expected", e.target.value)
                                    }
                                    className="flex-1 px-2 py-1 text-xs rounded bg-surface-elevated border border-border text-text-primary"
                                  />
                                  <button
                                    type="button"
                                    onClick={() => removeStep(sIdx)}
                                    className="p-1 text-rose-500 hover:text-rose-600 cursor-pointer"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div className="flex items-center justify-end gap-2 pt-2 border-t border-border">
                            <button
                              type="button"
                              onClick={cancelEditing}
                              className="px-2.5 py-1.5 rounded text-xs text-text-secondary hover:text-text-primary cursor-pointer"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => saveEditing(sc.id)}
                              className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-accent hover:bg-accent-hover text-white text-xs font-medium cursor-pointer"
                            >
                              <Save className="w-3.5 h-3.5" /> Save Changes
                            </button>
                          </div>
                        </div>
                      ) : (
                        /* Read-only Detailed Steps & Preconditions */
                        <div className="space-y-2 pt-1">
                          {sc.preconditions && sc.preconditions.length > 0 && (
                            <div>
                              <span className="text-[10px] font-mono text-text-muted uppercase">
                                Preconditions:
                              </span>
                              <ul className="list-disc list-inside mt-0.5 text-text-secondary text-[11px]">
                                {sc.preconditions.map((p, i) => (
                                  <li key={i}>{p}</li>
                                ))}
                              </ul>
                            </div>
                          )}

                          <div>
                            <span className="text-[10px] font-mono text-text-muted uppercase block mb-1">
                              Verification Steps:
                            </span>
                            <div className="rounded border border-border overflow-hidden bg-surface divide-y divide-border">
                              {sc.steps.map((st, i) => (
                                <div
                                  key={i}
                                  className="px-3 py-1.5 flex items-start justify-between gap-4 text-[11px]"
                                >
                                  <div className="flex items-start gap-2">
                                    <span className="font-mono text-text-muted text-[10px] pt-0.5">
                                      {st.order || i + 1}.
                                    </span>
                                    <span className="text-text-primary">
                                      {st.action}
                                    </span>
                                  </div>
                                  <div className="text-text-muted font-mono text-[10px] shrink-0">
                                    Exp: {st.expected}
                                  </div>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
