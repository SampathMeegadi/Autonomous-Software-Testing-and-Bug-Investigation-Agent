import React, { useState, useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  Search,
  Sun,
  Moon,
  ChevronRight,
  Compass,
} from "lucide-react";
import { useTheme } from "../context/useTheme";
import { api, type HealthResponse } from "../api/client";

interface AppHeaderProps {
  onOpenCommandPalette: () => void;
}

const routeTitles: Record<string, { category: string; title: string }> = {
  "/": { category: "Pipeline", title: "Requirements Workspace" },
  "/compare": { category: "Knowledge", title: "RAG Comparison Matrix" },
  "/test-cases": { category: "Pipeline", title: "Test Cases Workbench" },
  "/executions": { category: "Pipeline", title: "Executions & Observability" },
  "/investigations": { category: "Pipeline", title: "Forensic Root-Cause Analysis" },
  "/bug-reports": { category: "Pipeline", title: "Defect Tracking & Human Gate" },
  "/regression": { category: "Pipeline", title: "Regression Suite & Gate" },
  "/metrics": { category: "Evaluation", title: "Quality & Evaluation Metrics" },
  "/settings": { category: "System", title: "Knowledge Infrastructure & Settings" },
};

export const AppHeader: React.FC<AppHeaderProps> = ({ onOpenCommandPalette }) => {
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [isHealthy, setIsHealthy] = useState<boolean>(true);

  useEffect(() => {
    let mounted = true;
    const checkHealth = async () => {
      try {
        const h = await api.health();
        if (mounted) {
          setHealth(h);
          setIsHealthy(h.status === "healthy");
        }
      } catch {
        if (mounted) {
          setIsHealthy(false);
        }
      }
    };

    checkHealth();
    const interval = setInterval(checkHealth, 30000);
    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, []);

  const currentRoute = routeTitles[location.pathname] || {
    category: "Platform",
    title: "Engineering Workspace",
  };

  const isMac = typeof navigator !== "undefined" && navigator.platform.toUpperCase().indexOf("MAC") >= 0;

  return (
    <header className="sticky top-0 z-30 flex items-center justify-between h-14 px-6 border-b border-border bg-surface/80 backdrop-blur-md shrink-0">
      {/* ── Left: Breadcrumb ────────────────────────────────────── */}
      <div className="flex items-center gap-2 text-xs">
        <span className="font-medium text-text-muted">{currentRoute.category}</span>
        <ChevronRight className="w-3.5 h-3.5 text-text-muted opacity-50" />
        <span className="font-semibold text-text-primary tracking-tight">
          {currentRoute.title}
        </span>
      </div>

      {/* ── Right: Command Trigger + Status + Theme Toggle ──────── */}
      <div className="flex items-center gap-3">
        {/* Always-available way back to the landing page */}
        <Link
          to={location.pathname === "/" ? "/home" : `/home?next=${encodeURIComponent(location.pathname + location.search)}`}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-colors shadow-xs"
          title="Open the interactive overview of how the platform works"
        >
          <Compass className="w-3.5 h-3.5" />
          <span>Product tour</span>
        </Link>

        {/* Quick Search Button */}
        <button
          onClick={onOpenCommandPalette}
          className="flex items-center gap-2 px-3 py-1.5 rounded-lg border border-border bg-surface-elevated hover:bg-surface-hover text-text-secondary hover:text-text-primary transition-colors text-xs cursor-pointer group"
          title="Open Command Palette"
        >
          <Search className="w-3.5 h-3.5 text-text-muted group-hover:text-text-primary" />
          <span className="text-text-muted group-hover:text-text-secondary">Search or jump to...</span>
          <kbd className="hidden sm:inline-flex items-center gap-0.5 px-1.5 py-0.5 text-[10px] font-mono text-text-muted bg-surface border border-border rounded">
            {isMac ? "⌘K" : "Ctrl+K"}
          </kbd>
        </button>

        <div className="h-4 w-px bg-border" />

        {/* Live System Engine Status */}
        <div
          className="flex items-center gap-2 px-2.5 py-1 rounded-md text-[11px] font-medium border border-border bg-surface-elevated"
          title={health ? `API ${health.version} - ${health.status}` : "Connecting to engine"}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              isHealthy ? "bg-emerald-500 animate-pulse" : "bg-rose-500"
            }`}
          />
          <span className="text-text-secondary hidden md:inline">
            {isHealthy ? "Engine Active" : "Engine Offline"}
          </span>
          {health?.version && (
            <span className="font-mono text-text-muted text-[10px]">
              v{health.version}
            </span>
          )}
        </div>

        {/* Theme Toggle */}
        <button
          onClick={toggleTheme}
          className="flex items-center justify-center w-8 h-8 rounded-lg border border-border bg-surface-elevated hover:bg-surface-hover text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
          title={`Switch to ${theme === "dark" ? "Light Mode" : "Dark Mode"}`}
          aria-label="Toggle visual theme"
        >
          {theme === "dark" ? (
            <Sun className="w-4 h-4 text-amber-400" />
          ) : (
            <Moon className="w-4 h-4 text-text-secondary" />
          )}
        </button>
      </div>
    </header>
  );
};
