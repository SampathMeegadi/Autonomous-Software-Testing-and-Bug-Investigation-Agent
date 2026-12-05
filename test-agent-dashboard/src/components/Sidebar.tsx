import React, { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { api, type LiveActive } from "../api/client";
import {
  MonitorPlay,
  ClipboardList,
  FlaskConical,
  Play,
  ShieldAlert,
  Bug,
  ShieldCheck,
  BarChart3,
  GitCompare,
  Database,
  Terminal,
  Home,
} from "lucide-react";

interface NavItem {
  label: string;
  path: string;
  icon: React.ElementType;
  badge?: string;
  stepNumber: string;
}

const pipelineItems: NavItem[] = [
  {
    label: "Requirements",
    path: "/",
    icon: ClipboardList,
    stepNumber: "01",
  },
  {
    label: "Test Cases",
    path: "/test-cases",
    icon: FlaskConical,
    stepNumber: "02",
  },
  {
    label: "Executions",
    path: "/executions",
    icon: Play,
    stepNumber: "03",
  },
  {
    label: "Investigations",
    path: "/investigations",
    icon: ShieldAlert,
    stepNumber: "04",
  },
  {
    label: "Bug Reports",
    path: "/bug-reports",
    icon: Bug,
    stepNumber: "05",
  },
  {
    label: "Regression Suite",
    path: "/regression",
    icon: ShieldCheck,
    stepNumber: "06",
  },
];

const evaluationItems: NavItem[] = [
  {
    label: "Quality Metrics",
    path: "/metrics",
    icon: BarChart3,
    stepNumber: "07",
  },
  {
    label: "RAG Comparison",
    path: "/compare",
    icon: GitCompare,
    stepNumber: "08",
  },
  {
    label: "Knowledge & Settings",
    path: "/settings",
    icon: Database,
    stepNumber: "09",
  },
];

/** Live runs streaming right now (polled; hidden when none). */
function useActiveLiveRuns(): LiveActive[] {
  const [runs, setRuns] = useState<LiveActive[]>([]);
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const r = await api.getActiveLiveRuns();
        if (!cancelled) setRuns(r);
      } catch {
        if (!cancelled) setRuns([]);
      }
      if (!cancelled) timer = window.setTimeout(poll, 4000);
    };
    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, []);
  return runs;
}

export default function Sidebar() {
  const liveRuns = useActiveLiveRuns();
  return (
    <aside className="flex flex-col w-60 min-h-screen border-r border-border bg-surface shrink-0 select-none">
      {/* ── Platform Header ──────────────────────────────────── */}
      <div className="flex items-center gap-3 px-4 py-4 border-b border-border">
        <div className="flex items-center justify-center w-7 h-7 rounded-md bg-accent text-white shadow-xs">
          <Terminal className="w-4 h-4" />
        </div>
        <div className="leading-tight min-w-0">
          <span className="block text-xs font-semibold text-text-primary tracking-tight truncate">
            Autonomous Testing
          </span>
          <span className="block text-[11px] text-text-muted font-mono truncate">
            Investigation Agent
          </span>
        </div>
      </div>

      {/* ── Navigation Sections ──────────────────────────────── */}
      <div className="flex-1 px-2.5 py-3 space-y-5 overflow-y-auto">
        <NavLink
          to="/home"
          className="group flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-xs font-medium text-text-secondary hover:bg-surface-hover hover:text-text-primary border border-transparent transition-colors duration-150"
        >
          <Home className="w-3.5 h-3.5 shrink-0 text-text-muted group-hover:text-text-primary" />
          <span>Product tour</span>
        </NavLink>
        {liveRuns.map((r) => (
          <NavLink
            key={r.execution_id}
            to={`/live/${r.test_run_id}`}
            title={r.title || "Live test run"}
            className={({ isActive }) =>
              `flex items-center gap-2.5 px-2.5 py-1.5 rounded-md text-xs font-medium border transition-colors duration-150 ${
                isActive ? "bg-accent/15 border-accent/40 text-accent" : "bg-accent/5 border-accent/20 text-accent hover:bg-accent/10"
              }`
            }
          >
            <MonitorPlay className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate flex-1">Live · {r.title || "test run"}</span>
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${r.status === "paused" ? "bg-amber-500" : "bg-current animate-pulse"}`} />
          </NavLink>
        ))}
        {/* Pipeline Section */}
        <div>
          <div className="flex items-center justify-between px-2.5 pb-1.5">
            <span className="text-[10px] font-semibold tracking-wider uppercase text-text-muted font-mono">
              Test Lifecycle
            </span>
            <span className="text-[10px] text-text-muted/60 font-mono">
              01–06
            </span>
          </div>
          <div className="space-y-0.5">
            {pipelineItems.map(({ label, path, icon: Icon, stepNumber }) => (
              <NavLink
                key={path}
                to={path}
                end={path === "/"}
                className={({ isActive }) =>
                  `group flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors duration-150 ${
                    isActive
                      ? "bg-surface-elevated text-text-primary border border-border-strong font-semibold shadow-xs"
                      : "text-text-secondary hover:bg-surface-hover hover:text-text-primary border border-transparent"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <div className="flex items-center gap-2.5 min-w-0">
                      <Icon
                        className={`w-3.5 h-3.5 shrink-0 transition-colors ${
                          isActive
                            ? "text-accent"
                            : "text-text-muted group-hover:text-text-primary"
                        }`}
                      />
                      <span className="truncate">{label}</span>
                    </div>
                    <span
                      className={`text-[10px] font-mono tabular-nums ${
                        isActive
                          ? "text-accent font-semibold"
                          : "text-text-muted/60 group-hover:text-text-muted"
                      }`}
                    >
                      {stepNumber}
                    </span>
                  </>
                )}
              </NavLink>
            ))}
          </div>
        </div>

        {/* Evaluation & Knowledge Section */}
        <div>
          <div className="flex items-center justify-between px-2.5 pb-1.5">
            <span className="text-[10px] font-semibold tracking-wider uppercase text-text-muted font-mono">
              Evaluation & RAG
            </span>
            <span className="text-[10px] text-text-muted/60 font-mono">
              07–09
            </span>
          </div>
          <div className="space-y-0.5">
            {evaluationItems.map(({ label, path, icon: Icon, stepNumber }) => (
              <NavLink
                key={path}
                to={path}
                className={({ isActive }) =>
                  `group flex items-center justify-between px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors duration-150 ${
                    isActive
                      ? "bg-surface-elevated text-text-primary border border-border-strong font-semibold shadow-xs"
                      : "text-text-secondary hover:bg-surface-hover hover:text-text-primary border border-transparent"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <div className="flex items-center gap-2.5 min-w-0">
                      <Icon
                        className={`w-3.5 h-3.5 shrink-0 transition-colors ${
                          isActive
                            ? "text-accent"
                            : "text-text-muted group-hover:text-text-primary"
                        }`}
                      />
                      <span className="truncate">{label}</span>
                    </div>
                    <span
                      className={`text-[10px] font-mono tabular-nums ${
                        isActive
                          ? "text-accent font-semibold"
                          : "text-text-muted/60 group-hover:text-text-muted"
                      }`}
                    >
                      {stepNumber}
                    </span>
                  </>
                )}
              </NavLink>
            ))}
          </div>
        </div>
      </div>

      {/* ── Footer ──────────────────────────────────────────── */}
      <div className="px-3 py-3 border-t border-border bg-surface-elevated/40">
        <div className="flex items-center justify-between text-[11px] text-text-muted">
          <div className="flex items-center gap-1.5 font-mono">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
            <span>staging-env</span>
          </div>
          <span className="font-mono text-[10px]">v0.4.0</span>
        </div>
      </div>
    </aside>
  );
}
