import React, { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import {
  ClipboardList,
  Sparkles,
  Send,
  Loader2,
  AlertCircle,
  CheckCircle2,
  XCircle,
  HelpCircle,
  RefreshCw,
  FlaskConical,
  Play,
  ShieldCheck,
  Globe,
  Database,
} from "lucide-react";
import { api, ApiError, DEFAULT_TARGET_URL, type TestRun } from "../api/client";
import { ScenarioReviewModal } from "../components/ScenarioReviewModal";

export default function Requirements() {
  const navigate = useNavigate();
  const [testRuns, setTestRuns] = useState<TestRun[]>([]);
  const [loadingRuns, setLoadingRuns] = useState<boolean>(true);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [requirementText, setRequirementText] = useState<string>("");
  const [targetUrl, setTargetUrl] = useState<string>(DEFAULT_TARGET_URL);
  const [authAdminKey, setAuthAdminKey] = useState<string>("");
  const [retryingRunId, setRetryingRunId] = useState<string | null>(null);
  const [ragEnabled, setRagEnabled] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [activeReviewRun, setActiveReviewRun] = useState<TestRun | null>(null);
  const [clarifyInputs, setClarifyInputs] = useState<Record<string, Record<number, string>>>({});
  const [clarifyingRunId, setClarifyingRunId] = useState<string | null>(null);
  const [pendingAuthOrigin, setPendingAuthOrigin] = useState<string | null>(null);
  const [pendingRetryPayload, setPendingRetryPayload] = useState<{
    requirement: string;
    targetUrl?: string;
    ragEnabled: boolean;
  } | null>(null);
  const [authorizingOrigin, setAuthorizingOrigin] = useState<boolean>(false);

  const fetchTestRuns = useCallback(async () => {
    try {
      setLoadingRuns(true);
      setError(null);
      const data = await api.getTestRuns();
      setTestRuns(data);
    } catch (err: any) {
      setError(err?.message || "Failed to load test runs");
    } finally {
      setLoadingRuns(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .getTestRuns()
      .then((data) => {
        if (!cancelled) {
          setTestRuns(data);
          setError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) setError(err?.message || "Failed to load test runs");
      })
      .finally(() => {
        if (!cancelled) setLoadingRuns(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSubmitClarification = async (run: TestRun) => {
    const runAnswers = clarifyInputs[run.id] || {};
    const answersList = (run.clarifying_questions || []).map(
      (_, idx) => (runAnswers[idx] || "").trim()
    );
    if (answersList.every((a) => !a)) {
      setError("Please provide an answer to at least one clarifying question.");
      return;
    }
    try {
      setClarifyingRunId(run.id);
      setError(null);
      const updated = await api.clarifyTestRun(run.id, answersList, undefined, ragEnabled);
      await fetchTestRuns();
      if (updated.status === "scenarios_ready" || updated.scenario_count > 0) {
        setActiveReviewRun(updated);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to submit clarification");
    } finally {
      setClarifyingRunId(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!requirementText.trim()) return;

    try {
      setSubmitting(true);
      setError(null);
      setPendingAuthOrigin(null);
      setPendingRetryPayload(null);
      const reqVal = requirementText.trim();
      const urlVal = targetUrl.trim() || undefined;
      const created = await api.createTestRun(reqVal, urlVal, ragEnabled);

      await fetchTestRuns();
      setRequirementText("");

      if (created.status === "scenarios_ready" || created.scenario_count > 0) {
        setActiveReviewRun(created);
      }
    } catch (err: any) {
      if (
        err instanceof ApiError &&
        err.code === "environment_not_allowed" &&
        err.details?.can_authorize &&
        err.details?.origin
      ) {
        setPendingAuthOrigin(err.details.origin);
        setPendingRetryPayload({
          requirement: requirementText.trim(),
          targetUrl: targetUrl.trim() || undefined,
          ragEnabled,
        });
      }
      setError(err?.message || "Failed to submit requirement");
    } finally {
      setSubmitting(false);
    }
  };

  const handleAuthorizeAndRetry = async () => {
    if (!pendingAuthOrigin || !pendingRetryPayload) return;
    try {
      setAuthorizingOrigin(true);
      setError(null);
      await api.addEnvironment(authAdminKey, pendingAuthOrigin, "Authorized from Requirements");
      const created = await api.createTestRun(
        pendingRetryPayload.requirement,
        pendingRetryPayload.targetUrl,
        pendingRetryPayload.ragEnabled
      );
      setPendingAuthOrigin(null);
      setPendingRetryPayload(null);
      setRequirementText("");
      await fetchTestRuns();
      if (created.status === "scenarios_ready" || created.scenario_count > 0) {
        setActiveReviewRun(created);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to authorize environment");
    } finally {
      setAuthorizingOrigin(false);
    }
  };

  // Example requirement texts only; they fill the editor and keep the chosen target.
  const sampleRequirements = [
    {
      label: "Authentication & Lockout",
      text: "Users log in with username and password; wrong credentials show an error message, and an account is locked after repeated failed attempts.",
    },
    {
      label: "Ambiguous Password Reset",
      text: "Users should be able to reset their password easily without friction.",
    },
    {
      label: "Form Input Validation",
      text: "The registration form validates username length, email format, age range and password strength, and shows a message per invalid field.",
    },
  ];

  const handleRetryAnalysis = async (runId: string) => {
    try {
      setRetryingRunId(runId);
      setError(null);
      await api.retryTestRun(runId);
      await fetchTestRuns();
    } catch (err: any) {
      setError(err?.message || "Retry failed");
    } finally {
      setRetryingRunId(null);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case "completed":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
            <CheckCircle2 className="w-3 h-3" />
            Passed
          </span>
        );
      case "completed_with_failures":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20">
            <XCircle className="w-3 h-3" />
            Failures Detected
          </span>
        );
      case "running":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
            <Loader2 className="w-3 h-3 animate-spin" />
            Executing Tests
          </span>
        );
      case "ready_to_execute":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-cyan-500/10 text-cyan-600 dark:text-cyan-400 border border-cyan-500/20">
            <FlaskConical className="w-3 h-3" />
            Ready for Execution
          </span>
        );
      case "generating":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-accent/10 text-accent border border-accent/20">
            <Loader2 className="w-3 h-3 animate-spin" />
            Synthesizing Code
          </span>
        );
      case "scenarios_ready":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-accent/10 text-accent border border-accent/20">
            <Sparkles className="w-3 h-3" />
            Scenarios Ready for Review
          </span>
        );
      case "needs_human":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20">
            <AlertCircle className="w-3 h-3" />
            Needs Human Attention
          </span>
        );
      case "needs_clarification":
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
            <HelpCircle className="w-3 h-3" />
            Ambiguity Gate
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium bg-surface-elevated text-text-muted border border-border capitalize">
            {status}
          </span>
        );
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Requirements Ingestion
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Ingest natural-language specifications, resolve ambiguity gates, and review generated test scenarios.
          </p>
        </div>

        <button
          onClick={fetchTestRuns}
          disabled={loadingRuns}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw
            className={`w-3.5 h-3.5 ${loadingRuns ? "animate-spin text-accent" : ""}`}
          />
          <span>Refresh</span>
        </button>
      </div>

      {/* ── Ingestion Workspace (Unified Authoring Surface) ─── */}
      <div className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <ClipboardList className="w-4 h-4 text-text-primary" />
            <h2 className="text-sm font-semibold text-text-primary">
              Specification Input
            </h2>
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs text-text-secondary cursor-pointer select-none">
              <input
                type="checkbox"
                checked={ragEnabled}
                onChange={(e) => setRagEnabled(e.target.checked)}
                className="rounded border-border text-accent focus:ring-accent"
              />
              <span className="flex items-center gap-1">
                <Database className="w-3 h-3 text-text-muted" />
                Knowledge Grounding (RAG)
              </span>
            </label>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 flex items-center gap-1">
              <ShieldCheck className="w-3 h-3" />
              Allow-list Enforced
            </span>
          </div>
        </div>

        {/* Quick Sample Specification Presets */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-text-muted text-[11px]">Presets:</span>
          {sampleRequirements.map((s, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => setRequirementText(s.text)}
              className="px-2.5 py-1 rounded-md bg-surface-elevated border border-border hover:border-border-strong text-text-secondary hover:text-text-primary transition-colors cursor-pointer text-xs"
            >
              {s.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-text-secondary mb-1">
              Natural Language Acceptance Criteria & Behavior
            </label>
            <textarea
              id="requirement-input"
              rows={3}
              value={requirementText}
              onChange={(e) => setRequirementText(e.target.value)}
              placeholder="e.g. User should be able to log in with valid credentials, see error messages for invalid credentials, and lock out after 5 attempts..."
              className="w-full px-3.5 py-2.5 text-xs rounded-lg bg-surface-elevated border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong transition-colors resize-y font-sans leading-relaxed"
              required
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
            <div className="md:col-span-8">
              <label className="block text-xs font-medium text-text-secondary mb-1">
                Target Staging Environment (URL)
              </label>
              <div className="relative">
                <Globe className="absolute left-3 top-2.5 w-3.5 h-3.5 text-text-muted" />
                <input
                  id="target-url-input"
                  type="url"
                  value={targetUrl}
                  onChange={(e) => setTargetUrl(e.target.value)}
                  placeholder="http://localhost:8080/login (allow-listed staging URL)"
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-lg bg-surface-elevated border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong transition-colors font-mono"
                  required
                />
              </div>
            </div>

            <div className="md:col-span-4">
              <button
                id="submit-requirement-btn"
                type="submit"
                disabled={submitting || !requirementText.trim()}
                className={`w-full py-2 px-4 rounded-lg text-xs font-medium flex items-center justify-center gap-2 transition-all cursor-pointer ${
                  submitting || !requirementText.trim()
                    ? "bg-surface-elevated border border-border text-text-muted cursor-not-allowed"
                    : "bg-accent hover:bg-accent-hover text-white shadow-xs"
                }`}
              >
                {submitting ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Analyzing Pipeline...</span>
                  </>
                ) : (
                  <>
                    <Send className="w-3.5 h-3.5" />
                    <span>Analyze & Generate Scenarios</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>

        {error && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-xs text-rose-600 dark:text-rose-400 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
            {pendingAuthOrigin && (
              <input
                type="password"
                autoComplete="off"
                value={authAdminKey}
                onChange={(e) => setAuthAdminKey(e.target.value)}
                placeholder="Admin key"
                aria-label="Admin key"
                className="w-28 px-2 py-1 rounded border border-border bg-surface text-[11px] font-mono text-text-primary"
              />
            )}
            {pendingAuthOrigin && (
              <button
                type="button"
                onClick={handleAuthorizeAndRetry}
                disabled={authorizingOrigin || !authAdminKey.trim()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer shrink-0 disabled:opacity-60"
                title="Confirm you have legal permission and this is not production"
              >
                {authorizingOrigin ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Authorizing...</span>
                  </>
                ) : (
                  <>
                    <ShieldCheck className="w-3.5 h-3.5" />
                    <span>Authorize {pendingAuthOrigin} for Testing</span>
                  </>
                )}
              </button>
            )}
          </div>
        )}
      </div>

      {/* ── Test Runs & Generated Scenarios Table ────────────── */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-text-primary">
              Test Runs & Generated Scenarios
            </h2>
            <span className="text-xs font-mono text-text-muted">
              ({testRuns.length})
            </span>
          </div>
          <span className="text-[11px] text-text-muted font-mono">
            Newest first · Real-time pipeline state
          </span>
        </div>

        {loadingRuns && testRuns.length === 0 ? (
          <div className="text-center py-12 rounded-xl border border-border bg-surface">
            <Loader2 className="w-6 h-6 animate-spin text-accent mx-auto mb-2" />
            <p className="text-xs text-text-secondary">Loading test runs...</p>
          </div>
        ) : testRuns.length === 0 ? (
          <div className="text-center py-12 rounded-xl border border-border bg-surface p-6 space-y-2">
            <ClipboardList className="w-8 h-8 text-text-muted mx-auto opacity-60" />
            <h3 className="text-sm font-semibold text-text-primary">
              No Requirements Ingested Yet
            </h3>
            <p className="text-xs text-text-muted max-w-sm mx-auto">
              Submit a natural language specification above to generate structured test scenarios and automated execution scripts.
            </p>
          </div>
        ) : (
          <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border bg-surface-elevated text-text-muted uppercase tracking-wider text-[10px] font-mono">
                    <th className="px-4 py-2.5 font-medium">Requirement & Target</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium text-center">Scenarios</th>
                    <th className="px-4 py-2.5 font-medium text-center">Results</th>
                    <th className="px-4 py-2.5 font-medium">Timestamp</th>
                    <th className="px-4 py-2.5 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {testRuns.map((run) => {
                    const hasClarification =
                      run.clarifying_questions && run.clarifying_questions.length > 0;

                    return (
                      <React.Fragment key={run.id}>
                        <tr className="hover:bg-surface-hover/50 transition-colors">
                          <td className="px-4 py-3 max-w-md">
                            <div className="font-medium text-text-primary line-clamp-2">
                              {run.requirement || run.requirement_text}
                            </div>
                            <div className="text-[11px] font-mono text-text-muted truncate mt-0.5">
                              {run.target_url || "Default environment"}
                            </div>
                          </td>

                          <td className="px-4 py-3 max-w-xs">
                            {getStatusBadge(run.status)}
                            {run.escalation_reason && (
                              <div className="mt-1 text-[10px] text-rose-600 dark:text-rose-400 line-clamp-3" title={run.escalation_reason}>
                                {run.escalation_reason}
                              </div>
                            )}
                            {run.generation_errors && run.generation_errors.length > 0 && (
                              <div className="mt-1 text-[10px] text-amber-600 dark:text-amber-400" title={run.generation_errors.map((g) => `${g.title}: ${g.error}`).join("\n")}>
                                {run.generation_errors.length} scenario(s) not automated
                              </div>
                            )}
                            {run.status === "needs_human" && run.scenario_count === 0 && (
                              <button
                                onClick={() => handleRetryAnalysis(run.id)}
                                disabled={retryingRunId === run.id}
                                className="mt-1 text-[10px] underline text-text-secondary hover:text-text-primary cursor-pointer disabled:opacity-60"
                              >
                                {retryingRunId === run.id ? "Retrying…" : "Retry analysis"}
                              </button>
                            )}
                            {run.analysis_meta?.llm && (
                              <div className="mt-1 text-[10px] font-mono text-text-muted">
                                {run.analysis_meta.llm}
                                {run.analysis_meta.rag_sources && run.analysis_meta.rag_sources.length > 0
                                  ? ` · ${run.analysis_meta.rag_sources.length} KB doc(s)`
                                  : ""}
                              </div>
                            )}
                          </td>

                          <td className="px-4 py-3 whitespace-nowrap text-center font-mono font-medium text-text-primary">
                            {run.scenario_count}
                          </td>

                          <td className="px-4 py-3 whitespace-nowrap text-center font-mono">
                            <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                              {run.pass_count}P
                            </span>
                            <span className="text-text-muted mx-1">/</span>
                            <span className="text-rose-600 dark:text-rose-400 font-medium">
                              {run.fail_count}F
                            </span>
                          </td>

                          <td className="px-4 py-3 whitespace-nowrap text-text-muted font-mono text-[11px]">
                            {run.created_at
                              ? new Date(run.created_at).toLocaleDateString(undefined, {
                                  month: "short",
                                  day: "numeric",
                                  hour: "2-digit",
                                  minute: "2-digit",
                                })
                              : "Recently"}
                          </td>

                          <td className="px-4 py-3 whitespace-nowrap text-right">
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                onClick={() => setActiveReviewRun(run)}
                                className="px-2.5 py-1 rounded-md bg-surface-elevated hover:bg-surface-hover border border-border text-text-primary text-[11px] font-medium transition-colors cursor-pointer"
                              >
                                Review ({run.scenario_count})
                              </button>
                              <button
                                onClick={() => navigate(`/test-cases?runId=${run.id}`)}
                                title="View Test Cases"
                                className="p-1 rounded-md text-text-muted hover:text-text-primary hover:bg-surface-hover transition-colors cursor-pointer"
                              >
                                <FlaskConical className="w-3.5 h-3.5" />
                              </button>
                              <button
                                onClick={() => navigate(`/executions?runId=${run.id}`)}
                                title="View Executions"
                                className="p-1 rounded-md text-text-muted hover:text-text-primary hover:bg-surface-hover transition-colors cursor-pointer"
                              >
                                <Play className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>

                        {/* Inline Clarifying Questions (Ambiguity Gate) */}
                        {hasClarification && (
                          <tr className="bg-amber-500/5 border-b border-border">
                            <td colSpan={6} className="px-4 py-3">
                              <div className="flex items-start gap-2.5 text-xs text-amber-700 dark:text-amber-300">
                                <HelpCircle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
                                <div className="flex-1 space-y-2.5">
                                  <span className="font-semibold block">
                                    Ambiguity Gate Triggered — Provide Clarifications to Resume:
                                  </span>
                                  <div className="space-y-2 text-text-secondary">
                                    {run.clarifying_questions.map((cq, i) => (
                                      <div key={i} className="space-y-1">
                                        <label
                                          htmlFor={`clarify-${run.id}-${i}`}
                                          className="block font-medium text-text-primary"
                                        >
                                          {cq.question}
                                          {cq.context && (
                                            <span className="text-text-muted ml-1.5 italic font-mono text-[11px] font-normal">
                                              ({cq.context})
                                            </span>
                                          )}
                                        </label>
                                        <input
                                          id={`clarify-${run.id}-${i}`}
                                          type="text"
                                          value={clarifyInputs[run.id]?.[i] || ""}
                                          onChange={(e) =>
                                            setClarifyInputs((prev) => ({
                                              ...prev,
                                              [run.id]: {
                                                ...(prev[run.id] || {}),
                                                [i]: e.target.value,
                                              },
                                            }))
                                          }
                                          placeholder="Specify acceptance criteria or expected behavior..."
                                          className="w-full px-3 py-1.5 text-xs rounded-md bg-surface border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong"
                                        />
                                      </div>
                                    ))}
                                  </div>
                                  <button
                                    type="button"
                                    onClick={() => handleSubmitClarification(run)}
                                    disabled={clarifyingRunId === run.id}
                                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium transition-colors cursor-pointer disabled:opacity-60"
                                  >
                                    {clarifyingRunId === run.id ? (
                                      <>
                                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                        <span>Generating Scenarios...</span>
                                      </>
                                    ) : (
                                      <>
                                        <Sparkles className="w-3.5 h-3.5" />
                                        <span>Submit Clarification & Generate Scenarios</span>
                                      </>
                                    )}
                                  </button>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* ── Scenario Review Modal (FR3 Gate) ────────────────── */}
      {activeReviewRun && (
        <ScenarioReviewModal
          testRun={activeReviewRun}
          isOpen={!!activeReviewRun}
          onClose={() => setActiveReviewRun(null)}
          onUpdateTestRun={fetchTestRuns}
        />
      )}
    </div>
  );
}
