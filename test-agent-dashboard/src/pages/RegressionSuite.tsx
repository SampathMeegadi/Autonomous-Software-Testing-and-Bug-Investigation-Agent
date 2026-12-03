import { useEffect, useState, useCallback } from "react";
import { Link } from "react-router-dom";
import {
  ShieldCheck,
  BarChart3,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  CheckCircle2,
  XCircle,
  Dna,
  Bug,
  AlertTriangle,
  X,
  Code2,
  Terminal,
} from "lucide-react";
import {
  api,
  pollUntil,
  type AllMetrics,
  type RegressionTest,
  type MutationResult,
  type MutationCampaign,
} from "../api/client";
import { CodeViewer } from "../components/CodeViewer";
import { MetricsCharts } from "../components/MetricsCharts";
import { LoadingState } from "../components/LoadingState";
import { EmptyState } from "../components/EmptyState";

function RegressionRow({
  test,
  isExpanded,
  isRunning,
  onRun,
  onToggle,
  onApprove,
}: {
  test: RegressionTest;
  isExpanded: boolean;
  isRunning: boolean;
  onRun: () => void;
  onToggle: () => void;
  onApprove: (approve: boolean) => void;
}) {
  const getStatusBadge = (status: string) => {
    switch (status) {
      case "passed":
        return "text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/20";
      case "failed":
        return "text-rose-600 dark:text-rose-400 bg-rose-500/10 border-rose-500/20";
      case "pending_approval":
      case "generated":
        return "text-amber-600 dark:text-amber-400 bg-amber-500/10 border-amber-500/20";
      case "rejected":
        return "text-text-muted bg-surface-elevated border-border";
      default:
        return "text-accent bg-accent/10 border-accent/20";
    }
  };

  return (
    <>
      <tr
        className="border-b border-border hover:bg-surface-hover/50 cursor-pointer transition-colors"
        onClick={onToggle}
      >
        <td className="px-4 py-3">
          <div className="flex items-center gap-2">
            {isExpanded ? (
              <ChevronUp className="w-3.5 h-3.5 text-text-muted shrink-0" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-text-muted shrink-0" />
            )}
            <div className="min-w-0">
              <p className="text-xs font-semibold text-text-primary truncate max-w-[320px]">
                {test.title}
              </p>
              <p className="text-[10px] text-text-muted font-mono mt-0.5">
                ID: {test.id.slice(0, 8)}…
              </p>
            </div>
          </div>
        </td>
        <td className="px-4 py-3">
          <Link
            to={`/bug-reports?id=${test.bug_report_id}`}
            onClick={(e) => e.stopPropagation()}
            className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-surface-elevated hover:bg-surface-hover border border-border text-[11px] font-mono text-text-secondary hover:text-text-primary transition-colors group"
            title="Navigate to originating bug report"
          >
            <Bug className="w-3 h-3 text-rose-500" />
            <span>#{test.bug_report_id.slice(0, 6)}</span>
            <ExternalLink className="w-2.5 h-2.5 opacity-50 ml-0.5" />
          </Link>
        </td>
        <td className="px-4 py-3">
          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface-elevated border border-border text-text-secondary uppercase">
            {test.framework}
          </span>
        </td>
        <td className="px-4 py-3">
          <span
            className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-mono font-medium border ${getStatusBadge(
              test.status
            )}`}
          >
            {test.status === "generated" ? "pending_approval" : test.status}
          </span>
          {test.last_run_status && (
            <span
              className={`ml-1.5 inline-flex items-center px-2 py-0.5 rounded text-[10px] font-mono font-medium border ${getStatusBadge(
                test.last_run_status
              )}`}
              title={test.last_run_at ? `Last run ${new Date(test.last_run_at).toLocaleString()}` : undefined}
            >
              last run: {test.last_run_status}
            </span>
          )}
        </td>
        <td className="px-4 py-3">
          <span className="text-xs text-text-secondary font-medium">
            {test.suggested_owner ?? "Unassigned"}
          </span>
        </td>
        <td className="px-4 py-3">
          <span className="text-[11px] text-text-muted font-mono">
            {new Date(test.created_at).toLocaleDateString()}
          </span>
        </td>
      </tr>
      {isExpanded && (
        <tr className="border-b border-border bg-surface-elevated/40">
          <td colSpan={6} className="px-5 py-4">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Info & Originating Bug Link Panel */}
              <div className="space-y-3">
                <div className="p-3 rounded-lg bg-surface border border-border space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-text-primary flex items-center gap-1.5">
                      <Bug className="w-3.5 h-3.5 text-rose-500" />
                      Originating Bug Report
                    </span>
                    <Link
                      to={`/bug-reports?id=${test.bug_report_id}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                    >
                      Open Full Ticket <ExternalLink className="w-3 h-3" />
                    </Link>
                  </div>
                  <p className="text-xs font-mono text-text-muted">
                    Ticket ID: {test.bug_report_id}
                  </p>
                  <div className="text-xs text-text-secondary">
                    <span className="text-text-muted">Assigned via: </span>
                    <strong className="text-text-primary">{test.owner_source}</strong> ({test.suggested_owner ?? "Unassigned"})
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs text-text-muted flex items-center gap-2 min-w-0">
                    <Terminal className="w-3.5 h-3.5 text-text-secondary shrink-0" />
                    <span className="font-mono text-[11px] truncate">
                      {test.file_path ?? "—"}
                    </span>
                  </div>
                  {test.status !== "approved" && test.status !== "rejected" && (
                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onApprove(true);
                        }}
                        className="px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-medium cursor-pointer"
                      >
                        Approve into suite
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onApprove(false);
                        }}
                        className="px-2.5 py-1 rounded-md border border-border text-text-secondary hover:text-text-primary text-[11px] font-medium cursor-pointer"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onRun();
                    }}
                    disabled={isRunning || test.status !== "approved"}
                    title={test.status !== "approved" ? "Approve the regression test before running it" : undefined}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-accent hover:bg-accent-hover text-white text-[11px] font-medium transition-colors cursor-pointer disabled:opacity-60 shrink-0"
                  >
                    <RefreshCw className={`w-3 h-3 ${isRunning ? "animate-spin" : ""}`} />
                    <span>{isRunning ? "Running..." : "Run Regression"}</span>
                  </button>
                </div>

                {test.selectors?.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-text-primary mb-1.5 flex items-center gap-1">
                      <Code2 className="w-3.5 h-3.5 text-accent" />
                      Grounded Selectors
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {test.selectors.map((s, i) => (
                        <span
                          key={i}
                          className="inline-block px-2 py-0.5 rounded bg-surface border border-border text-[10px] font-mono text-text-secondary"
                        >
                          {typeof s === "object" && s.name
                            ? `${s.name}: ${s.primary}`
                            : JSON.stringify(s).slice(0, 50)}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Code Preview */}
              <div className="max-h-[300px] overflow-auto rounded-lg border border-border">
                <CodeViewer
                  code={test.test_code}
                  language="python"
                />
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

type TabKey = "regressions" | "mutations" | "metrics";

const tabs: { key: TabKey; label: string; icon: React.ElementType }[] = [
  { key: "regressions", label: "Regression Suite", icon: ShieldCheck },
  { key: "mutations", label: "Mutation Resilience", icon: Dna },
  { key: "metrics", label: "System Metrics", icon: BarChart3 },
];

export default function RegressionSuite() {
  const [activeTab, setActiveTab] = useState<TabKey>("regressions");
  const [metrics, setMetrics] = useState<AllMetrics | null>(null);
  const [regressionTests, setRegressionTests] = useState<RegressionTest[]>([]);
  const [mutations, setMutations] = useState<MutationResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [runningTestId, setRunningTestId] = useState<string | null>(null);
  const [campaigns, setCampaigns] = useState<MutationCampaign[]>([]);
  const [startingCampaign, setStartingCampaign] = useState(false);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, rt, mut, camps] = await Promise.all([
        api.getAllMetrics(),
        api.getRegressionTests(),
        api.getMutations(),
        api.getMutationCampaigns(),
      ]);
      setMetrics(m);
      setRegressionTests(rt);
      setMutations(mut);
      setCampaigns(camps);
    } catch (e: any) {
      setError(e.message ?? "Failed to load regression suite data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.getAllMetrics(),
      api.getRegressionTests(),
      api.getMutations(),
      api.getMutationCampaigns(),
    ])
      .then(([m, rt, mut, camps]) => {
        if (!cancelled) {
          setMetrics(m);
          setRegressionTests(rt);
          setMutations(mut);
          setCampaigns(camps);
          setError(null);
        }
      })
      .catch((e: any) => {
        if (!cancelled) setError(e.message ?? "Failed to load regression suite data");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleRunRegressionTest = async (id: string) => {
    try {
      setRunningTestId(id);
      setError(null);
      const res = await api.executeRegressionTest(id);
      setRegressionTests((prev) =>
        prev.map((t) => (t.id === id ? res.regression_test : t))
      );
    } catch (e: any) {
      setError(e?.message || "Failed to execute regression test");
    } finally {
      setRunningTestId(null);
    }
  };

  const handleApprove = async (id: string, approve: boolean) => {
    let reviewer = "";
    try {
      reviewer = localStorage.getItem("test_agent_reviewer") || "";
    } catch {
      reviewer = "";
    }
    reviewer = (window.prompt(approve ? "Approve as (your name):" : "Reject as (your name):", reviewer) || "").trim();
    if (!reviewer) return;
    try {
      try {
        localStorage.setItem("test_agent_reviewer", reviewer);
      } catch {
        // per-browser convenience only
      }
      const updated = await api.approveRegressionTest(id, reviewer, approve);
      setRegressionTests((prev) => prev.map((t) => (t.id === id ? updated : t)));
    } catch (e: any) {
      setError(e?.message || "Failed to record approval");
    }
  };

  const handleRunCampaign = async () => {
    try {
      setStartingCampaign(true);
      setError(null);
      await api.runMutationCampaign();
      await pollUntil(
        () => api.getMutationCampaigns(),
        (list) => list.length > 0 && list[0].status !== "running",
        3000,
        3600000
      );
      await fetchAll();
    } catch (e: any) {
      setError(e?.message || "Mutation campaign failed to start");
    } finally {
      setStartingCampaign(false);
    }
  };

  if (loading) {
    return <LoadingState message="Loading regression suite and evaluation benchmarks..." />;
  }

  const caughtMutants = mutations.filter((m) => m.caught).length;
  const mutationScore = mutations.length > 0 ? Math.round((caughtMutants / mutations.length) * 100) : 0;
  const approvedRegressions = regressionTests.filter((t) => t.status === "approved");
  const failedRegressions = approvedRegressions.filter((t) => t.last_run_status === "failed").length;

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            Regression Suite & Release Quality Gate
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Permanent regression test bank generated from approved defects, and mutation fault-injection metrics.
          </p>
        </div>
        <button
          onClick={fetchAll}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {/* ── Release Gate Telemetry Strip ──────────────────────── */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Permanent Tests
          </span>
          <div className="text-xl font-bold font-mono text-text-primary">
            {approvedRegressions.length}
          </div>
          <span className="text-[11px] text-text-muted block">
            Approved · {regressionTests.length - approvedRegressions.length} awaiting review/rejected
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Mutation Resilience
          </span>
          <div className="text-xl font-bold font-mono text-emerald-600 dark:text-emerald-400">
            {mutationScore}%
          </div>
          <span className="text-[11px] text-text-muted block">
            {caughtMutants} / {mutations.length} mutants killed
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Coverage Rate
          </span>
          <div className="text-xl font-bold font-mono text-text-primary">
            {metrics ? (metrics.coverage.coverage_rate * 100).toFixed(0) : 0}%
          </div>
          <span className="text-[11px] text-text-muted block">
            Requirement translation
          </span>
        </div>

        <div className="p-3.5 rounded-lg border border-border bg-surface shadow-xs space-y-1">
          <span className="text-[11px] font-mono text-text-muted uppercase">
            Gate Status
          </span>
          {failedRegressions > 0 ? (
            <>
              <div className="text-xl font-bold font-mono text-rose-600 dark:text-rose-400 flex items-center gap-1.5">
                <XCircle className="w-4 h-4 text-rose-500" />
                <span>Blocked</span>
              </div>
              <span className="text-[11px] text-rose-500 block">
                {failedRegressions} failing regression{failedRegressions > 1 ? "s" : ""}
              </span>
            </>
          ) : (
            <>
              <div className="text-xl font-bold font-mono text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                <span>Passed</span>
              </div>
              <span className="text-[11px] text-text-muted block">
                Zero blocking regressions
              </span>
            </>
          )}
        </div>
      </div>

      {/* ── Error Banner ───────────────────────────────────── */}
      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/20 bg-rose-500/10 px-4 py-3 text-xs text-rose-600 dark:text-rose-400">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
          <button onClick={() => setError(null)} className="ml-auto hover:opacity-70 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* ── Tabs ───────────────────────────────────────────── */}
      <div className="flex items-center gap-1.5 border-b border-border pb-2 text-xs">
        {tabs.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              activeTab === key
                ? "bg-surface border border-border-strong text-text-primary shadow-xs font-semibold"
                : "text-text-muted hover:text-text-secondary hover:bg-surface-elevated border border-transparent"
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            <span>{label}</span>
            {key === "regressions" && regressionTests.length > 0 && (
              <span className="font-mono text-[10px] text-text-muted">
                ({regressionTests.length})
              </span>
            )}
            {key === "mutations" && mutations.length > 0 && (
              <span className="font-mono text-[10px] text-text-muted">
                ({mutations.length})
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ── Tab Content ────────────────────────────────────── */}
      {activeTab === "regressions" && (
        <RegressionsTab
          tests={regressionTests}
          expandedId={expandedId}
          runningTestId={runningTestId}
          onRunTest={handleRunRegressionTest}
          onApprove={handleApprove}
          onToggle={(id) => setExpandedId(expandedId === id ? null : id)}
        />
      )}

      {activeTab === "mutations" && (
        <MutationsTab
          mutations={mutations}
          campaign={campaigns[0] ?? null}
          starting={startingCampaign}
          onRun={handleRunCampaign}
        />
      )}

      {activeTab === "metrics" && (
        metrics ? (
          <MetricsCharts metrics={metrics} />
        ) : (
          <EmptyState
            icon={BarChart3}
            title="No Metrics Available"
            description="Run executions and investigations to view real-time quality metrics."
            actionText="Refresh Metrics"
            onAction={fetchAll}
          />
        )
      )}
    </div>
  );
}

function RegressionsTab({
  tests,
  expandedId,
  runningTestId,
  onRunTest,
  onApprove,
  onToggle,
}: {
  tests: RegressionTest[];
  expandedId: string | null;
  runningTestId: string | null;
  onRunTest: (id: string) => void;
  onApprove: (id: string, approve: boolean) => void;
  onToggle: (id: string) => void;
}) {
  if (tests.length === 0) {
    return (
      <EmptyState
        icon={ShieldCheck}
        title="No Regression Tests in Bank"
        description="When an approved bug is marked Fixed, the failing test's steps are replayed as a regression test. It joins the suite after a human approves it."
      />
    );
  }

  return (
    <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
      <div className="px-4 py-3 border-b border-border bg-surface-elevated/40 flex items-center justify-between">
        <h3 className="text-xs font-semibold text-text-primary flex items-center gap-2">
          <ShieldCheck className="w-3.5 h-3.5 text-accent" />
          <span>Regression Test Bank ({tests.length} tests)</span>
        </h3>
        <span className="text-[11px] text-text-muted font-mono">
          Permanently preserved assertions
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-border bg-surface-elevated/30 text-[10px] font-mono text-text-muted uppercase">
              <th className="px-4 py-2.5 font-medium">Test Script</th>
              <th className="px-4 py-2.5 font-medium">Originating Bug</th>
              <th className="px-4 py-2.5 font-medium">Framework</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 font-medium">Owner</th>
              <th className="px-4 py-2.5 font-medium">Created</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {tests.map((test) => (
              <RegressionRow
                key={test.id}
                test={test}
                isExpanded={expandedId === test.id}
                isRunning={runningTestId === test.id}
                onRun={() => onRunTest(test.id)}
                onApprove={(approve) => onApprove(test.id, approve)}
                onToggle={() => onToggle(test.id)}
              />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MutationsTab({
  mutations,
  campaign,
  starting,
  onRun,
}: {
  mutations: MutationResult[];
  campaign: MutationCampaign | null;
  starting: boolean;
  onRun: () => void;
}) {
  const runBar = (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-surface text-xs">
      <div className="text-text-secondary">
        Mutants are generated automatically from <span className="font-mono">target_app/app.py</span> (relational,
        logical, constant and negation operators). Each mutant runs against your approved tests for the bundled app.
        {campaign && (
          <div className="mt-1 font-mono text-[11px] text-text-muted">
            Last campaign: {campaign.status}
            {campaign.status === "completed" && ` · ${campaign.killed}/${campaign.total_mutants} killed using ${campaign.test_case_count} test(s)`}
            {campaign.error && ` · ${campaign.error}`}
          </div>
        )}
      </div>
      <button
        onClick={onRun}
        disabled={starting || campaign?.status === "running"}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-accent hover:bg-accent-hover text-white text-xs font-medium cursor-pointer disabled:opacity-60 shrink-0"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${starting ? "animate-spin" : ""}`} />
        {starting || campaign?.status === "running" ? "Campaign running…" : "Run mutation campaign"}
      </button>
    </div>
  );

  if (mutations.length === 0) {
    return (
      <div className="space-y-4">
        {runBar}
        <EmptyState
          icon={Dna}
          title="No Mutation Campaign Results"
          description="Generate and approve tests against the bundled demo app, then run a campaign to measure how many injected bugs the suite catches."
        />
      </div>
    );
  }

  const caught = mutations.filter((m) => m.caught).length;
  const missed = mutations.length - caught;

  return (
    <div className="space-y-4">
      {runBar}
      {/* Summary strip */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 rounded-xl border border-border bg-surface text-xs">
        <div className="flex items-center gap-2 font-medium text-text-primary">
          <Dna className="w-4 h-4 text-pink-500" />
          <span>Fault Injection Analysis ({mutations.length} Mutants Injected)</span>
        </div>
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-medium">
            <CheckCircle2 className="w-3.5 h-3.5" /> {caught} Killed (Caught)
          </span>
          <span className="flex items-center gap-1 text-rose-600 dark:text-rose-400 font-medium">
            <XCircle className="w-3.5 h-3.5" /> {missed} Survived (Missed)
          </span>
        </div>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-border bg-surface-elevated text-[10px] font-mono text-text-muted uppercase">
                <th className="px-4 py-2.5 font-medium">Mutant Identifier</th>
                <th className="px-4 py-2.5 font-medium">Injected Defect Description</th>
                <th className="px-4 py-2.5 font-medium">Detection Outcome</th>
                <th className="px-4 py-2.5 font-medium">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {mutations.map((m) => (
                <tr key={m.id} className="hover:bg-surface-hover/40 transition-colors">
                  <td className="px-4 py-2.5 font-mono text-text-primary">
                    {m.mutant_id}
                  </td>
                  <td className="px-4 py-2.5 text-text-secondary">
                    {m.description || "—"}
                  </td>
                  <td className="px-4 py-2.5">
                    {m.caught ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-medium bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                        <CheckCircle2 className="w-3 h-3" /> Killed
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono font-medium bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20">
                        <XCircle className="w-3 h-3" /> Survived
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-text-muted font-mono text-[11px]">
                    {new Date(m.created_at).toLocaleDateString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
