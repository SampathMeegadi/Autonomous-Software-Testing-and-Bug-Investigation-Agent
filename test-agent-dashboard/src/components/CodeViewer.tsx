import React, { useState } from "react";
import {
  Copy,
  Check,
  FileCode,
  Layers,
  ShieldCheck,
  Zap,
  CheckCircle2,
  Sliders,
} from "lucide-react";
import type { SelectorInfo } from "../api/client";

interface CodeViewerProps {
  code: string;
  language?: string;
  title?: string;
  maxHeight?: string;
  selectors?: SelectorInfo[];
  executionLogs?: string | null;
  executionStatus?: string | null;
}

export const CodeViewer: React.FC<CodeViewerProps> = ({
  code,
  language = "python",
  title,
  maxHeight = "550px",
  selectors = [],
  executionLogs = null,
  executionStatus = null,
}) => {
  const [copied, setCopied] = useState(false);
  const [activeTab, setActiveTab] = useState<"code" | "locators">("code");
  const [selectedElementFilter, setSelectedElementFilter] = useState<string | null>(null);
  const [simulatedFallbacks, setSimulatedFallbacks] = useState<Record<string, boolean>>({});

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const toggleSimulateFallback = (elementName: string) => {
    setSimulatedFallbacks((prev) => ({
      ...prev,
      [elementName]: !prev[elementName],
    }));
  };

  // Helper to determine locator strategy and fallback status per element
  const getElementLocatorDetails = (sel: SelectorInfo) => {
    const rawPrimary = sel.primary || "";
    let strategy = "CSS";
    let selectorVal = rawPrimary;

    if (rawPrimary.includes("By.ID")) {
      strategy = "ID";
      selectorVal = rawPrimary.replace(/.*By\.ID,\s*["']?/, "").replace(/["']?\)$/, "");
    } else if (rawPrimary.includes("By.NAME")) {
      strategy = "Name";
      selectorVal = rawPrimary.replace(/.*By\.NAME,\s*["']?/, "").replace(/["']?\)$/, "");
    } else if (rawPrimary.includes("By.CSS_SELECTOR")) {
      strategy = "CSS";
      selectorVal = rawPrimary.replace(/.*By\.CSS_SELECTOR,\s*["']?/, "").replace(/["']?\)$/, "");
    } else if (rawPrimary.includes("By.XPATH")) {
      strategy = "XPath";
      selectorVal = rawPrimary.replace(/.*By\.XPATH,\s*["']?/, "").replace(/["']?\)$/, "");
    } else if (rawPrimary.startsWith("#")) {
      strategy = "ID";
    }

    // Check if fallback was triggered from execution logs or simulation
    const nameLower = sel.name.toLowerCase();
    const hasLogFallback =
      executionLogs &&
      (executionLogs.toLowerCase().includes(`self-healed '${nameLower}'`) ||
        executionLogs.toLowerCase().includes(`fallback`) && executionLogs.toLowerCase().includes(nameLower));

    const isSimulated = !!simulatedFallbacks[sel.name];
    const fallbackTriggered = isSimulated || !!hasLogFallback;

    // Strategy used: if fallback triggered, strategy changes to first fallback
    let strategyUsed = strategy;
    let fallbackDetails = "Primary Strategy Succeeded (No Fallback Triggered)";

    if (fallbackTriggered) {
      const firstFallback = sel.fallbacks?.[0] || "By.NAME";
      if (firstFallback.includes("NAME")) strategyUsed = "Name (Fallback #1)";
      else if (firstFallback.includes("CSS")) strategyUsed = "CSS (Fallback #2)";
      else if (firstFallback.includes("XPATH")) strategyUsed = "XPath (Fallback #3)";
      else strategyUsed = "Self-Healed Fallback";

      fallbackDetails = `Fallback Triggered: Primary ${strategy} failed → Self-healed via ${strategyUsed}`;
    }

    return {
      strategy,
      strategyUsed,
      selectorVal,
      fallbackTriggered,
      fallbackDetails,
    };
  };

  // Syntax highlight Python tokens
  const highlightPythonLine = (line: string): React.ReactNode => {
    const commentIndex = line.indexOf("#");
    let codePart = line;
    let commentPart = "";
    if (commentIndex !== -1) {
      codePart = line.slice(0, commentIndex);
      commentPart = line.slice(commentIndex);
    }

    const tokenRegex =
      /(@[a-zA-Z0-9_.]+)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(\b(?:def|class|import|from|return|with|as|try|except|finally|raise|assert|if|elif|else|while|for|in|and|or|not|is|None|True|False|self|yield|lambda|pass)\b)|(\b\d+\b)|([a-zA-Z_][a-zA-Z0-9_]*(?=\())/g;

    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    let match: RegExpExecArray | null;

    while ((match = tokenRegex.exec(codePart)) !== null) {
      if (match.index > lastIndex) {
        parts.push(codePart.slice(lastIndex, match.index));
      }

      const [, decorator, str, keyword, num, func] = match;

      if (decorator) {
        parts.push(
          <span key={match.index} className="text-amber-400 font-medium">
            {decorator}
          </span>
        );
      } else if (str) {
        parts.push(
          <span key={match.index} className="text-emerald-300">
            {str}
          </span>
        );
      } else if (keyword) {
        parts.push(
          <span key={match.index} className="text-indigo-400 font-semibold">
            {keyword}
          </span>
        );
      } else if (num) {
        parts.push(
          <span key={match.index} className="text-cyan-300">
            {num}
          </span>
        );
      } else if (func) {
        parts.push(
          <span key={match.index} className="text-yellow-200">
            {func}
          </span>
        );
      }

      lastIndex = tokenRegex.lastIndex;
    }

    if (lastIndex < codePart.length) {
      parts.push(codePart.slice(lastIndex));
    }

    if (commentPart) {
      parts.push(
        <span key="comment" className="text-zinc-500 italic">
          {commentPart}
        </span>
      );
    }

    return parts;
  };

  const lines = code ? code.split("\n") : [];

  return (
    <div className="rounded-xl border border-border bg-[#0d1017] overflow-hidden text-sm font-mono shadow-xl">
      {/* Header bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between px-4 py-2.5 bg-[#161a23] border-b border-border text-xs text-text-secondary gap-2">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setActiveTab("code")}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                activeTab === "code"
                  ? "bg-accent text-white shadow-sm"
                  : "text-text-muted hover:text-text-primary hover:bg-surface"
              }`}
            >
              <FileCode className="w-3.5 h-3.5" />
              <span>Code View</span>
              <span className="text-[10px] opacity-75">({lines.length} lines)</span>
            </button>

            {selectors.length > 0 && (
              <button
                id="locator-strategies-tab-btn"
                onClick={() => setActiveTab("locators")}
                className={`flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  activeTab === "locators"
                    ? "bg-accent text-white shadow-sm"
                    : "text-text-muted hover:text-text-primary hover:bg-surface"
                }`}
              >
                <Layers className="w-3.5 h-3.5 text-cyan-400" />
                <span>Locator Strategies</span>
                <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 text-cyan-300 text-[10px]">
                  {selectors.length} Elements
                </span>
              </button>
            )}
          </div>
          {title && (
            <span className="hidden md:inline-block text-[11px] text-text-muted font-mono truncate max-w-xs">
              {title}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {executionStatus && (
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider border ${
                executionStatus === "passed"
                  ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                  : "bg-rose-500/15 text-rose-300 border-rose-500/30"
              }`}
            >
              {executionStatus}
            </span>
          )}
          {selectors.length > 0 && activeTab === "code" && (
            <span className="text-[11px] text-cyan-400 font-mono flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>{language.toUpperCase()} · Self-Healing Active</span>
            </span>
          )}
          <button
            onClick={handleCopy}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-surface border border-border hover:bg-surface-hover hover:text-text-primary transition-colors cursor-pointer text-xs"
            title="Copy code"
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 text-success" />
                <span className="text-success font-medium">Copied!</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5 text-text-muted" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* ── Sub-bar: Per-Element Locator Strategy & Fallback Tracker (Requirement 3) ── */}
      {selectors.length > 0 && (
        <div className="bg-[#121622] px-4 py-3 border-b border-border/70 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold text-text-muted uppercase tracking-wider flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-cyan-400" />
              <span>Element Locator Strategy & Fallback Status (FR6)</span>
            </span>
            <span className="text-[10px] text-text-muted">
              Click element to highlight code · Use toggle to simulate fallback healing
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {selectors.map((sel, idx) => {
              const details = getElementLocatorDetails(sel);
              const isSelected = selectedElementFilter === sel.name;
              return (
                <div
                  key={idx}
                  onClick={() =>
                    setSelectedElementFilter(isSelected ? null : sel.name)
                  }
                  className={`p-2.5 rounded-xl border text-xs cursor-pointer transition-all ${
                    isSelected
                      ? "border-accent bg-accent/10 shadow-sm"
                      : details.fallbackTriggered
                      ? "border-amber-500/40 bg-amber-500/[0.04]"
                      : "border-border/80 bg-surface hover:border-border-active"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1 mb-1.5">
                    <span className="font-bold text-text-primary capitalize flex items-center gap-1">
                      <span>{sel.name}</span>
                    </span>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleSimulateFallback(sel.name);
                      }}
                      title="Simulate fallback trigger"
                      className={`text-[10px] px-1.5 py-0.5 rounded border transition-colors flex items-center gap-1 cursor-pointer ${
                        details.fallbackTriggered
                          ? "bg-amber-500/20 text-amber-300 border-amber-500/40"
                          : "bg-surface border-border text-text-muted hover:text-text-primary"
                      }`}
                    >
                      <Sliders className="w-2.5 h-2.5" />
                      <span>{details.fallbackTriggered ? "Reset" : "Test Fallback"}</span>
                    </button>
                  </div>

                  {/* Strategy Used */}
                  <div className="flex items-center gap-1 text-[11px] text-text-secondary">
                    <span className="text-text-muted">Strategy Used:</span>
                    <span className="font-mono text-cyan-300 font-semibold">
                      {details.strategyUsed}
                    </span>
                  </div>

                  {/* Fallback Status Badge */}
                  <div className="mt-1.5 pt-1.5 border-t border-border/40 flex items-center justify-between">
                    <span className="text-[10px] text-text-muted">Fallback Triggered?</span>
                    {details.fallbackTriggered ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/15 text-amber-300 border border-amber-500/30">
                        <Zap className="w-2.5 h-2.5 text-amber-400" />
                        <span>YES (Self-Healed)</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                        <CheckCircle2 className="w-2.5 h-2.5 text-emerald-400" />
                        <span>NO (Primary Used)</span>
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ── Main View (Tab Switchable) ────────────────────────── */}
      {activeTab === "code" ? (
        <div
          className="overflow-auto p-4 leading-6 select-text"
          style={{ maxHeight }}
        >
          <table className="w-full border-collapse">
            <tbody>
              {lines.map((line, idx) => {
                const isHighlighted =
                  selectedElementFilter &&
                  line.toLowerCase().includes(selectedElementFilter.toLowerCase());
                return (
                  <tr
                    key={idx}
                    className={`transition-colors ${
                      isHighlighted
                        ? "bg-accent/15 border-l-2 border-accent"
                        : "hover:bg-white/[0.02]"
                    }`}
                  >
                    <td className="w-10 pr-4 text-right text-zinc-600 select-none text-xs font-mono align-top">
                      {idx + 1}
                    </td>
                    <td className="text-zinc-200 whitespace-pre font-mono text-[13px] break-all">
                      {highlightPythonLine(line)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        /* Locators Tab View */
        <div className="p-6 space-y-4" style={{ maxHeight, overflowY: "auto" }}>
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold text-text-primary uppercase tracking-wide">
              Self-Healing Locator Architecture (Priority: ID → Name → CSS → XPath)
            </h3>
            <span className="text-[11px] text-text-muted">
              Enforced by execution/locators.py (FR6)
            </span>
          </div>

          <div className="space-y-3">
            {selectors.map((sel, idx) => {
              const details = getElementLocatorDetails(sel);
              return (
                <div
                  key={idx}
                  className="p-4 rounded-xl border border-border bg-surface space-y-3 text-xs"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-text-primary capitalize text-sm">
                      {sel.name}
                    </span>
                    {details.fallbackTriggered ? (
                      <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-amber-500/20 text-amber-300 border border-amber-500/40 flex items-center gap-1.5">
                        <Zap className="w-3.5 h-3.5 text-amber-400" />
                        <span>Fallback Triggered (Self-Healed)</span>
                      </span>
                    ) : (
                      <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 flex items-center gap-1.5">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                        <span>Primary Strategy Active (No Fallback)</span>
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
                    <div className="p-3 rounded-lg bg-[#0d1017] border border-border/60">
                      <span className="text-[10px] text-text-muted uppercase block mb-1">
                        Primary Locator ({details.strategy})
                      </span>
                      <span className="text-cyan-300">{sel.primary}</span>
                    </div>

                    <div className="p-3 rounded-lg bg-[#0d1017] border border-border/60">
                      <span className="text-[10px] text-text-muted uppercase block mb-1">
                        Fallback Chain
                      </span>
                      <span className="text-zinc-300">
                        {sel.fallbacks && sel.fallbacks.length > 0
                          ? sel.fallbacks.join(" → ")
                          : "None configured"}
                      </span>
                    </div>
                  </div>

                  <div className="text-[11px] text-text-secondary bg-[#10141f] p-2.5 rounded-lg border border-border/40">
                    <strong className="text-text-primary">Resolution verdict: </strong>
                    {details.fallbackDetails}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
};
