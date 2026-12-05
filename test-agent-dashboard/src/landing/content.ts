/** Copy and scene layout for the landing page. Every statement describes real app behaviour. */

export type HotspotKind = "agent" | "safety" | "knowledge" | "llm" | "gate";

export interface Hotspot {
  id: string;
  kind: HotspotKind;
  title: string;
  summary: string;
  details: string[];
  /** where it lives in the dashboard, if anywhere */
  route?: { label: string; path: string };
  position: [number, number, number];
}

const R = 6.2; // track radius
const at = (deg: number, r = R, y = 0): [number, number, number] => {
  const a = (deg * Math.PI) / 180;
  return [Math.cos(a) * r, y, Math.sin(a) * r];
};

/** Station angles around the loop, in pipeline order */
export const STATION_ANGLES = [-90, -30, 30, 90, 150, 210];

export const HOTSPOTS: Hotspot[] = [
  {
    id: "requirement",
    kind: "agent",
    title: "Requirement Agent",
    summary: "Turns a plain-English requirement into test scenarios — or asks you what it means.",
    details: [
      "Writes functional, negative, boundary and security scenarios for the page you name.",
      "Vague wording like “easily” or “fast” stops the run with a clarifying question instead of a guess.",
      "Scenarios cite the knowledge-base documents they were based on, and only documents it actually read.",
    ],
    route: { label: "Requirements", path: "/" },
    position: at(STATION_ANGLES[0]),
  },
  {
    id: "generation",
    kind: "agent",
    title: "Test Generation Agent",
    summary: "Opens the real page, reads its elements, and writes a Playwright test you can review.",
    details: [
      "Selectors come from the live page, each with fallbacks so small UI changes don't break the test.",
      "The model writes a step plan; a deterministic compiler turns it into Python, so the plan can't inject code.",
      "Every file passes a validation gate: no sleeps, no absolute URLs, no secrets, real assertions.",
    ],
    route: { label: "Test Cases", path: "/test-cases" },
    position: at(STATION_ANGLES[1]),
  },
  {
    id: "execution",
    kind: "agent",
    title: "Execution Engine",
    summary: "Runs the test in a headless browser against an approved environment only.",
    details: [
      "Retries a failure before reporting it, and records every attempt — a pass after a fail counts as flaky.",
      "At the moment of failure it saves a screenshot, console errors, failed network requests and the page URL.",
      "Tests never contain a URL; the engine hands them the approved address at run time.",
    ],
    route: { label: "Executions", path: "/executions" },
    position: at(STATION_ANGLES[2]),
  },
  {
    id: "investigation",
    kind: "agent",
    title: "Investigation Agent",
    summary: "Explains why a test failed, cites the evidence, and says how sure it is.",
    details: [
      "Known failure signatures are matched first; the language model is only asked when no rule fits.",
      "Real causes outrank their symptoms: a server error that also hid a button is reported as the server error.",
      "Confidence comes from the evidence and from your past verdicts on the same kind of failure.",
    ],
    route: { label: "Investigations", path: "/investigations" },
    position: at(STATION_ANGLES[3]),
  },
  {
    id: "bugreport",
    kind: "agent",
    title: "Bug Report Agent",
    summary: "Drafts a ticket with steps, expected vs actual behaviour, evidence and an owner.",
    details: [
      "Steps to reproduce come from the scenario that failed, not a generic template.",
      "The owner comes from your OWNERS.yaml rules; with no match it says “Unassigned” rather than guessing.",
      "Nothing is filed anywhere until a person approves the draft.",
    ],
    route: { label: "Bug Reports", path: "/bug-reports" },
    position: at(STATION_ANGLES[4]),
  },
  {
    id: "regression",
    kind: "agent",
    title: "Regression Agent",
    summary: "When a bug is fixed, replays the exact failing test as a permanent check.",
    details: [
      "Uses the stored step plan of the test that caught the bug, so it fails again if the bug returns.",
      "Joins the regression suite only after someone approves it.",
    ],
    route: { label: "Regression Suite", path: "/regression" },
    position: at(STATION_ANGLES[5]),
  },
  {
    id: "supervisor",
    kind: "agent",
    title: "Supervisor",
    summary: "Watches every hand-off and calls a person when something gets stuck.",
    details: [
      "Each step has a timeout and a retry limit.",
      "Every attempt is logged; a step that keeps failing marks the run “Needs human attention” with the reason.",
    ],
    position: [0, 0, 0],
  },
  {
    id: "safety",
    kind: "safety",
    title: "Safety layer",
    summary: "Three locks keep tests away from places they shouldn't touch.",
    details: [
      "Allow-list: tests run only against environments an admin approved; production domains can be blocked outright.",
      "Runtime guard: a test that drifts to another site fails immediately.",
      "Code gate: generated code is checked for dangerous calls, destructive SQL and secrets before it is saved.",
    ],
    route: { label: "Knowledge & Settings", path: "/settings" },
    position: at(STATION_ANGLES[2], R, 0),
  },
  {
    id: "knowledge",
    kind: "knowledge",
    title: "Knowledge base",
    summary: "Your app's flows, test accounts, standards and past bugs — scoped to the site under test.",
    details: [
      "Documents declare which site they describe, so knowledge about one app never leaks into another.",
      "A document edited after indexing is flagged as possibly stale.",
    ],
    route: { label: "Knowledge & Settings", path: "/settings" },
    position: [-2.6, 0, -2.2],
  },
  {
    id: "llm",
    kind: "llm",
    title: "Language model chain",
    summary: "Cloud providers first, a local Ollama model last — and no fake output if all are down.",
    details: [
      "If a provider is rate-limited or down, the next one is tried automatically.",
      "When none can answer, you get a clear “model unavailable” message and can retry the run.",
    ],
    position: [0, 5.6, 0],
  },
  {
    id: "gate-scenarios",
    kind: "gate",
    title: "You approve scenarios",
    summary: "No test is written for a scenario you haven't approved.",
    details: ["Edit or reject any scenario first; only approved ones reach test generation."],
    route: { label: "Requirements", path: "/" },
    position: at(-60),
  },
  {
    id: "gate-rootcause",
    kind: "gate",
    title: "You confirm uncertain diagnoses",
    summary: "A low-confidence root cause can't become a bug report until a person confirms it.",
    details: ["Your verdict also teaches the system how much to trust that kind of diagnosis next time."],
    route: { label: "Investigations", path: "/investigations" },
    position: at(120),
  },
  {
    id: "gate-bug",
    kind: "gate",
    title: "You approve bug reports",
    summary: "Drafts stay drafts until someone signs off with their name.",
    details: ["Rejected reports count toward the false-positive rate on the metrics page."],
    route: { label: "Bug Reports", path: "/bug-reports" },
    position: at(180),
  },
  {
    id: "gate-regression",
    kind: "gate",
    title: "You approve regression tests",
    summary: "A replayed test joins the permanent suite only with your approval.",
    details: ["Rejected regression tests can never be run as part of the suite."],
    route: { label: "Regression Suite", path: "/regression" },
    position: at(240),
  },
];

export const LLM_PROVIDERS = ["Groq", "Gemini", "OpenRouter", "OpenAI", "Ollama"];

export interface RunStep {
  title: string;
  caption: string;
  screen: { kind: "text" | "list" | "code" | "attempts" | "diagnosis" | "ticket" | "pass"; lines: string[] };
  ms: number;
}

/** An illustrative run against the bundled Demo Shop. */
export const RUN_STEPS: RunStep[] = [
  {
    title: "Describe the behaviour",
    caption: "You type a requirement and pick an approved environment.",
    screen: {
      kind: "text",
      lines: [
        "Users log in at /login with username and password. Valid credentials open the account page; a wrong password shows the documented error.",
        "Target: http://localhost:8080/login",
      ],
    },
    ms: 3200,
  },
  {
    title: "Get scenarios",
    caption: "The Requirement Agent proposes scenarios grounded in the Demo Shop docs.",
    screen: {
      kind: "list",
      lines: [
        "Functional · Successful login with valid credentials",
        "Negative · Login with wrong password",
        "Negative · Login with unknown username",
        "Boundary · Empty username and password",
        "Security · SQL-injection text in username",
      ],
    },
    ms: 3000,
  },
  {
    title: "Approve",
    caption: "You approve the scenarios you want automated.",
    screen: { kind: "list", lines: ["✓ Successful login with valid credentials", "✓ Login with wrong password"] },
    ms: 2200,
  },
  {
    title: "Generate the test",
    caption: "The agent reads the live login page and writes a reviewable test.",
    screen: {
      kind: "code",
      lines: [
        "open_path(self.driver, '/login')",
        "find_and_type(driver, {'id': 'username', …}, 'alice')",
        "find_and_type(driver, {'id': 'password', …}, 'Wonderland#1')",
        "find_and_click(driver, {'id': 'login-button', …})",
        "assert 'welcome back, alice!' in text.lower()",
      ],
    },
    ms: 3200,
  },
  {
    title: "Run it",
    caption: "The engine retries once, then keeps the evidence from the failing page.",
    screen: {
      kind: "attempts",
      lines: ["#1 failed · 4.1s", "#2 failed · 3.9s", "screenshot · console · network → HTTP 500 /account"],
    },
    ms: 3000,
  },
  {
    title: "Read the diagnosis",
    caption: "The Investigation Agent names the cause and shows why.",
    screen: {
      kind: "diagnosis",
      lines: [
        "Server error: GET /account → HTTP 500",
        "Confidence 91 — network and log evidence agree",
        "Owner: Identity Team (OWNERS.yaml, /account)",
      ],
    },
    ms: 3200,
  },
  {
    title: "Approve the bug",
    caption: "You sign off the draft; once the fix ships you mark it fixed.",
    screen: { kind: "ticket", lines: ["[Server error] Successful login with valid credentials", "Approved by you · Fixed"] },
    ms: 2600,
  },
  {
    title: "Keep it fixed",
    caption: "The failing test is replayed as a regression test and, after your approval, passes.",
    screen: { kind: "pass", lines: ["Regression: Successful login with valid credentials", "passed · 4.6s"] },
    ms: 3000,
  },
];
