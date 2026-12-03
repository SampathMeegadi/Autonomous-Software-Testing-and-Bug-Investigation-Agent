import { useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import {
  GitCompare,
  Sparkles,
  AlertCircle,
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  RefreshCw,
  Database,
  Globe,
} from "lucide-react";
import {
  api,
  DEFAULT_TARGET_URL,
  type RAGCompareResponse,
} from "../api/client";
import { LoadingState } from "../components/LoadingState";
import { EmptyState } from "../components/EmptyState";

// Example inputs only — they fill the editor; nothing runs until "Run Comparison" is clicked.
const PRESET_LOGIN = "Users log in with username and password; wrong credentials show an error message.";
const PRESET_SESSION = "Logged-in users can log out, and protected pages redirect anonymous visitors to the login page.";

export default function CompareView() {
  const navigate = useNavigate();

  const [requirement, setRequirement] = useState<string>("");
  const [targetUrl, setTargetUrl] = useState<string>(DEFAULT_TARGET_URL);
  const [loading, setLoading] = useState<boolean>(false);
  const [creatingRun, setCreatingRun] = useState<boolean>(false);
  const [compareData, setCompareData] = useState<RAGCompareResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [expandedScenarios, setExpandedScenarios] = useState<Record<string, boolean>>({});
  const [showRetrievedChunks, setShowRetrievedChunks] = useState<boolean>(false);

  const toggleScenario = (key: string) => {
    setExpandedScenarios((prev) => ({
      ...prev,
      [key]: !prev[key],
    }));
  };

  const runComparison = useCallback(
    async (reqText = requirement) => {
      try {
        setLoading(true);
        setError(null);
        const res = await api.compareRequirement(reqText, targetUrl);
        setCompareData(res);
      } catch (err: any) {
        setError(err?.message || "Comparison failed");
      } finally {
        setLoading(false);
      }
    },
    [requirement, targetUrl]
  );

  const handleCreateTestRun = async (ragEnabled: boolean) => {
    try {
      setCreatingRun(true);
      setError(null);
      const run = await api.createTestRun(requirement, targetUrl, ragEnabled);
      navigate(`/?runId=${run.id}`);
    } catch (err: any) {
      setError(err?.message || "Failed to create test run");
    } finally {
      setCreatingRun(false);
    }
  };

  const getCategoryBadge = (category: string) => {
    switch (category) {
      case "functional":
        return "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20";
      case "negative":
        return "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20";
      case "boundary":
        return "bg-cyan-500/10 text-cyan-600 dark:text-cyan-400 border-cyan-500/20";
      case "security":
        return "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/20";
      default:
        return "bg-surface-elevated text-text-muted border-border";
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            RAG Knowledge Grounding Matrix
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Side-by-side scenario generation matrix: Standard LLM baseline synthesis vs Vector Knowledge Grounding.
          </p>
        </div>

        <button
          onClick={() => runComparison()}
          disabled={loading || !requirement.trim()}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin text-accent" : ""}`} />
          <span>Run Comparison</span>
        </button>
      </div>

      {/* ── Specification Editor Card ────────────────────────── */}
      <div className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-text-primary" />
            <h2 className="text-xs font-semibold text-text-primary uppercase tracking-wide">
              Requirement Under Test
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-text-muted">Presets:</span>
            <button
              onClick={() => setRequirement(PRESET_LOGIN)}
              className="text-[11px] px-2 py-0.5 rounded-md bg-surface-elevated border border-border hover:bg-surface-hover text-text-secondary hover:text-text-primary font-medium cursor-pointer"
            >
              Login Flow
            </button>
            <button
              onClick={() => setRequirement(PRESET_SESSION)}
              className="text-[11px] px-2 py-0.5 rounded-md bg-surface-elevated border border-border hover:bg-surface-hover text-text-secondary hover:text-text-primary font-medium cursor-pointer"
            >
              Session Timeout
            </button>
          </div>
        </div>

        <textarea
          id="compare-requirement-input"
          value={requirement}
          onChange={(e) => setRequirement(e.target.value)}
          rows={3}
          className="w-full px-3.5 py-2 text-xs rounded-lg bg-surface-elevated border border-border text-text-primary focus:outline-none focus:border-border-strong font-sans leading-relaxed"
          placeholder="Enter a natural-language requirement..."
        />

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-border">
          <div className="flex items-center gap-2 text-xs flex-1 max-w-md">
            <Globe className="w-3.5 h-3.5 text-text-muted shrink-0" />
            <input
              type="text"
              value={targetUrl}
              onChange={(e) => setTargetUrl(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-md bg-surface-elevated border border-border text-text-primary font-mono text-[11px] focus:outline-none focus:border-border-strong"
              placeholder="Target URL..."
            />
          </div>

          <button
            id="run-compare-btn"
            onClick={() => runComparison()}
            disabled={loading || !requirement.trim()}
            className="flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 shadow-xs"
          >
            {loading ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                <span>Running Comparison...</span>
              </>
            ) : (
              <>
                <GitCompare className="w-3.5 h-3.5" />
                <span>Run Matrix Comparison</span>
              </>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-lg border border-rose-500/20 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && (
        <LoadingState
          message="Running side-by-side RAG comparison..."
          subtext="Executing baseline scenario synthesis vs vector knowledge grounding"
          minHeight="min-h-[30vh]"
        />
      )}

      {!compareData && !loading && (
        <EmptyState
          icon={GitCompare}
          title="Ready for Side-by-Side RAG Comparison"
          description="Click 'Run Matrix Comparison' or select a preset to observe how vector database retrieval discovers past bug patterns and elevates scenario coverage."
          actionText="Run Preset Comparison"
          onAction={() => runComparison(requirement)}
        />
      )}

      {/* ── Grounding Insights & Impact Banner ──────────────── */}
      {compareData && (
        <div className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-4">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border pb-4">
            <div className="flex items-start gap-3">
              <div className="w-9 h-9 rounded-lg bg-accent/10 text-accent flex items-center justify-center shrink-0 border border-accent/20">
                <Sparkles className="w-4 h-4" />
              </div>
              <div className="space-y-0.5">
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-sm font-semibold text-text-primary">
                    Knowledge Grounding Impact Analysis
                  </h3>
                  <span className="px-2 py-0.2 rounded text-[11px] font-mono font-medium bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                    +{compareData.comparison.added_count} Grounded Scenarios
                  </span>
                </div>
                <p className="text-xs text-text-muted">
                  Knowledge corpus retrieval identified edge conditions and past defects that baseline generation omitted.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <button
                id="use-rag-scenarios-btn"
                onClick={() => handleCreateTestRun(true)}
                disabled={creatingRun}
                className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer shadow-xs"
              >
                {creatingRun ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                )}
                <span>Adopt Grounded Set for Test Run</span>
              </button>
            </div>
          </div>

          {/* Key Insights */}
          {compareData.comparison.key_insights.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              {compareData.comparison.key_insights.map((insight, idx) => (
                <div
                  key={idx}
                  className="p-2.5 rounded-lg bg-surface-elevated border border-border text-[11px] text-text-secondary flex items-start gap-2"
                >
                  <CheckCircle2 className="w-3.5 h-3.5 text-accent shrink-0 mt-0.5" />
                  <span className="leading-relaxed">{insight}</span>
                </div>
              ))}
            </div>
          )}

          {/* Cited Sources & Retrieved Chunks */}
          {compareData.rag_on.chunk_sources.length > 0 && (
            <div className="space-y-2 pt-2 border-t border-border">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] text-text-muted font-medium font-mono">
                    Cited Documents:
                  </span>
                  {Array.from(new Set(compareData.rag_on.chunk_sources)).map((src, i) => (
                    <span
                      key={i}
                      className="px-2 py-0.5 rounded bg-surface-elevated border border-border font-mono text-[11px] text-text-primary"
                    >
                      {src}
                    </span>
                  ))}
                </div>

                {compareData.rag_on.chunks?.length > 0 && (
                  <button
                    onClick={() => setShowRetrievedChunks(!showRetrievedChunks)}
                    className="text-[11px] text-accent hover:underline flex items-center gap-1 cursor-pointer font-mono"
                  >
                    <span>{showRetrievedChunks ? "Hide Chunks" : "Inspect Chunks"}</span>
                    {showRetrievedChunks ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                  </button>
                )}
              </div>

              {showRetrievedChunks && compareData.rag_on.chunks?.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 pt-2">
                  {compareData.rag_on.chunks.map((chk, i) => (
                    <div key={i} className="p-3 rounded-lg border border-border bg-[var(--code-bg)] text-xs font-mono space-y-1">
                      <div className="flex items-center justify-between text-[10px] text-text-muted border-b border-border pb-1">
                        <span className="text-text-primary font-bold">{chk.source}</span>
                        <span>Relevance: {(chk.score * 100).toFixed(1)}%</span>
                      </div>
                      <p className="text-text-secondary text-[11px] line-clamp-3 leading-relaxed pt-1">
                        {chk.content}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ── Side-by-Side Comparison Columns ─────────────────── */}
      {compareData && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {/* ════════ LEFT COLUMN: BASELINE (RAG OFF) ════════ */}
          <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs flex flex-col">
            <div className="p-3.5 border-b border-border bg-surface-elevated/40 flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full bg-zinc-400" />
                  <h3 className="text-xs font-semibold text-text-primary">
                    Baseline Synthesis (Standard LLM)
                  </h3>
                </div>
                <span className="text-[11px] text-text-muted font-mono block mt-0.5">
                  {compareData.rag_off.scenario_count} generic scenarios generated
                </span>
              </div>

              <button
                onClick={() => handleCreateTestRun(false)}
                disabled={creatingRun}
                className="px-2.5 py-1 rounded-md border border-border bg-surface hover:bg-surface-hover text-[11px] font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
              >
                Adopt Baseline
              </button>
            </div>

            <div className="p-4 space-y-3 flex-1 overflow-y-auto max-h-[600px]">
              {compareData.rag_off.scenarios.map((sc, idx) => {
                const key = `baseline-${idx}`;
                const isExpanded = !!expandedScenarios[key];

                return (
                  <div
                    key={idx}
                    className="rounded-lg border border-border bg-surface p-3 space-y-2 hover:border-border-strong transition-colors"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono text-[10px] text-text-muted">
                            #{idx + 1}
                          </span>
                          <span
                            className={`px-1.5 py-0.2 rounded text-[10px] font-mono uppercase border ${getCategoryBadge(
                              sc.category
                            )}`}
                          >
                            {sc.category}
                          </span>
                          <h4 className="text-xs font-semibold text-text-primary">
                            {sc.title}
                          </h4>
                        </div>
                        <p className="text-[11px] text-text-secondary line-clamp-2">
                          {sc.description}
                        </p>
                      </div>

                      <button
                        onClick={() => toggleScenario(key)}
                        className="p-1 rounded text-text-muted hover:text-text-primary cursor-pointer shrink-0"
                      >
                        {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      </button>
                    </div>

                    {isExpanded && sc.steps && sc.steps.length > 0 && (
                      <div className="pt-2 border-t border-border space-y-1">
                        <span className="text-[10px] font-mono text-text-muted uppercase">
                          Verification Steps:
                        </span>
                        <div className="space-y-1 text-[11px]">
                          {sc.steps.map((st, sIdx) => (
                            <div key={sIdx} className="flex items-start gap-2 text-text-secondary">
                              <span className="font-mono text-text-muted text-[10px]">{sIdx + 1}.</span>
                              <span className="text-text-primary">{st.action}</span>
                              <span className="text-text-muted ml-auto font-mono text-[10px]">
                                Exp: {st.expected}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* ════════ RIGHT COLUMN: GROUNDED (RAG ON) ════════ */}
          <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs flex flex-col">
            <div className="p-3.5 border-b border-border bg-surface-elevated/40 flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                  <h3 className="text-xs font-semibold text-text-primary">
                    Knowledge Grounded (RAG On)
                  </h3>
                </div>
                <span className="text-[11px] text-text-muted font-mono block mt-0.5">
                  {compareData.rag_on.scenario_count} scenarios ({compareData.comparison.added_count} augmented from knowledge)
                </span>
              </div>

              <button
                onClick={() => handleCreateTestRun(true)}
                disabled={creatingRun}
                className="px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-medium transition-colors cursor-pointer shadow-xs"
              >
                Adopt Grounded Set
              </button>
            </div>

            <div className="p-4 space-y-3 flex-1 overflow-y-auto max-h-[600px]">
              {compareData.rag_on.scenarios.map((sc, idx) => {
                const key = `grounded-${idx}`;
                const isExpanded = !!expandedScenarios[key];
                const isAdded = compareData.comparison.rag_added_titles.includes(sc.title);

                return (
                  <div
                    key={idx}
                    className={`rounded-lg border p-3 space-y-2 transition-colors ${
                      isAdded
                        ? "border-emerald-500/30 bg-emerald-500/5 hover:border-emerald-500/50"
                        : "border-border bg-surface hover:border-border-strong"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-mono text-[10px] text-text-muted">
                            #{idx + 1}
                          </span>
                          <span
                            className={`px-1.5 py-0.2 rounded text-[10px] font-mono uppercase border ${getCategoryBadge(
                              sc.category
                            )}`}
                          >
                            {sc.category}
                          </span>
                          {isAdded && (
                            <span className="px-1.5 py-0.2 rounded text-[10px] font-mono font-medium bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25">
                              + Added via Grounding
                            </span>
                          )}
                          <h4 className="text-xs font-semibold text-text-primary">
                            {sc.title}
                          </h4>
                        </div>
                        <p className="text-[11px] text-text-secondary line-clamp-2">
                          {sc.description}
                        </p>
                        {sc.source_citations && sc.source_citations.length > 0 && (
                          <div className="text-[10px] font-mono text-accent flex items-center gap-1">
                            <Database className="w-2.5 h-2.5" />
                            <span>Cited: {sc.source_citations.join(", ")}</span>
                          </div>
                        )}
                      </div>

                      <button
                        onClick={() => toggleScenario(key)}
                        className="p-1 rounded text-text-muted hover:text-text-primary cursor-pointer shrink-0"
                      >
                        {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      </button>
                    </div>

                    {isExpanded && sc.steps && sc.steps.length > 0 && (
                      <div className="pt-2 border-t border-border space-y-1">
                        <span className="text-[10px] font-mono text-text-muted uppercase">
                          Verification Steps:
                        </span>
                        <div className="space-y-1 text-[11px]">
                          {sc.steps.map((st, sIdx) => (
                            <div key={sIdx} className="flex items-start gap-2 text-text-secondary">
                              <span className="font-mono text-text-muted text-[10px]">{sIdx + 1}.</span>
                              <span className="text-text-primary">{st.action}</span>
                              <span className="text-text-muted ml-auto font-mono text-[10px]">
                                Exp: {st.expected}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
