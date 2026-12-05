import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Gauge,
  Globe,
  Loader2,
  MonitorPlay,
  Pause,
  Play,
  ShieldAlert,
  Terminal,
  Users,
  WifiOff,
  XCircle,
} from "lucide-react";
import {
  api,
  openLiveSocket,
  type LiveBox,
  type LiveControl,
  type LiveMessage,
  type LiveStatus,
  type LiveStepInfo,
} from "../api/client";

type StepState = "pending" | "running" | "passed" | "failed";
interface StepView extends LiveStepInfo {
  state: StepState;
  value?: string | null;
  error?: string;
  box?: LiveBox | null;
}
type ConnState = "finding" | "connecting" | "live" | "taken" | "lost" | "denied" | "unavailable" | "closed";
type LogEntry =
  | { kind: "console"; level: string; text: string }
  | { kind: "network"; method: string; url: string; status: number | null; error?: string };

const MAX_LOG = 300;

function shortUrl(url: string): string {
  try {
    const u = new URL(url);
    return u.pathname + u.search;
  } catch {
    return url;
  }
}

export default function LiveRun() {
  const { runId = "" } = useParams();
  const navigate = useNavigate();

  const [status, setStatus] = useState<LiveStatus | null>(null);
  const [conn, setConn] = useState<ConnState>("finding");
  const [frame, setFrame] = useState<string | null>(null);
  const [viewport, setViewport] = useState<{ w: number; h: number }>({ w: 1920, h: 1080 });
  const [engine, setEngine] = useState<string>("");
  const [title, setTitle] = useState<string>("");
  const [steps, setSteps] = useState<StepView[]>([]);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [logTab, setLogTab] = useState<"console" | "network">("console");
  const [paused, setPaused] = useState(false);
  const [autoResumed, setAutoResumed] = useState(false);
  const [slowmo, setSlowmo] = useState<number>(500);
  const [maxPause, setMaxPause] = useState<number>(300);
  const [done, setDone] = useState<Extract<LiveMessage, { type: "done" }> | null>(null);
  const [finalStatus, setFinalStatus] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const executionIdRef = useRef<string | null>(null);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const slowmoTimer = useRef<number | null>(null);

  // ── Find the live execution (generation may still be running) ──
  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const s = await api.getLiveStatus(runId);
        if (cancelled) return;
        setStatus(s);
        if (s.live_test_case_title) setTitle(s.live_test_case_title);
        if (s.execution_id && s.execution_id !== executionIdRef.current) {
          // First live execution, or a NEW start of this run while the page is open: switch to it
          executionIdRef.current = s.execution_id;
          setFrame(null);
          setSteps([]);
          setLogs([]);
          setDone(null);
          setFinalStatus(null);
          setPaused(false);
          setAutoResumed(false);
          setExecutionId(s.execution_id);
          setConn("connecting");
        } else if (!s.enabled) {
          setConn("unavailable");
        } else if (!s.execution_id) {
          const active = ["generating", "running", "ready_to_execute"].includes(s.run_status);
          setConn(s.status === "none" && !active ? "unavailable" : "finding");
        }
      } catch {
        // keep polling through transient errors
      }
      // Keep watching (slowly) so a new start of this run is picked up
      if (!cancelled) timer = window.setTimeout(poll, executionIdRef.current ? 3000 : 1500);
    };
    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [runId]);

  const applyMessage = useCallback((msg: LiveMessage) => {
    switch (msg.type) {
      case "state":
        setPaused(msg.paused);
        if (msg.slowmo_ms != null) setSlowmo(msg.slowmo_ms);
        break;
      case "hello":
        setViewport(msg.viewport);
        setEngine(msg.engine);
        if (msg.title) setTitle(msg.title);
        setMaxPause(msg.max_pause_seconds);
        setSteps((prev) => {
          const known = new Map(prev.map((s) => [s.idx, s]));
          return msg.steps.map((s) => ({ ...s, state: "pending" as StepState, ...(known.get(s.idx) || {}) }));
        });
        break;
      case "frame":
        setFrame(`data:image/jpeg;base64,${msg.data}`);
        break;
      case "step":
        setSteps((prev) => {
          const next = prev.some((s) => s.idx === msg.idx)
            ? prev.map((s) =>
                s.idx === msg.idx
                  ? { ...s, state: msg.state, value: msg.value ?? s.value, error: msg.error, box: msg.box ?? s.box }
                  : // anything before the running step is done
                    msg.state === "running" && s.idx < msg.idx && s.state === "running"
                    ? { ...s, state: "passed" as StepState }
                    : s
              )
            : [...prev, { idx: msg.idx, action: msg.action, description: msg.description, state: msg.state,
                          value: msg.value, error: msg.error, box: msg.box }].sort((a, b) => a.idx - b.idx);
          return next;
        });
        break;
      case "console":
        setLogs((l) => [...l, { kind: "console" as const, level: msg.level, text: msg.text }].slice(-MAX_LOG));
        break;
      case "network":
        setLogs((l) =>
          [...l, { kind: "network" as const, method: msg.method, url: msg.url, status: msg.status, error: msg.error }].slice(-MAX_LOG)
        );
        break;
      case "paused":
        setPaused(true);
        setAutoResumed(false);
        break;
      case "resumed":
        setPaused(false);
        setAutoResumed(msg.reason === "timeout");
        break;
      case "done":
        setDone(msg);
        if (msg.final_status) setFinalStatus(msg.final_status);
        setPaused(false);
        break;
      case "final":
        setFinalStatus(msg.status);
        break;
      case "rejected":
        setConn("taken");
        break;
    }
  }, []);

  // ── Viewer socket (depends only on the execution id: connection-state changes must not reopen/close it) ──
  useEffect(() => {
    if (!executionId) return;
    let ws: WebSocket | null = null;
    let gotDone = false;
    // Open on the next tick: React StrictMode mounts effects twice in development, and the
    // server allows ONE viewer, so a throwaway first socket would make the real one "already watched".
    const timer = window.setTimeout(() => {
      const sock = openLiveSocket(executionId);
      ws = sock;
      wsRef.current = sock;
      sock.onopen = () => setConn((c) => (c === "connecting" ? "live" : c));
      sock.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data) as LiveMessage;
          if (msg.type === "done") gotDone = true;
          applyMessage(msg);
        } catch {
          /* ignore malformed */
        }
      };
      sock.onclose = (ev) => {
        wsRef.current = null;
        if (ev.code === 4409) setConn("taken");
        else if (ev.code === 4401) setConn("denied");
        else if (ev.code === 4404) setConn("unavailable");
        else setConn(gotDone ? "closed" : "lost");
      };
    }, 50);
    return () => {
      window.clearTimeout(timer);
      if (ws) {
        ws.onclose = null;
        ws.close();
      }
    };
  }, [executionId, applyMessage]);

  // ── After the stream is lost, poll until the execution has a result ──
  useEffect(() => {
    if (conn !== "lost" || done) return;
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const s = await api.getLiveStatus(runId);
        if (cancelled) return;
        setStatus(s);
        if (["passed", "failed", "error"].includes(s.status)) {
          setFinalStatus(s.status);
          return;
        }
      } catch {
        /* retry */
      }
      if (!cancelled) timer = window.setTimeout(poll, 2000);
    };
    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [conn, done, runId]);

  const send = (msg: LiveControl) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
  };

  const onSlowmo = (ms: number) => {
    setSlowmo(ms);
    if (slowmoTimer.current) window.clearTimeout(slowmoTimer.current);
    slowmoTimer.current = window.setTimeout(() => send({ type: "slowmo", ms }), 200);
  };

  const failedStep = steps.find((s) => s.state === "failed");
  const runningStep = [...steps].reverse().find((s) => s.state === "running");
  const highlight = done ? failedStep?.box : runningStep?.box;
  const highlightColor = done && failedStep ? "#dc2626" : "#2563eb";
  const consoleLogs = useMemo(() => logs.filter((l) => l.kind === "console"), [logs]);
  const networkLogs = useMemo(() => logs.filter((l) => l.kind === "network"), [logs]);
  const consoleErrors = consoleLogs.filter((l) => l.kind === "console" && (l.level === "error" || l.level === "warning")).length;
  const networkErrors = networkLogs.filter((l) => l.kind === "network" && (l.status == null || l.status >= 400)).length;
  const isActive = conn === "live" && !done;

  const statusPill = (() => {
    if (done) {
      const s = done.status;
      return s === "passed"
        ? { label: "Passed", cls: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/30" }
        : { label: s === "error" ? "Error" : "Failed", cls: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/30" };
    }
    if (paused) return { label: "Paused", cls: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/30" };
    if (conn === "live") return { label: "Live", cls: "bg-accent/10 text-accent border-accent/30" };
    if (status?.status === "generating" || status?.run_status === "generating")
      return { label: "Generating tests", cls: "bg-surface-elevated text-text-secondary border-border" };
    return { label: "Waiting", cls: "bg-surface-elevated text-text-secondary border-border" };
  })();

  return (
    <div className="space-y-4 max-w-7xl mx-auto pb-12">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-border">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <MonitorPlay className="w-5 h-5 text-accent shrink-0" />
            <h1 className="text-xl font-semibold text-text-primary tracking-tight truncate">
              {title || "Live test run"}
            </h1>
            <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border flex items-center gap-1 ${statusPill.cls}`}>
              {isActive && !paused && <span className="w-1.5 h-1.5 rounded-full bg-current animate-pulse" />}
              {statusPill.label}
            </span>
          </div>
          <p className="text-xs text-text-secondary mt-1">
            Watching one test run in a real {engine ? engine.charAt(0).toUpperCase() + engine.slice(1) : "headless"} browser.
            The other approved tests run in the background.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={() => navigate(`/executions?runId=${runId}`)}
            className="px-3 py-1.5 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
          >
            All executions
          </button>
        </div>
      </div>

      {/* Connection notices */}
      {conn === "taken" && (
        <Notice icon={Users} tone="amber" title="Already being watched">
          Someone else is watching this run live. You'll see the result on the Executions page when it finishes.
        </Notice>
      )}
      {conn === "denied" && (
        <Notice icon={ShieldAlert} tone="rose" title="Not authorized">
          Add the API key in Knowledge &amp; Settings to watch live runs from this browser.
        </Notice>
      )}
      {conn === "unavailable" && (
        <Notice icon={AlertTriangle} tone="amber" title="No live test for this run">
          {status && !status.enabled
            ? "Live view is turned off on the server (LIVE_VIEW_ENABLED=false)."
            : "This run wasn't started with a live test. Use “Approve, generate & watch live” in the scenario review."}
        </Notice>
      )}
      {conn === "lost" && !done && (
        <Notice icon={WifiOff} tone="amber" title="Stream lost">
          The test keeps running. {finalStatus ? `It finished: ${finalStatus}.` : "The result will appear when it finishes."}
        </Notice>
      )}
      {autoResumed && !done && (
        <Notice icon={Play} tone="amber" title="Resumed automatically">
          A pause can last at most {Math.round(maxPause / 60)} minutes, so the test carried on.
        </Notice>
      )}

      {/* Result banners */}
      {done && done.status === "passed" && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-between gap-3 text-xs text-emerald-700 dark:text-emerald-400">
          <div className="flex items-center gap-2 font-medium">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>Test passed. All {steps.length} steps completed.</span>
          </div>
          <button onClick={() => navigate(`/executions?runId=${runId}`)} className="font-semibold text-accent hover:underline cursor-pointer">
            View execution
          </button>
        </div>
      )}
      {done && done.status !== "passed" && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-xs text-rose-700 dark:text-rose-400 space-y-2">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2 min-w-0">
              <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="min-w-0">
                <div className="font-semibold">
                  {failedStep ? `Failed at step ${failedStep.idx}: ${failedStep.description}` : "Test failed"}
                </div>
                <div className="font-mono text-[11px] mt-1 whitespace-pre-wrap break-words opacity-90">
                  {failedStep?.error || (done.error || "").split("\n").slice(0, 4).join("\n")}
                </div>
                {done.retrying && (
                  <div className="mt-1 text-text-secondary">
                    Retrying in the background (not shown live)
                    {finalStatus ? ` — final result: ${finalStatus}` : "…"}
                  </div>
                )}
              </div>
            </div>
            {executionId && (
              <button
                onClick={() => navigate(`/investigations?executionId=${executionId}`)}
                className="shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-accent hover:bg-accent-hover text-white font-medium cursor-pointer"
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                Investigate
              </button>
            )}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_320px] gap-4">
        {/* Browser */}
        <div className="rounded-xl border border-border bg-surface overflow-hidden shadow-xs">
          <div className="flex items-center gap-2 px-3 py-2 border-b border-border bg-surface-elevated/60">
            <div className="flex gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-rose-400/70" />
              <span className="w-2.5 h-2.5 rounded-full bg-amber-400/70" />
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-400/70" />
            </div>
            <div className="flex-1 min-w-0 flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-surface border border-border text-[11px] text-text-muted font-mono truncate">
              <Globe className="w-3 h-3 shrink-0" />
              <span className="truncate">{runningStep?.description || failedStep?.description || "—"}</span>
            </div>
          </div>
          <div className="relative bg-black/90" style={{ aspectRatio: `${viewport.w} / ${viewport.h}` }}>
            {!frame && done ? (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-xs text-white/70 text-center px-6">
                <span className="font-semibold text-white/80">This run has finished</span>
                <span>The live picture isn't recorded. Start the run again to watch it.</span>
              </div>
            ) : frame ? (
              <img src={frame} alt="Live browser" className="absolute inset-0 w-full h-full object-contain select-none" draggable={false} />
            ) : (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-xs text-white/70">
                <Loader2 className="w-6 h-6 animate-spin" />
                <span>
                  {conn === "finding"
                    ? status?.status === "generating" || status?.run_status === "generating"
                      ? "Generating tests…"
                      : "Waiting for the test to start…"
                    : "Starting the browser…"}
                </span>
              </div>
            )}
            {frame && highlight && (
              <div
                className="absolute pointer-events-none rounded-md transition-all duration-150"
                style={{
                  left: `${(highlight.x / viewport.w) * 100}%`,
                  top: `${(highlight.y / viewport.h) * 100}%`,
                  width: `${(highlight.width / viewport.w) * 100}%`,
                  height: `${(highlight.height / viewport.h) * 100}%`,
                  boxShadow: `0 0 0 2px ${highlightColor}, 0 0 0 6px ${highlightColor}33`,
                }}
              />
            )}
            {paused && !done && (
              <div className="absolute inset-0 bg-black/40 flex items-center justify-center">
                <span className="px-3 py-1.5 rounded-full bg-black/70 text-white text-xs font-semibold flex items-center gap-1.5">
                  <Pause className="w-3.5 h-3.5" /> Paused
                </span>
              </div>
            )}
          </div>

          {/* Controls */}
          <div className="flex flex-wrap items-center gap-3 px-3 py-2.5 border-t border-border">
            <button
              onClick={() => send({ type: paused ? "resume" : "pause" })}
              disabled={!isActive}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium border transition-colors ${
                isActive ? "border-border bg-surface-elevated hover:bg-surface-hover text-text-primary cursor-pointer" : "border-border text-text-muted opacity-50 cursor-not-allowed"
              }`}
            >
              {paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
              {paused ? "Resume" : "Pause"}
            </button>
            <label className="flex items-center gap-2 text-xs text-text-secondary flex-1 min-w-[200px]">
              <Gauge className="w-3.5 h-3.5 shrink-0" />
              <span className="shrink-0">Slow motion</span>
              <input
                type="range"
                min={0}
                max={2000}
                step={100}
                value={slowmo}
                disabled={!isActive}
                onChange={(e) => onSlowmo(Number(e.target.value))}
                className="flex-1 accent-[var(--color-accent,#2563eb)] disabled:opacity-50"
                aria-label="Delay between steps"
              />
              <span className="font-mono text-[11px] w-12 text-right">{(slowmo / 1000).toFixed(1)}s</span>
            </label>
          </div>
        </div>

        {/* Steps */}
        <div className="rounded-xl border border-border bg-surface shadow-xs flex flex-col min-h-0 lg:max-h-[calc(100vh-220px)]">
          <div className="px-3 py-2 border-b border-border text-xs font-semibold text-text-primary flex items-center justify-between">
            <span>Steps</span>
            <span className="font-mono text-[11px] text-text-muted">
              {steps.filter((s) => s.state === "passed").length}/{steps.length}
            </span>
          </div>
          <ol className="flex-1 overflow-y-auto p-2 space-y-1">
            {steps.length === 0 && <li className="text-xs text-text-muted p-2">Steps appear when the test starts.</li>}
            {steps.map((s) => (
              <li
                key={s.idx}
                className={`flex items-start gap-2 p-2 rounded-md text-xs ${
                  s.state === "running" ? "bg-accent/10" : s.state === "failed" ? "bg-rose-500/10" : ""
                }`}
              >
                <span className="mt-0.5 shrink-0">
                  {s.state === "passed" && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />}
                  {s.state === "failed" && <XCircle className="w-3.5 h-3.5 text-rose-500" />}
                  {s.state === "running" && <Loader2 className="w-3.5 h-3.5 text-accent animate-spin" />}
                  {s.state === "pending" && <Circle className="w-3.5 h-3.5 text-text-muted" />}
                </span>
                <div className="min-w-0">
                  <div className={`${s.state === "pending" ? "text-text-muted" : "text-text-primary"} break-words`}>
                    <span className="font-mono text-[10px] text-text-muted mr-1">{s.idx}</span>
                    {s.description}
                  </div>
                  <div className="text-[10px] text-text-muted font-mono">
                    {s.action}
                    {s.value != null && s.value !== "" && <> · “{s.value}”</>}
                  </div>
                  {s.error && <div className="text-[11px] text-rose-600 dark:text-rose-400 mt-0.5 break-words">{s.error}</div>}
                </div>
              </li>
            ))}
          </ol>
        </div>
      </div>

      {/* Console & network */}
      <div className="rounded-xl border border-border bg-surface shadow-xs">
        <div className="flex items-center gap-1 px-2 pt-2 border-b border-border">
          {(["console", "network"] as const).map((tab) => {
            const count = tab === "console" ? consoleLogs.length : networkLogs.length;
            const errs = tab === "console" ? consoleErrors : networkErrors;
            return (
              <button
                key={tab}
                onClick={() => setLogTab(tab)}
                className={`flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-t-md border-b-2 -mb-px cursor-pointer ${
                  logTab === tab ? "border-accent text-text-primary" : "border-transparent text-text-muted hover:text-text-secondary"
                }`}
              >
                {tab === "console" ? <Terminal className="w-3.5 h-3.5" /> : <Globe className="w-3.5 h-3.5" />}
                <span className="capitalize">{tab}</span>
                <span className="font-mono text-[10px]">({count})</span>
                {errs > 0 && <span className="px-1.5 rounded-full bg-rose-500/15 text-rose-600 dark:text-rose-400 text-[10px] font-semibold">{errs}</span>}
              </button>
            );
          })}
        </div>
        <div className="max-h-56 overflow-y-auto font-mono text-[11px] p-2 space-y-0.5">
          {(logTab === "console" ? consoleLogs : networkLogs).length === 0 && (
            <div className="text-text-muted p-1">Nothing yet.</div>
          )}
          {logTab === "console" &&
            consoleLogs.map((l, i) =>
              l.kind === "console" ? (
                <div key={i} className={`px-1.5 py-0.5 rounded break-words ${
                  l.level === "error" ? "text-rose-600 dark:text-rose-400 bg-rose-500/5" : l.level === "warning" ? "text-amber-600 dark:text-amber-400" : "text-text-secondary"
                }`}>
                  <span className="uppercase text-[9px] mr-2 opacity-70">{l.level}</span>
                  {l.text}
                </div>
              ) : null
            )}
          {logTab === "network" &&
            networkLogs.map((l, i) =>
              l.kind === "network" ? (
                <div key={i} className={`px-1.5 py-0.5 rounded flex gap-2 ${
                  l.status == null || l.status >= 400 ? "text-rose-600 dark:text-rose-400 bg-rose-500/5" : "text-text-secondary"
                }`}>
                  <span className="w-10 shrink-0">{l.status ?? "ERR"}</span>
                  <span className="w-12 shrink-0 opacity-70">{l.method}</span>
                  <span className="truncate" title={l.url}>{shortUrl(l.url)}{l.error ? ` — ${l.error}` : ""}</span>
                </div>
              ) : null
            )}
        </div>
      </div>
    </div>
  );
}

function Notice({
  icon: Icon,
  tone,
  title,
  children,
}: {
  icon: React.ElementType;
  tone: "amber" | "rose";
  title: string;
  children: React.ReactNode;
}) {
  const cls =
    tone === "rose"
      ? "bg-rose-500/10 border-rose-500/20 text-rose-700 dark:text-rose-400"
      : "bg-amber-500/10 border-amber-500/20 text-amber-700 dark:text-amber-400";
  return (
    <div className={`p-3 rounded-lg border text-xs flex items-start gap-2 ${cls}`}>
      <Icon className="w-4 h-4 shrink-0 mt-0.5" />
      <div>
        <div className="font-semibold">{title}</div>
        <div className="mt-0.5 opacity-90">{children}</div>
      </div>
    </div>
  );
}
