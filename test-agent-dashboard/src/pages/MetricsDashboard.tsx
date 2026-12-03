import { useEffect, useState, useCallback } from "react";
import {
  BarChart3,
  RefreshCw,
  AlertTriangle,
  X,
} from "lucide-react";
import { api, type AllMetrics } from "../api/client";
import { MetricsCharts } from "../components/MetricsCharts";
import { LoadingState } from "../components/LoadingState";
import { EmptyState } from "../components/EmptyState";

export default function MetricsDashboard() {
  const [metrics, setMetrics] = useState<AllMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMetrics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAllMetrics();
      setMetrics(data);
    } catch (e: any) {
      setError(e.message ?? "Failed to load evaluation metrics");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .getAllMetrics()
      .then((data) => {
        if (!cancelled) {
          setMetrics(data);
          setError(null);
        }
      })
      .catch((e: any) => {
        if (!cancelled) setError(e.message ?? "Failed to load evaluation metrics");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return <LoadingState message="Computing system quality and evaluation metrics..." />;
  }

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl font-semibold text-text-primary tracking-tight">
            System Quality & Evaluation Metrics
          </h1>
          <p className="text-xs text-text-secondary mt-0.5">
            Empirical telemetry on scenario-to-test coverage, mutation resilience, root-cause accuracy, and diagnosis latency.
          </p>
        </div>
        <button
          onClick={fetchMetrics}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh Metrics</span>
        </button>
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

      {/* ── Content ────────────────────────────────────────── */}
      {metrics ? (
        <MetricsCharts metrics={metrics} />
      ) : (
        <EmptyState
          icon={BarChart3}
          title="No Metrics Computed"
          description="Execute test runs and forensic investigations to generate quality benchmarks."
          actionText="Refresh Metrics"
          onAction={fetchMetrics}
        />
      )}
    </div>
  );
}
