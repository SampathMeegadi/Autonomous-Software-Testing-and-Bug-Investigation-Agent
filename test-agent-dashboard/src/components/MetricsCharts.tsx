import { useState } from "react";
import {
  Target,
  AlertTriangle,
  Clock,
  Dna,
  ShieldCheck,
  CheckCircle2,
  XCircle,
  BarChart2,
  ScatterChart as ScatterIcon,
  Sparkles,
  Info,
} from "lucide-react";
import type {
  AllMetrics,
  AccuracyVsConfidence,
} from "../api/client";

interface MetricsChartsProps {
  metrics: AllMetrics;
}

export function MetricsCharts({ metrics }: MetricsChartsProps) {
  const { coverage, accuracy, false_positive, time_to_diagnosis, mutation_score } = metrics;
  const [accuracyView, setAccuracyView] = useState<"bucketed" | "scatter">("bucketed");
  const [hoveredPoint, setHoveredPoint] = useState<AccuracyVsConfidence | null>(null);

  // ─────────────────────────────────────────────────────────────
  // 1. Accuracy Buckets Computation
  // ─────────────────────────────────────────────────────────────
  const buckets = [
    { label: "0–20%", min: 0, max: 20 },
    { label: "21–40%", min: 21, max: 40 },
    { label: "41–60%", min: 41, max: 60 },
    { label: "61–80%", min: 61, max: 80 },
    { label: "81–100%", min: 81, max: 100 },
  ].map((b) => {
    const pts = accuracy.data_points.filter(
      (p) => p.confidence_score >= b.min && p.confidence_score <= b.max
    );
    const correct = pts.filter((p) => p.was_correct === true).length;
    const incorrect = pts.filter((p) => p.was_correct === false).length;
    const pending = pts.filter((p) => p.was_correct === null).length;
    const totalReviewed = correct + incorrect;
    const accRate = totalReviewed > 0 ? (correct / totalReviewed) * 100 : null;
    return {
      ...b,
      total: pts.length,
      correct,
      incorrect,
      pending,
      accRate,
    };
  });

  const maxBucketCount = Math.max(1, ...buckets.map((b) => b.total));

  // ─────────────────────────────────────────────────────────────
  // 2. False Positive Segments Computation
  // ─────────────────────────────────────────────────────────────
  const totalBugs = false_positive.total_bug_reports || 1;
  const fpSegments = [
    { label: "Fixed", count: false_positive.fixed_count, color: "#6366f1" },
    { label: "Approved", count: false_positive.approved_count, color: "#22c55e" },
    { label: "Draft", count: false_positive.draft_count, color: "#64748b" },
    { label: "Rejected (FP)", count: false_positive.rejected_count, color: "#ef4444" },
  ];

  // ─────────────────────────────────────────────────────────────
  // 3. Time to Diagnosis entries
  // ─────────────────────────────────────────────────────────────
  const maxDiagnosisTime = Math.max(
    6,
    ...time_to_diagnosis.entries.map((e) => e.time_seconds)
  );

  return (
    <div className="space-y-6">
      {/* ── Top Row: Coverage & Mutation Charts ──────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        
        {/* Metric 1: Coverage Rate Chart */}
        <div className="rounded-xl border border-border bg-surface-elevated p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-success/15 text-success">
                  <Target className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary">
                    Requirement → Test Coverage (PRD §8.1)
                  </h3>
                  <p className="text-xs text-text-muted">
                    % of scenarios translated into passing executable automation
                  </p>
                </div>
              </div>
              <span className="text-xl font-bold text-success">
                {(coverage.coverage_rate * 100).toFixed(1)}%
              </span>
            </div>

            {/* SVG Visual Progress & Waterfall */}
            <div className="space-y-3.5 mt-4">
              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-text-secondary">Total Scenarios Discovered</span>
                  <span className="font-semibold text-text-primary">{coverage.total_scenarios}</span>
                </div>
                <div className="w-full h-2.5 rounded-full bg-border overflow-hidden">
                  <div className="h-full bg-text-muted rounded-full w-full" />
                </div>
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-text-secondary">Scenarios with Automation Code</span>
                  <span className="font-semibold text-text-primary">
                    {coverage.scenarios_with_test_cases} / {coverage.total_scenarios} (
                    {coverage.total_scenarios > 0
                      ? ((coverage.scenarios_with_test_cases / coverage.total_scenarios) * 100).toFixed(0)
                      : 0}
                    %)
                  </span>
                </div>
                <div className="w-full h-2.5 rounded-full bg-border overflow-hidden">
                  <div
                    className="h-full bg-accent rounded-full transition-all duration-700"
                    style={{
                      width: `${
                        coverage.total_scenarios > 0
                          ? (coverage.scenarios_with_test_cases / coverage.total_scenarios) * 100
                          : 0
                      }%`,
                    }}
                  />
                </div>
              </div>

              <div>
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-text-secondary">Verified Passing Executions</span>
                  <span className="font-semibold text-success">
                    {coverage.scenarios_with_passing_execution} / {coverage.total_scenarios} (
                    {(coverage.coverage_rate * 100).toFixed(1)}%)
                  </span>
                </div>
                <div className="w-full h-2.5 rounded-full bg-border overflow-hidden">
                  <div
                    className="h-full bg-success rounded-full transition-all duration-700"
                    style={{ width: `${coverage.coverage_rate * 100}%` }}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="mt-5 pt-3 border-t border-border flex items-center justify-between text-[11px] text-text-muted">
            <span className="flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-success" />
              Target: &gt; 80% passing coverage
            </span>
            <span className="font-mono text-text-secondary">
              Gap: {Math.max(0, coverage.total_scenarios - coverage.scenarios_with_passing_execution)} scenarios remaining
            </span>
          </div>
        </div>

        {/* Metric 2: Mutation Testing Score Chart */}
        <div className="rounded-xl border border-border bg-surface-elevated p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-pink-500/10 text-pink-600 dark:text-pink-400 border border-pink-500/20">
                  <Dna className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary">
                    Mutation Testing Score (PRD §8.2)
                  </h3>
                  <p className="text-xs text-text-muted">
                    % of deliberately injected defects caught by automation suite
                  </p>
                </div>
              </div>
              <span className="text-xl font-bold text-pink-600 dark:text-pink-400 font-mono">
                {(mutation_score.mutation_score * 100).toFixed(1)}%
              </span>
            </div>

            {/* Segmented Dual Bar */}
            <div className="mt-4">
              <div className="flex justify-between text-xs mb-1.5 font-medium">
                <span className="text-success flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Caught Mutants: {mutation_score.caught_count}
                </span>
                <span className="text-error flex items-center gap-1">
                  <XCircle className="w-3.5 h-3.5" />
                  Missed Mutants: {mutation_score.missed_count}
                </span>
              </div>
              <div className="w-full h-4 rounded-lg bg-border flex overflow-hidden p-0.5">
                <div
                  className="bg-success rounded-l-md transition-all duration-700 flex items-center justify-center text-[10px] font-bold text-white dark:text-zinc-950"
                  style={{
                    width: `${
                      mutation_score.total_mutants > 0
                        ? (mutation_score.caught_count / mutation_score.total_mutants) * 100
                        : 0
                    }%`,
                  }}
                />
                <div
                  className="bg-error rounded-r-md transition-all duration-700 flex items-center justify-center text-[10px] font-bold text-white"
                  style={{
                    width: `${
                      mutation_score.total_mutants > 0
                        ? (mutation_score.missed_count / mutation_score.total_mutants) * 100
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>

            {/* Quick mutant breakdown cards */}
            <div className="grid grid-cols-3 gap-2 mt-4 text-center">
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-xs text-text-muted">Total Mutants</p>
                <p className="text-base font-bold text-text-primary mt-0.5">{mutation_score.total_mutants}</p>
              </div>
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-xs text-text-muted">Caught (Killed)</p>
                <p className="text-base font-bold text-success mt-0.5">{mutation_score.caught_count}</p>
              </div>
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-xs text-text-muted">Missed (Survived)</p>
                <p className="text-base font-bold text-error mt-0.5">{mutation_score.missed_count}</p>
              </div>
            </div>
          </div>

          <div className="mt-5 pt-3 border-t border-border flex items-center justify-between text-[11px] text-text-muted">
            <span className="flex items-center gap-1">
              <Sparkles className="w-3.5 h-3.5 text-pink-600 dark:text-pink-400" />
              Target: &gt; 70% of mutants killed
              {mutation_score.measured_at ? ` · measured ${new Date(mutation_score.measured_at).toLocaleString()}` : ""}
            </span>
            {mutation_score.total_mutants === 0 ? (
              <span className="text-text-secondary font-medium">Not measured — run a mutation campaign</span>
            ) : mutation_score.mutation_score >= 0.7 ? (
              <span className="text-success font-medium">Meets target</span>
            ) : (
              <span className="text-error font-medium">Below target</span>
            )}
          </div>
        </div>
      </div>

      {/* ── Metric 3: Root-Cause Accuracy vs Confidence Chart (Bucketed Bar / Scatter) ── */}
      <div className="rounded-xl border border-border bg-surface-elevated p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <div>
            <div className="flex items-center gap-2">
              <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-accent-glow text-accent">
                <Target className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-text-primary">
                  Root-Cause Accuracy vs Confidence (PRD §8.3)
                </h3>
                <p className="text-xs text-text-muted">
                  Correlation of AI investigation confidence scores against ground truth correctness
                </p>
              </div>
            </div>
          </div>

          {/* Toggle between Bucketed Bar and Scatter Plot */}
          <div className="flex items-center p-1 rounded-lg bg-surface border border-border self-start sm:self-auto">
            <button
              onClick={() => setAccuracyView("bucketed")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                accuracyView === "bucketed"
                  ? "bg-accent text-white"
                  : "text-text-secondary hover:text-text-primary"
              }`}
            >
              <BarChart2 className="w-3.5 h-3.5" />
              Bucketed Bar
            </button>
            <button
              onClick={() => setAccuracyView("scatter")}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                accuracyView === "scatter"
                  ? "bg-accent text-white"
                  : "text-text-secondary hover:text-text-primary"
              }`}
            >
              <ScatterIcon className="w-3.5 h-3.5" />
              Scatter Plot
            </button>
          </div>
        </div>

        {/* View 1: Bucketed Bar Chart */}
        {accuracyView === "bucketed" ? (
          <div className="space-y-4">
            <div className="grid grid-cols-5 gap-3 pt-4">
              {buckets.map((b) => (
                <div key={b.label} className="flex flex-col items-center">
                  <div className="text-[11px] font-semibold text-text-primary mb-1">
                    {b.accRate !== null ? `${b.accRate.toFixed(0)}% acc` : "—"}
                  </div>
                  {/* Vertical bar container */}
                  <div className="w-full h-36 bg-surface rounded-lg border border-border flex flex-col justify-end p-1.5 relative group">
                    <div className="w-full space-y-1">
                      {b.correct > 0 && (
                        <div
                          className="w-full bg-success/80 rounded transition-all duration-500 hover:bg-success flex items-center justify-center text-[10px] font-bold text-white dark:text-zinc-950"
                          style={{
                            height: `${(b.correct / maxBucketCount) * 110}px`,
                          }}
                          title={`${b.correct} Correct`}
                        >
                          {b.correct}
                        </div>
                      )}
                      {b.incorrect > 0 && (
                        <div
                          className="w-full bg-error/80 rounded transition-all duration-500 hover:bg-error flex items-center justify-center text-[10px] font-bold text-white"
                          style={{
                            height: `${(b.incorrect / maxBucketCount) * 110}px`,
                          }}
                          title={`${b.incorrect} Incorrect`}
                        >
                          {b.incorrect}
                        </div>
                      )}
                    </div>
                    {b.total === 0 && (
                      <div className="h-full flex items-center justify-center text-[10px] text-text-muted">
                        0
                      </div>
                    )}
                  </div>
                  <span className="text-xs font-medium text-text-secondary mt-2">
                    {b.label}
                  </span>
                  <span className="text-[10px] text-text-muted">
                    {b.total} {b.total === 1 ? "inv" : "invs"}
                  </span>
                </div>
              ))}
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-border text-xs text-text-muted">
              <div className="flex items-center gap-4">
                <span className="flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded bg-success inline-block" />
                  Confirmed Correct (was_correct=true)
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded bg-error inline-block" />
                  Incorrect Root Cause
                </span>
              </div>
              <div className="flex items-center gap-3">
                <span>
                  Avg Conf (✓): <strong className="text-success">{accuracy.avg_confidence_correct.toFixed(0)}%</strong>
                </span>
                <span>
                  Avg Conf (✗): <strong className="text-error">{accuracy.avg_confidence_incorrect.toFixed(0)}%</strong>
                </span>
              </div>
            </div>
          </div>
        ) : (
          /* View 2: Scatter Plot */
          <div className="space-y-4">
            <div className="relative w-full h-48 bg-surface rounded-xl border border-border p-4">
              {/* Reference Grid lines */}
              <div className="absolute inset-x-4 top-1/2 border-b border-border/40 border-dashed" />
              <div className="absolute inset-y-4 left-1/4 border-r border-border/30 border-dashed" />
              <div className="absolute inset-y-4 left-1/2 border-r border-border/30 border-dashed" />
              <div className="absolute inset-y-4 left-3/4 border-r border-border/30 border-dashed" />

              {/* Y Axis Labels */}
              <div className="absolute left-2 top-4 text-[10px] font-semibold text-success flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" /> Correct
              </div>
              <div className="absolute left-2 bottom-4 text-[10px] font-semibold text-error flex items-center gap-1">
                <XCircle className="w-3 h-3" /> Incorrect
              </div>

              {/* Plot Data Points */}
              <div className="relative w-full h-full">
                {accuracy.data_points.map((dp, idx) => {
                  const xPct = Math.max(5, Math.min(95, dp.confidence_score));
                  // Correct = upper half (25%), Incorrect = lower half (75%), Unreviewed = 50%
                  const yPct =
                    dp.was_correct === true
                      ? 22 + (idx % 3) * 6
                      : dp.was_correct === false
                      ? 78 - (idx % 3) * 6
                      : 50;

                  return (
                    <div
                      key={dp.investigation_id}
                      className="absolute -translate-x-1/2 -translate-y-1/2 cursor-pointer transition-transform hover:scale-150 z-10"
                      style={{ left: `${xPct}%`, top: `${yPct}%` }}
                      onMouseEnter={() => setHoveredPoint(dp)}
                      onMouseLeave={() => setHoveredPoint(null)}
                    >
                      <div
                        className={`w-3.5 h-3.5 rounded-full border-2 border-surface shadow-md ${
                          dp.was_correct === true
                            ? "bg-success"
                            : dp.was_correct === false
                            ? "bg-error"
                            : "bg-text-muted"
                        }`}
                      />
                    </div>
                  );
                })}
              </div>

              {/* Hover Tooltip Card */}
              {hoveredPoint && (
                <div className="absolute right-4 top-4 p-2.5 rounded-lg bg-surface-elevated border border-accent text-xs shadow-xl z-20 max-w-xs">
                  <div className="flex items-center justify-between gap-3 mb-1">
                    <span className="font-mono text-text-secondary">{hoveredPoint.investigation_id.slice(0, 8)}…</span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                        hoveredPoint.was_correct ? "bg-success/20 text-success" : "bg-error/20 text-error"
                      }`}
                    >
                      {hoveredPoint.was_correct ? "Correct" : "Incorrect"}
                    </span>
                  </div>
                  <p className="text-text-primary">
                    Confidence: <strong>{hoveredPoint.confidence_score}%</strong> ({hoveredPoint.source})
                  </p>
                  <p className="text-text-muted text-[11px] mt-0.5">
                    Category: {hoveredPoint.failure_category ?? "general"}
                  </p>
                </div>
              )}
            </div>

            <div className="flex items-center justify-between text-xs text-text-muted px-2">
              <span>0% Confidence</span>
              <span>50% Confidence</span>
              <span>100% Confidence</span>
            </div>
          </div>
        )}
      </div>

      {/* ── Bottom Row: False-Positive Rate & Time-to-Diagnosis ─ */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

        {/* Metric 4: False-Positive Rate Chart */}
        <div className="rounded-xl border border-border bg-surface-elevated p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div
                  className={`flex items-center justify-center w-8 h-8 rounded-lg ${
                    false_positive.false_positive_rate > 0.3
                      ? "bg-error/15 text-error"
                      : "bg-warning/15 text-warning"
                  }`}
                >
                  <AlertTriangle className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary">
                    False-Positive Bug Rate (PRD §8.4)
                  </h3>
                  <p className="text-xs text-text-muted">
                    % of AI-generated bug reports rejected as not-a-real-bug
                  </p>
                </div>
              </div>
              <span
                className={`text-xl font-bold ${
                  false_positive.false_positive_rate > 0.3 ? "text-error" : "text-warning"
                }`}
              >
                {(false_positive.false_positive_rate * 100).toFixed(1)}%
              </span>
            </div>

            {/* Distribution Bar */}
            <div className="mt-4">
              <div className="flex justify-between text-xs mb-1.5 text-text-muted">
                <span>Bug Ticket Status Distribution</span>
                <span>{false_positive.total_bug_reports} total tickets</span>
              </div>
              <div className="w-full h-3 rounded-lg bg-surface border border-border flex overflow-hidden">
                {fpSegments.map((s) => {
                  const pct = totalBugs > 0 ? (s.count / totalBugs) * 100 : 0;
                  if (pct === 0) return null;
                  return (
                    <div
                      key={s.label}
                      style={{ width: `${pct}%`, backgroundColor: s.color }}
                      className="h-full transition-all duration-500"
                      title={`${s.label}: ${s.count}`}
                    />
                  );
                })}
              </div>
            </div>

            {/* Legend badges */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-4 text-center">
              {fpSegments.map((s) => (
                <div key={s.label} className="p-2 rounded-lg bg-surface border border-border">
                  <div className="flex items-center justify-center gap-1.5 mb-0.5">
                    <span className="w-2 h-2 rounded-full" style={{ backgroundColor: s.color }} />
                    <span className="text-[11px] text-text-muted truncate">{s.label}</span>
                  </div>
                  <p className="text-sm font-bold text-text-primary">{s.count}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-5 pt-3 border-t border-border flex items-center justify-between text-[11px] text-text-muted">
            <span className="flex items-center gap-1">
              <Info className="w-3.5 h-3.5 text-accent" />
              Target: Trending down &lt; 15%
            </span>
            <span className="font-mono text-text-secondary">
              Formula: Rejected ({false_positive.rejected_count}) / Total ({false_positive.total_bug_reports})
            </span>
          </div>
        </div>

        {/* Metric 5: Time to Diagnosis Latency Chart */}
        <div className="rounded-xl border border-border bg-surface-elevated p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <div className="flex items-center justify-center w-8 h-8 rounded-lg bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/20">
                  <Clock className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary">
                    Time-to-Diagnosis (PRD §8.5)
                  </h3>
                  <p className="text-xs text-text-muted">
                    Execution failure timestamp to investigation completion delta
                  </p>
                </div>
              </div>
              <span className="text-xl font-bold text-purple-600 dark:text-purple-400 font-mono">
                {time_to_diagnosis.avg_time_seconds.toFixed(1)}s avg
              </span>
            </div>

            {/* Bar chart of individual diagnosis events */}
            <div className="mt-4 space-y-2">
              <div className="flex justify-between text-xs text-text-muted">
                <span>Recent Diagnosis Latency per Failure</span>
                <span>Median: <strong className="text-text-primary">{time_to_diagnosis.median_time_seconds.toFixed(1)}s</strong></span>
              </div>

              <div className="space-y-2 mt-2">
                {time_to_diagnosis.entries.slice(0, 4).map((entry, idx) => {
                  const pct = (entry.time_seconds / maxDiagnosisTime) * 100;
                  return (
                    <div key={entry.investigation_id || idx} className="space-y-0.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="font-mono text-text-muted">
                          Inv {entry.investigation_id ? entry.investigation_id.slice(0, 8) : `#${idx + 1}`}…
                        </span>
                        <span className="font-semibold text-text-primary">{entry.time_seconds.toFixed(2)}s</span>
                      </div>
                      <div className="w-full h-2 rounded bg-surface border border-border overflow-hidden">
                        <div
                          className="h-full bg-purple-600 dark:bg-purple-500 rounded transition-all duration-700"
                          style={{ width: `${Math.min(100, pct)}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Stats row */}
            <div className="grid grid-cols-3 gap-2 mt-4 text-center">
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-[10px] text-text-muted">Fastest (Min)</p>
                <p className="text-sm font-bold text-success">{time_to_diagnosis.min_time_seconds.toFixed(1)}s</p>
              </div>
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-[10px] text-text-muted">Median</p>
                <p className="text-sm font-bold text-purple-600 dark:text-purple-400">{time_to_diagnosis.median_time_seconds.toFixed(1)}s</p>
              </div>
              <div className="p-2 rounded-lg bg-surface border border-border">
                <p className="text-[10px] text-text-muted">Slowest (Max)</p>
                <p className="text-sm font-bold text-warning">{time_to_diagnosis.max_time_seconds.toFixed(1)}s</p>
              </div>
            </div>
          </div>

          {(() => {
            // Baseline comes from backend config (MANUAL_TRIAGE_BASELINE_SECONDS); never assumed here.
            const baseline = time_to_diagnosis.manual_baseline_seconds;
            const median = time_to_diagnosis.median_time_seconds;
            const hasComparison = baseline != null && baseline > 0 && time_to_diagnosis.total_diagnosed > 0;
            const pct = hasComparison ? Math.round((1 - median / baseline!) * 1000) / 10 : null;
            return (
              <div className="mt-5 pt-3 border-t border-border space-y-1 text-[11px] text-text-muted">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1">
                    <Sparkles className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400" />
                    Failure → human-confirmed root cause
                  </span>
                  <span className={pct != null && pct >= 0 ? "text-success font-medium" : "text-text-secondary"}>
                    {pct == null
                      ? baseline == null
                        ? "No manual baseline configured"
                        : "No confirmed diagnoses yet"
                      : `${pct >= 0 ? pct + "% faster" : Math.abs(pct) + "% slower"} than the ${Math.round(baseline! / 60)}m manual baseline`}
                  </span>
                </div>
                <div className="flex items-center justify-between font-mono text-[10px]">
                  <span>Automated diagnosis (agent only)</span>
                  <span>
                    {time_to_diagnosis.automated_count
                      ? `median ${(time_to_diagnosis.automated_median_seconds ?? 0).toFixed(1)}s over ${time_to_diagnosis.automated_count}`
                      : "no data"}
                  </span>
                </div>
              </div>
            );
          })()}
        </div>
      </div>
    </div>
  );
}
