import React, { useState, useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import {
  Search,
  ClipboardList,
  GitCompare,
  FlaskConical,
  Play,
  ShieldAlert,
  Bug,
  ShieldCheck,
  BarChart3,
  Settings,
  Sun,
  Moon,
  Terminal,
  Sparkles,
} from "lucide-react";
import { useTheme } from "../context/useTheme";

interface CommandItem {
  id: string;
  category: "Navigation" | "Workflow Actions" | "System";
  title: string;
  subtitle?: string;
  icon: React.ElementType;
  shortcut?: string;
  action: () => void;
}

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({ isOpen, onClose }) => {
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const commands: CommandItem[] = [
    {
      id: "nav-tour",
      category: "Navigation",
      title: "Product tour",
      subtitle: "Interactive 3D overview of how the platform works",
      icon: Sparkles,
      action: () => navigate("/home"),
    },
    // Workflow Pipeline
    {
      id: "nav-req",
      category: "Navigation",
      title: "Requirements Workspace",
      subtitle: "Ingest natural-language requirements & scenario gate",
      icon: ClipboardList,
      shortcut: "G R",
      action: () => navigate("/"),
    },
    {
      id: "nav-compare",
      category: "Navigation",
      title: "RAG Comparison Matrix",
      subtitle: "Baseline vs knowledge-grounded test scenarios",
      icon: GitCompare,
      shortcut: "G C",
      action: () => navigate("/compare"),
    },
    {
      id: "nav-test-cases",
      category: "Navigation",
      title: "Test Cases Workbench",
      subtitle: "Automated test scripts & self-healing selectors",
      icon: FlaskConical,
      shortcut: "G T",
      action: () => navigate("/test-cases"),
    },
    {
      id: "nav-executions",
      category: "Navigation",
      title: "Test Executions & Observability",
      subtitle: "Run timeline, retries, failure traces & screenshots",
      icon: Play,
      shortcut: "G E",
      action: () => navigate("/executions"),
    },
    {
      id: "nav-investigations",
      category: "Navigation",
      title: "Forensic Investigations",
      subtitle: "Rule signature matching & AI root-cause analysis",
      icon: ShieldAlert,
      shortcut: "G I",
      action: () => navigate("/investigations"),
    },
    {
      id: "nav-bugs",
      category: "Navigation",
      title: "Bug Reports & Human Review",
      subtitle: "Defect review gate, approval & regression sync",
      icon: Bug,
      shortcut: "G B",
      action: () => navigate("/bug-reports"),
    },
    {
      id: "nav-regression",
      category: "Navigation",
      title: "Regression Suite & Mutations",
      subtitle: "Release quality gate & mutant kill tracking",
      icon: ShieldCheck,
      shortcut: "G S",
      action: () => navigate("/regression"),
    },
    {
      id: "nav-metrics",
      category: "Navigation",
      title: "Quality & Evaluation Metrics",
      subtitle: "PRD §8 benchmarks, coverage, accuracy & diagnosis time",
      icon: BarChart3,
      shortcut: "G M",
      action: () => navigate("/metrics"),
    },
    {
      id: "nav-settings",
      category: "Navigation",
      title: "System & Knowledge Base",
      subtitle: "RAG vector collection status, indexer & staleness",
      icon: Settings,
      shortcut: "G ,",
      action: () => navigate("/settings"),
    },

    // Actions
    {
      id: "act-create-req",
      category: "Workflow Actions",
      title: "New Requirement Ingestion",
      subtitle: "Draft a fresh testing requirement specification",
      icon: Sparkles,
      action: () => {
        navigate("/");
        setTimeout(() => {
          document.getElementById("requirement-input")?.focus();
        }, 100);
      },
    },
    {
      id: "act-inspect-failures",
      category: "Workflow Actions",
      title: "Filter Failed Executions",
      subtitle: "Jump to failed test runs requiring attention",
      icon: Terminal,
      action: () => navigate("/executions"),
    },
    {
      id: "act-theme",
      category: "System",
      title: `Switch Theme to ${theme === "dark" ? "Light Mode" : "Dark Mode"}`,
      subtitle: "Toggle visual interface appearance",
      icon: theme === "dark" ? Sun : Moon,
      action: toggleTheme,
    },
  ];

  const filtered = commands.filter((c) => {
    if (!query.trim()) return true;
    const q = query.toLowerCase();
    return (
      c.title.toLowerCase().includes(q) ||
      (c.subtitle && c.subtitle.toLowerCase().includes(q)) ||
      c.category.toLowerCase().includes(q)
    );
  });

  const handleClose = () => {
    setQuery("");
    setSelectedIndex(0);
    onClose();
  };

  useEffect(() => {
    if (isOpen) {
      const timer = setTimeout(() => inputRef.current?.focus(), 50);
      return () => clearTimeout(timer);
    }
  }, [isOpen]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!isOpen) return;

      if (e.key === "Escape") {
        e.preventDefault();
        setQuery("");
        setSelectedIndex(0);
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIndex((prev) => (prev + 1) % Math.max(1, filtered.length));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIndex((prev) => (prev - 1 + filtered.length) % Math.max(1, filtered.length));
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (filtered[selectedIndex]) {
          filtered[selectedIndex].action();
          setQuery("");
          setSelectedIndex(0);
          onClose();
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, filtered, selectedIndex, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-20 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-xs transition-opacity"
        onClick={handleClose}
      />

      {/* Modal Dialog */}
      <div className="relative w-full max-w-xl bg-surface border border-border-strong rounded-xl shadow-2xl overflow-hidden z-10 animate-in fade-in duration-150">
        {/* Search Input Bar */}
        <div className="flex items-center px-4 py-3.5 border-b border-border gap-3">
          <Search className="w-4 h-4 text-text-muted shrink-0" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            aria-label="Search commands or destinations"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            placeholder="Type a command or search workflow..."
            className="flex-1 bg-transparent text-sm text-text-primary placeholder:text-text-muted focus:outline-none"
          />
          <kbd className="hidden sm:inline-flex items-center gap-0.5 px-2 py-0.5 text-[10px] font-mono text-text-muted bg-surface-elevated border border-border rounded">
            ESC
          </kbd>
        </div>

        {/* Results List */}
        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
          {filtered.length === 0 ? (
            <div className="py-8 text-center text-xs text-text-muted">
              No matching commands or destinations found.
            </div>
          ) : (
            filtered.map((item, idx) => {
              const isSelected = idx === selectedIndex;
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  onClick={() => {
                    item.action();
                    onClose();
                  }}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-left transition-colors cursor-pointer ${
                    isSelected
                      ? "bg-surface-elevated text-text-primary border border-border"
                      : "text-text-secondary hover:text-text-primary border border-transparent"
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`flex items-center justify-center w-7 h-7 rounded-md shrink-0 ${
                        isSelected ? "bg-accent/15 text-accent" : "bg-surface-elevated text-text-muted"
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                    </div>
                    <div className="truncate">
                      <div className="text-xs font-medium text-text-primary truncate">
                        {item.title}
                      </div>
                      {item.subtitle && (
                        <div className="text-[11px] text-text-muted truncate">
                          {item.subtitle}
                        </div>
                      )}
                    </div>
                  </div>

                  {item.shortcut && (
                    <kbd className="hidden sm:inline-flex px-1.5 py-0.5 text-[10px] font-mono text-text-muted bg-surface border border-border rounded shrink-0">
                      {item.shortcut}
                    </kbd>
                  )}
                </button>
              );
            })
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-4 py-2 border-t border-border bg-surface-elevated text-[11px] text-text-muted">
          <div className="flex items-center gap-3">
            <span>
              Navigate <kbd className="font-mono">↑↓</kbd>
            </span>
            <span>
              Select <kbd className="font-mono">↵</kbd>
            </span>
          </div>
          <span>Engineering Command Center</span>
        </div>
      </div>
    </div>
  );
};
