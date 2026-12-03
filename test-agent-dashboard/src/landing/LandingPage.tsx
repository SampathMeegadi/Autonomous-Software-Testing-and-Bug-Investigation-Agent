import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { HOTSPOTS, RUN_STEPS, type Hotspot } from "./content";
import { markLandingSeen, safeNextPath } from "./session";
import "./landing.css";

const PipelineScene = lazy(() => import("./PipelineScene"));


/** Tour order: the pipeline in sequence, with each human gate where it happens. */
const TOUR = [
  "requirement", "gate-scenarios", "knowledge", "generation", "execution", "safety",
  "investigation", "gate-rootcause", "bugreport", "gate-bug", "regression", "gate-regression",
  "supervisor", "llm",
];

function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const on = () => setReduced(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return reduced;
}

function kindLabel(h: Hotspot) {
  return { agent: "Agent", safety: "Safety", knowledge: "Knowledge", llm: "Models", gate: "Human approval" }[h.kind];
}

/* ── Explore panel ──────────────────────────────────────────────────── */

function ExplorePanel({ spot, onClose, onStep, position }: {
  spot: Hotspot | null;
  onClose: () => void;
  onStep: (dir: 1 | -1) => void;
  position: string;
}) {
  if (!spot) return null;
  return (
    <div className={`lp-panel kind-${spot.kind}`} role="region" aria-live="polite" aria-label={spot.title}>
      <div className="lp-panel__top">
        <span className="lp-kind">{kindLabel(spot)}</span>
        <span className="lp-panel__pos">{position}</span>
        <button type="button" className="lp-icon-btn" onClick={onClose} aria-label="Back to overview">✕</button>
      </div>
      <h3>{spot.title}</h3>
      <p className="lp-panel__summary">{spot.summary}</p>
      <ul>
        {spot.details.map((d) => <li key={d}>{d}</li>)}
      </ul>
      <div className="lp-panel__nav">
        <button type="button" className="lp-btn lp-btn--ghost" onClick={() => onStep(-1)}>Previous</button>
        <button type="button" className="lp-btn lp-btn--ghost" onClick={() => onStep(1)}>Next</button>
        {spot.route && (
          <Link className="lp-link" to={spot.route.path}>Open {spot.route.label}</Link>
        )}
      </div>
    </div>
  );
}

/* ── Simulated run ──────────────────────────────────────────────────── */

function RunScreen({ index }: { index: number }) {
  const step = RUN_STEPS[index];
  const { kind, lines } = step.screen;
  if (kind === "text") {
    return (
      <div className="lp-screen__body">
        <p className="lp-typed" key={index}>{lines[0]}</p>
        <p className="lp-muted">{lines[1]}</p>
      </div>
    );
  }
  if (kind === "code") {
    return (
      <pre className="lp-screen__code" key={index}>
        {lines.map((l, i) => <span key={i} style={{ animationDelay: `${i * 220}ms` }}>{l}{"\n"}</span>)}
      </pre>
    );
  }
  if (kind === "attempts") {
    return (
      <div className="lp-screen__body" key={index}>
        <span className="lp-chip is-fail">{lines[0]}</span>
        <span className="lp-chip is-fail">{lines[1]}</span>
        <p className="lp-evidence">{lines[2]}</p>
      </div>
    );
  }
  if (kind === "diagnosis") {
    return (
      <div className="lp-screen__body" key={index}>
        <p className="lp-strong">{lines[0]}</p>
        <div className="lp-meter" aria-label="Confidence 91 out of 100"><span style={{ width: "91%" }} /></div>
        <p className="lp-muted">{lines[1]}</p>
        <p className="lp-muted">{lines[2]}</p>
      </div>
    );
  }
  if (kind === "ticket") {
    return (
      <div className="lp-screen__body" key={index}>
        <div className="lp-ticket">
          <p className="lp-strong">{lines[0]}</p>
          <span className="lp-chip is-human">{lines[1]}</span>
        </div>
      </div>
    );
  }
  if (kind === "pass") {
    return (
      <div className="lp-screen__body" key={index}>
        <p className="lp-strong">{lines[0]}</p>
        <span className="lp-chip is-pass">{lines[1]}</span>
      </div>
    );
  }
  return (
    <ul className="lp-screen__list" key={index}>
      {lines.map((l, i) => {
        const [cat, rest] = l.includes(" · ") ? l.split(" · ") : ["", l];
        return (
          <li key={l} style={{ animationDelay: `${i * 160}ms` }}>
            {cat && <span className="lp-cat">{cat}</span>}
            <span>{rest}</span>
          </li>
        );
      })}
    </ul>
  );
}

function SimulatedRun({ reducedMotion }: { reducedMotion: boolean }) {
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const timer = useRef<number | null>(null);
  const atEnd = index >= RUN_STEPS.length - 1;
  // Playback stops by itself on the last step; no state update needed for that.
  const isPlaying = playing && !atEnd;

  useEffect(() => {
    if (!isPlaying) return;
    timer.current = window.setTimeout(() => setIndex((i) => i + 1), RUN_STEPS[index].ms * (reducedMotion ? 1.5 : 1));
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [isPlaying, index, reducedMotion]);

  const play = () => {
    if (atEnd) setIndex(0);
    setPlaying(true);
  };

  return (
    <div className="lp-run">
      <ol className="lp-run__steps">
        {RUN_STEPS.map((s, i) => (
          <li key={s.title} className={i === index ? "is-current" : i < index ? "is-done" : ""}>
            <button type="button" onClick={() => { setPlaying(false); setIndex(i); }} aria-current={i === index ? "step" : undefined}>
              <span className="lp-run__num">{i + 1}</span>
              <span>
                <span className="lp-run__title">{s.title}</span>
                <span className="lp-run__caption">{s.caption}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
      <div className="lp-screen">
        <div className="lp-screen__bar">
          <span className="lp-screen__dots" aria-hidden="true"><i /><i /><i /></span>
          <span>Step {index + 1} of {RUN_STEPS.length}: {RUN_STEPS[index].title}</span>
        </div>
        <RunScreen index={index} />
        <div className="lp-screen__controls">
          {isPlaying ? (
            <button type="button" className="lp-btn" onClick={() => setPlaying(false)}>Pause</button>
          ) : (
            <button type="button" className="lp-btn" onClick={play}>
              {atEnd ? "Replay the run" : index === 0 ? "Play the run" : "Resume"}
            </button>
          )}
          <div className="lp-progress" aria-hidden="true">
            <span style={{ width: `${((index + 1) / RUN_STEPS.length) * 100}%` }} />
          </div>
        </div>
        <p className="lp-footnote">Illustration of a typical run against the bundled Demo Shop, not live data.</p>
      </div>
    </div>
  );
}

/* ── Page ───────────────────────────────────────────────────────────── */

export default function LandingPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  // Return to the dashboard page that was opened (if any), else Requirements
  const openDashboard = () => navigate(safeNextPath(params.get("next")));
  const reducedMotion = usePrefersReducedMotion();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    markLandingSeen();
    document.documentElement.classList.add("lp-light");
    return () => document.documentElement.classList.remove("lp-light");
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedId(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const spot = useMemo(() => HOTSPOTS.find((h) => h.id === selectedId) ?? null, [selectedId]);
  const step = useCallback((dir: 1 | -1) => {
    setSelectedId((cur) => {
      const i = cur ? TOUR.indexOf(cur) : -1;
      const next = (i + dir + TOUR.length) % TOUR.length;
      return TOUR[i === -1 && dir === -1 ? TOUR.length - 1 : next];
    });
  }, []);
  const position = spot ? `${TOUR.indexOf(spot.id) + 1} / ${TOUR.length}` : "";

  return (
    <div className="lp">
      <header className="lp-header">
        <a className="lp-brand" href="#top">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="3.5" r="2" /><circle cx="19.4" cy="16.2" r="2" /><circle cx="4.6" cy="16.2" r="2" /></svg>
          Autonomous Testing Agent
        </a>
        <nav aria-label="Page sections">
          <a href="#explore">Explore</a>
          <a href="#run">How a run works</a>
        </nav>
        <button type="button" className="lp-btn" onClick={openDashboard}>Open dashboard</button>
      </header>

      <main id="top">
        <section className={`lp-hero ${spot ? "is-focused" : ""}`} id="explore" aria-labelledby="lp-title">
          <div className="lp-hero__scene">
            <Suspense fallback={<div className="lp-scene-loading">Loading the 3D pipeline…</div>}>
              <PipelineScene selectedId={selectedId} onSelect={setSelectedId} reducedMotion={reducedMotion} />
            </Suspense>
          </div>

          <div className="lp-hero__copy" aria-hidden={spot ? true : undefined}>
            <h1 id="lp-title">Software testing that shows its work.</h1>
            <p className="lp-lede">
              Write what your web app should do. A team of agents writes the tests, runs them in a real browser,
              explains every failure with evidence, and turns fixed bugs into permanent checks. You approve each
              step that matters.
            </p>
            <div className="lp-hero__actions">
              <button type="button" className="lp-btn lp-btn--lg" onClick={openDashboard} tabIndex={spot ? -1 : 0}>
                Open dashboard
              </button>
              <button type="button" className="lp-btn lp-btn--ghost lp-btn--lg" onClick={() => step(1)} tabIndex={spot ? -1 : 0}>
                Take the guided tour
              </button>
            </div>
          </div>

          <aside className="lp-hero__panel">
            <ExplorePanel spot={spot} onClose={() => setSelectedId(null)} onStep={step} position={position} />
          </aside>

          <div className="lp-hero__bar">
            <dl className="lp-facts">
              <div><dt>6 agents</dt><dd>plus a supervisor</dd></div>
              <div><dt>4 approvals</dt><dd>made by people</dd></div>
              <div><dt>3 safety locks</dt><dd>before production</dd></div>
            </dl>
            <p className="lp-hint">
              {spot ? "Press Esc for the full view" : "Drag to orbit, scroll to zoom, click any part to learn what it does"}
            </p>
            <div className="lp-legend" aria-hidden="true">
              <span><i className="sw-ink" />Agents</span>
              <span><i className="sw-blue" />Safety and knowledge</span>
              <span><i className="sw-amber" />Your approvals</span>
            </div>
          </div>
        </section>

        <section className="lp-why" aria-labelledby="lp-why-title">
          <h2 id="lp-why-title">Why it exists</h2>
          <div className="lp-why__grid">
            <div>
              <h3>Evidence before opinion</h3>
              <p>Every diagnosis quotes the log lines, console errors and network responses it relies on. Claims the evidence doesn't contain are dropped.</p>
            </div>
            <div>
              <h3>Nothing invented</h3>
              <p>Tests come from the live page and your own documentation. When no model can answer, the app says so instead of filling the gap with a template.</p>
            </div>
            <div>
              <h3>People decide</h3>
              <p>Scenarios, uncertain root causes, bug reports and regression tests all wait for a named person to approve them.</p>
            </div>
          </div>
        </section>

        <section className="lp-section" id="run" aria-labelledby="lp-run-title">
          <div className="lp-section__head">
            <h2 id="lp-run-title">How a run works</h2>
            <p>One requirement, from a sentence to a guarded fix. Press play, or pick any step.</p>
          </div>
          <SimulatedRun reducedMotion={reducedMotion} />
        </section>

        <section className="lp-cta" aria-labelledby="lp-cta-title">
          <h2 id="lp-cta-title">Ready to describe your first requirement?</h2>
          <button type="button" className="lp-btn lp-btn--lg" onClick={openDashboard}>Open dashboard</button>
        </section>
      </main>

      <footer className="lp-footer">
        <p>Autonomous Testing &amp; Bug Investigation Agent. Open it again any time with Product tour in the dashboard.</p>
      </footer>
    </div>
  );
}
