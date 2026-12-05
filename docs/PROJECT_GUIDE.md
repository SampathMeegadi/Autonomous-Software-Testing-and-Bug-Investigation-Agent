# Project Guide — Autonomous Software Testing & Bug Investigation Agent

This guide explains the whole project in simple English: what it does, how each part works,
what is already built, what is not built yet, and what we plan to build next.

If you only have five minutes, read sections 1, 2 and 3.

---

## Contents

1. [What this project is](#1-what-this-project-is)
2. [The three programs you run](#2-the-three-programs-you-run)
3. [What happens when you test a requirement (step by step)](#3-what-happens-when-you-test-a-requirement-step-by-step)
4. [The agents (the "workers" inside the backend)](#4-the-agents-the-workers-inside-the-backend)
5. [The live view (watching the browser)](#5-the-live-view-watching-the-browser)
6. [RAG and the knowledge base](#6-rag-and-the-knowledge-base)
7. [RAG Comparison page](#7-rag-comparison-page)
8. [AI providers (where the "AI" comes from)](#8-ai-providers-where-the-ai-comes-from)
9. [Safety rules](#9-safety-rules)
10. [Dashboard pages](#10-dashboard-pages)
11. [Quality checks: metrics, flaky tests, mutation testing](#11-quality-checks-metrics-flaky-tests-mutation-testing)
12. [How to run it](#12-how-to-run-it)
13. [How the project itself is tested](#13-how-the-project-itself-is-tested)
14. [Folder map](#14-folder-map)
15. [What is NOT built yet (current limits)](#15-what-is-not-built-yet-current-limits)
16. [Proposed systems (future work)](#16-proposed-systems-future-work)
17. [Frequently asked questions](#17-frequently-asked-questions)
18. [Glossary](#18-glossary)

---

## 1. What this project is

Testing a website by hand is slow and repetitive. A QA engineer must:

1. read a requirement ("users can log in with a username and password"),
2. think of test cases (correct login, wrong password, empty fields, locked account …),
3. write automation code for each test,
4. run the tests,
5. when a test fails, read logs and screenshots to find out *why*,
6. write a bug report,
7. after the bug is fixed, add a test so it never comes back.

This project uses AI **agents** to do most of that work automatically. A human stays in control
at the important points: approving test cases, approving bug reports and approving regression tests.

**In one line:** you write a requirement → the system writes and runs browser tests → it explains
failures and drafts bug reports → you approve.

---

## 2. The three programs you run

The project is made of three separate programs. Each one is a server that keeps running, so
each needs its own terminal window.

| Program | Folder | Address | What it is |
|---|---|---|---|
| **Backend** (the agent) | `backend/` | `http://localhost:8000` | The brain. Runs the AI agents, generates and runs tests, stores results in a database. |
| **Dashboard** (the screen) | `test-agent-dashboard/` | `http://localhost:5173` | The website you click in. It only talks to the backend. |
| **Target app** (the thing being tested) | `target_app/` | `http://localhost:8080` | A small demo web shop (login, register, products, cart). It exists only so the agent has something to test. |

```
   You ──► Dashboard (5173) ──► Backend (8000) ──► opens a real browser ──► Target website (8080 or any allowed site)
```

**Important:**

- The backend and the target app are *different* programs. Never start the backend on port 8080.
- You only need the target app when you test the demo shop. If you test a real website that is
  already online (for example a staging server), that website is the target and you run only the
  backend and the dashboard.

---

## 3. What happens when you test a requirement (step by step)

1. **You write a requirement** on the *Requirements* page, plus the page address to test
   (for example `http://localhost:8080/login`).
2. **Requirement Agent** checks the requirement is clear. If it is vague ("the page should be fast"),
   it asks you clarifying questions. Then it writes **scenarios** — short test ideas such as
   "Successful login", "Wrong password", "Username too long (21 characters)", "SQL injection attempt".
3. **You review the scenarios.** You can edit, approve or reject each one. You may also pick
   **one** scenario to *watch live*.
4. **Test Generation Agent** opens the real page in a browser, reads the form fields and buttons,
   and asks the AI for a **step plan** (navigate → type → click → check). The plan is turned into
   Python test code by fixed, safe rules (the AI never writes code directly).
5. **Execution Engine** runs all tests in a real browser (Playwright). Up to three run at the same
   time. Failed tests are retried to detect flaky tests.
6. **Evidence** is captured for every failure: screenshot, page URL, console errors and failed
   network requests.
7. **Investigation Agent** studies the evidence and explains the failure (for example
   "selector not found", "server error 500", "assertion mismatch"), with a confidence score.
8. **Bug Report Agent** drafts a bug report (title, steps, expected vs actual, evidence, owner team).
   **You approve or reject it.**
9. **Regression Agent** — after the bug is fixed — creates a regression test from the failing test,
   so the bug is checked forever. **You approve it.**

Every step is supervised: it has a time limit, limited retries, an audit log and, if it keeps failing,
it stops and asks a human ("needs human").

---

## 4. The agents (the "workers" inside the backend)

| Agent | File | What it does in simple words |
|---|---|---|
| Supervisor | `backend/agents/supervisor.py` | The manager. Runs each step with a timeout and retries, logs everything, and calls a human when something keeps failing. |
| Requirement Agent | `backend/agents/requirement_agent.py` | Reads the requirement, catches vague words, writes test scenarios. |
| Test Generation Agent | `backend/agents/test_generation_agent.py` | Looks at the real web page, makes a step plan, turns it into test code, checks the code is safe. |
| Execution Engine | `backend/execution/runner.py` | Runs the tests in a browser, retries, records every attempt. |
| Investigation Agent | `backend/agents/investigation_agent.py` | Finds the cause of a failure. First uses fixed rules (fast and reliable); only uses AI when no rule matches. Gives a confidence score. |
| Bug Report Agent | `backend/agents/bug_report_agent.py` | Writes the bug report. The owning team comes from `backend/OWNERS.yaml` — it never guesses. |
| Regression Agent | `backend/agents/regression_agent.py` | Re-uses the failing test's plan as a permanent regression test. |

**Self-healing locators:** every element in a test has 1–3 ways to find it (id, name, CSS, XPath …).
If the first way breaks because the page changed, the next one is tried automatically.

---

## 5. The live view (watching the browser)

Normally tests run invisibly ("headless"). The live view lets you **watch one test** in the dashboard
while it runs.

- In scenario review, choose **Watch live** on one scenario and click **Approve, generate & watch live**.
- The dashboard shows the browser picture (5–10 frames per second), the list of steps with the
  current element outlined, console and network logs, a **Pause** button (max 5 minutes) and a
  **slow-motion** slider.
- The other approved tests run in the background at the same time.
- If the test fails, the picture freezes on the failing screen and shows an **Investigate** button.
  Automatic retries are not shown live.
- Passwords are always shown as `••••`.
- Only one person can watch a live run. Nothing is recorded — when the run ends, the picture is gone.

Technical: the test process sends pictures to the backend over a WebSocket, and the backend forwards
them to the dashboard over another WebSocket (`backend/live/hub.py`, `backend/api/live_routes.py`,
`backend/execution/live.py`).

---

## 6. RAG and the knowledge base

### What is RAG?

**RAG = Retrieval-Augmented Generation.** Before the AI answers, the system *looks up* the most
relevant notes from a document library and puts them into the AI's question. This way the AI uses
**real facts about your application** (real test accounts, real error messages, real rules) instead
of guessing.

### Is it predefined?

**Yes — today the knowledge base is predefined.** The project ships with 11 sample documents in
`backend/rag/corpus/`, written when the project was built:

| File | Contains | Used for site |
|---|---|---|
| `demo_shop_app_flow.md` | Pages, selectors, test accounts, error messages, limits | Demo shop (`localhost:8080`) |
| `demo_shop_past_bug_001.md`, `…_002.md` | Past bug write-ups | Demo shop |
| `saucedemo_app_flow.md`, `saucedemo_coding_standards.md`, `saucedemo_past_bug_001–005.md` | Same kinds of notes | saucedemo.com |
| `general_testing_standards.md` | General QA rules | Every site |

You did not give these documents — they are sample data for the two demo sites.

### How it works

1. When the backend starts, it reads every `.md` file in `backend/rag/corpus/`.
2. It cuts each file into small pieces called **chunks** (about 28 chunks today).
3. Each chunk is turned into a list of numbers (an "embedding") that represents its meaning, and is
   stored in a local vector database (ChromaDB, folder `backend/rag/chroma_data/`).
4. When an agent needs knowledge, it searches for the chunks closest in meaning to its question,
   **only from documents whose `applies_to` matches the site being tested** (plus general documents).
5. Those chunks are added to the AI prompt.

If a document changes, it is re-indexed automatically at the next start.

### Where RAG is used

| Agent | What it looks up |
|---|---|
| Requirement Agent | Business rules and limits, to write correct scenarios |
| Test Generation Agent | Selectors, test accounts, exact error messages |
| Investigation Agent | Similar past bugs ("Similar past bugs: demo_shop_past_bug_002.md") |
| Bug Report Agent | Context and related history |

### What happens for a NEW application with no documents?

Only `general_testing_standards.md` applies. The agents then work only from what they see on the
page. This still works, but the AI may guess things it cannot see — test accounts, exact error
wording, hidden rules — so more tests fail for the wrong reason.

### Should users upload documentation about their application / requirements?

**Yes, it is strongly recommended.** Good documents make the tests much more accurate. Useful content:

- test accounts (username / password / state, e.g. "locked")
- business rules and limits ("username 3–20 characters", "max 5 items in cart")
- exact error and success messages
- page flow ("after login the user lands on /account")
- known past bugs

**How to add a document today** (there is no upload button yet — see section 16):

1. Create a Markdown file in `backend/rag/corpus/`, for example `myshop_app_flow.md`.
2. Start it with a small header:

   ```markdown
   ---
   doc_type: app_flow            # app_flow | coding_standards | past_bug | general
   applies_to: https://staging.myshop.com
   ---
   # My Shop — Application Flows
   ...your notes...
   ```

3. Restart the backend. The file is indexed automatically.

**Never put real production passwords in these files** — use test accounts only.

---

## 7. RAG Comparison page

This page is an **evaluation tool**. It runs the same question twice — once **with** the knowledge
base and once **without** — and shows both answers side by side. It proves whether RAG actually
helps (for example: "with RAG the test used the real account `alice`; without RAG it invented
`testuser / password123`"). It does not change your tests.

---

## 8. AI providers (where the "AI" comes from)

The backend can use several AI services and switches automatically if one is down or rate-limited
(`backend/llm/providers.yaml`):

- Cloud: Groq, Google Gemini, OpenRouter, OpenAI (set their keys in `backend/.env`).
- Local: Ollama (a model on your own computer) as the last resort.

If **no** provider works, AI steps return "LLM unavailable" and the run waits for a human.
The system never invents fake results.

Sensitive values are removed from text before it is sent to an AI provider (`backend/llm/redactor.py`).

---

## 9. Safety rules

- **Allow-list:** tests may only run against sites listed in `ALLOWED_TEST_ENVIRONMENTS`
  (`backend/.env`). Production domains can be blocked permanently.
- **Tests cannot leave the approved site.** If a click takes the browser to another site, the test fails.
- **Generated code is checked** before it is saved: no file access, no shell commands, no arbitrary
  JavaScript, no absolute URLs.
- **Humans approve** scenarios, bug reports and regression tests.
- **API key** is required for callers that are not on the same machine.

---

## 10. Dashboard pages

| Page | Purpose |
|---|---|
| Requirements | Enter a requirement, review / approve scenarios, start generation |
| Test Cases | See the generated test code and its step plan |
| Executions | Every test run: status, attempts, logs, screenshot |
| Live (`/live/<runId>`) | Watch one test in the browser while it runs |
| Investigations | Why a test failed, with evidence and confidence |
| Bug Reports | Draft bug reports to approve, edit or reject |
| Regression Suite | Regression tests created from fixed bugs |
| Quality Metrics | Pass rates, flaky tests, diagnosis accuracy, mutation score |
| RAG Comparison | With-knowledge vs without-knowledge results |
| Knowledge & Settings | Knowledge-base status, allowed test environments, settings |

---

## 11. Quality checks: metrics, flaky tests, mutation testing

- **Flaky test:** a test that sometimes passes and sometimes fails without any code change. The
  system tracks each test's flake rate across runs.
- **Investigation accuracy:** when a human confirms or rejects a diagnosis, it is recorded, and future
  confidence scores are adjusted.
- **Mutation testing:** the system makes small deliberate bugs ("mutants") in the demo shop's code and
  checks whether the generated tests catch them. The percentage caught is the **mutation score** — it
  shows how strong the tests really are. (Only works for the bundled demo shop, because it needs the
  app's source code.)

---

## 12. How to run it

Use **one** Python virtual environment for everything (the commands below use `backend\venv`).

**First time only:**

```powershell
cd backend
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env      # then edit .env: AI keys, allowed environments
cd ..\test-agent-dashboard
npm install
```

**Every time — three terminals:**

Terminal 1 — backend (port 8000):

```powershell
cd backend
venv\Scripts\python.exe main.py
```

Terminal 2 — demo target app (port 8080, only needed for the demo shop):

```powershell
cd target_app
..\backend\venv\Scripts\python.exe -m uvicorn app:app --port 8080
```

Terminal 3 — dashboard (port 5173):

```powershell
cd test-agent-dashboard
npm run dev
```

Open `http://localhost:5173`.

**Common mistakes:**

| Symptom | Cause | Fix |
|---|---|---|
| `ERR_CONNECTION_REFUSED` on `localhost:8080` | Target app not running | Start terminal 2 |
| Tests get "404 Not Found" on `/login` | The backend was started on 8080 instead of the target app | Stop it; start the target app on 8080 |
| "address already in use" | Something already runs on that port | Stop the other program first |
| `No module named playwright` | The backend runs from a venv without the packages | Install requirements into the venv you actually use |
| Live view stays on "Generating tests…" | Backend started with plain `uvicorn --reload` restarts on every new test file | Start it with `python main.py` |

---

## 13. How the project itself is tested

```powershell
venv\Scripts\python.exe -m pytest           # from the repository root
```

About 250 automated tests. They use a **fake AI** (`backend/llm/fake.py`) so they are free,
fast and give the same result every time, and a real headless browser against the demo shop.
`pytest -m live` runs against real AI providers.

---

## 14. Folder map

```
backend/
  agents/            the AI agents (section 4)
  api/               HTTP + WebSocket endpoints used by the dashboard
  execution/         browser, test code generation, test runner, live streaming, mutation testing
  live/              in-memory hub for the live view
  llm/               AI provider routing, fake AI for tests, redaction
  rag/               knowledge base: corpus/ (documents), ingest, search
  db/                database models (SQLite by default)
  generated_tests/   test files written by the agent
  OWNERS.yaml        which team owns which part of the app (for bug reports)
target_app/          demo web shop used as the test target
test-agent-dashboard/  React dashboard
deploy/nginx.conf    reverse-proxy config for a deployed server
tests/               the project's own test suite
CONTRACT.md          API specification
PRD.md               product requirements document
```

---

## 15. What is NOT built yet (current limits)

| Limit | What it means today |
|---|---|
| One requirement at a time | Each run is one requirement + one page address, typed or pasted by hand. |
| No requirements document upload | You cannot upload a Word/PDF/Excel spec and test everything in it. |
| No knowledge upload button | Knowledge documents are added by copying Markdown files into `backend/rag/corpus/` and restarting. |
| Knowledge base is predefined | Only the two demo sites have real knowledge. New apps get general rules only. |
| No requirement → test traceability report | You cannot yet see "requirement REQ-12 → 8 tests → 7 passed". |
| No shared login setup | Pages behind a login must include the login steps inside each test. |
| Live view: one viewer, nothing recorded | A finished run cannot be replayed. |
| File uploads in tests | Steps that upload files are not supported yet. |
| Single backend worker | The live view keeps state in memory, so run one backend process. |

---

## 16. Proposed systems (future work)

### 16.1 Requirements document import (bulk testing)

**Problem:** large applications have hundreds of requirements; typing them one by one does not scale.

**Proposal:**

1. **Upload** a requirements document (Word, PDF, Excel, Markdown or text).
2. **Split** it into separate requirements — by IDs like `REQ-001`, else by headings, else by AI.
   The user checks the list.
3. **Map each requirement to a page** (e.g. "Login" → `/login`, "Cart" → `/cart`). The agent suggests
   pages from the site's links; the user confirms.
4. **Generate scenarios for all requirements**, with bulk review: approve all, approve per requirement,
   or approve by category (functional, boundary, security).
5. **Run everything** in the background (live view still available for one test).
6. **Traceability matrix report:** every requirement → its tests → pass/fail → linked investigations
   and bug reports.

**Things to decide first:** review effort for 1,000+ scenarios, shared login, test data that must
not collide, AI cost and time (progress, stop/resume), and re-testing only changed requirements when
a new document version is uploaded.

### 16.2 Knowledge upload in the dashboard

An **Upload** button on *Knowledge & Settings*: upload app docs, past bug reports or the requirements
document itself; choose the site it applies to; it is indexed immediately (no restart). The same
requirements document from 16.1 would then also feed the knowledge base, so tests use the spec's own
rules and messages.

### 16.3 Shared login ("authenticated session")

Store test accounts once per site and log in once before the tests, instead of repeating login steps
in every test.

### 16.4 One-click start

A single script that opens the backend, target app and dashboard in their own windows, using one
virtual environment.

### 16.5 Others

- Replay of finished live runs (optional recording).
- File-upload steps in generated tests.
- Integration with issue trackers (Jira, GitHub Issues) for approved bug reports.
- Scheduled regression runs (e.g. nightly).

---

## 17. Frequently asked questions

**Do I have to type every requirement by hand?**
Today, yes — one requirement per run (each one still produces many tests automatically).
Bulk import is proposal 16.1.

**Is RAG predefined?**
Yes, today it contains sample documents for the two demo sites only. You can add your own Markdown
files (section 6). An upload button is proposal 16.2.

**Should users upload documentation about their requirements and application?**
Yes. Without it the AI must guess accounts, messages and rules it cannot see on the page.

**Does it work without any AI key?**
The pipeline needs at least one AI provider (cloud key or local Ollama). Without one, AI steps stop
and wait for a human. The project's own test suite uses a fake AI and needs no key.

**Can it test any website?**
Any website you add to the allow-list and are allowed to test — normally a local or staging server,
never production.

**Why does a test sometimes fail even though the app is fine?**
Usually because the AI guessed something it could not see (an account, a message), or because the
browser itself blocked a form (e.g. an email field rejecting "invalid-email" before it reaches the
server). Adding knowledge documents and reviewing scenarios reduces this.

---

## 18. Glossary

| Word | Meaning |
|---|---|
| Agent | A program step that uses AI (plus fixed rules) to do one job, e.g. write scenarios |
| Scenario | A short test idea in plain words ("Wrong password shows an error") |
| Test case | The generated, runnable test code for one scenario |
| Execution | One run of a test case (may include several retry attempts) |
| Headless | A browser that runs without a visible window |
| Playwright | The browser automation library used to run tests |
| Selector / locator | The rule used to find an element on a page (id, CSS, XPath …) |
| RAG | Looking up relevant documents and adding them to the AI's question |
| Chunk | A small piece of a knowledge document |
| Embedding | Numbers representing the meaning of a text, used for similarity search |
| Flaky test | A test that passes and fails randomly |
| Regression test | A test that makes sure a fixed bug does not come back |
| Mutation score | How many deliberately injected bugs the tests catch |
| Allow-list | The list of websites tests are permitted to run against |
| Supervisor | The component that runs each step with time limits, retries and human escalation |
