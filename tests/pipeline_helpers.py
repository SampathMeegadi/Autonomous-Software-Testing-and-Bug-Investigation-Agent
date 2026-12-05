"""Shared builders for the PRD test-plan suite (tests/)."""

from __future__ import annotations

from db.models import Execution, Investigation, Scenario, TestCase, TestRun

# ── Step plans for the bundled Demo Shop (target_app/) ─────────────
# Relative paths only: the Execution Engine supplies the origin at run time.

VALID_LOGIN_PLAN = {
    "steps": [
        {"action": "navigate", "description": "login page", "value": "/login"},
        # primary id is deliberately stale → exercises the self-healing fallback (FR6)
        {"action": "type", "description": "username", "value": "alice", "timeout": 3,
         "strategies": [{"by": "id", "value": "user-name-renamed"}, {"by": "css", "value": "[data-test='username']"}]},
        {"action": "type", "description": "password", "value": "Wonderland#1",
         "strategies": [{"by": "id", "value": "password"}]},
        {"action": "click", "description": "login button", "strategies": [{"by": "id", "value": "login-button"}]},
        {"action": "assert_url_contains", "description": "account page", "value": "/account"},
        {"action": "assert_text_contains", "description": "welcome message", "value": "Welcome back, alice!",
         "strategies": [{"by": "css", "value": "[data-test='welcome-message']"}]},
    ],
    "final_assertion_note": "welcome message shown",
}

WRONG_PASSWORD_PLAN = {
    "steps": [
        {"action": "navigate", "value": "/login"},
        {"action": "type", "description": "username", "value": "bob", "strategies": [{"by": "id", "value": "username"}]},
        {"action": "type", "description": "password", "value": "nope", "strategies": [{"by": "id", "value": "password"}]},
        {"action": "click", "description": "login button", "strategies": [{"by": "id", "value": "login-button"}]},
        {"action": "assert_text_contains", "description": "login error", "value": "Invalid username or password.",
         "strategies": [{"by": "css", "value": "[data-test='login-error']"}]},
    ],
}

# Expects a message the app never shows → deterministic assertion failure
WRONG_EXPECTATION_PLAN = {
    "steps": [
        {"action": "navigate", "value": "/login"},
        {"action": "assert_text_contains", "description": "page heading", "value": "Sign in to Galaxy Portal",
         "strategies": [{"by": "css", "value": "[data-test='page-title']"}], "timeout": 3},
    ],
}

# Every locator strategy is wrong → selector failure listing all strategies
BROKEN_SELECTOR_PLAN = {
    "steps": [
        {"action": "navigate", "value": "/login"},
        {"action": "click", "description": "missing submit button", "timeout": 2,
         "strategies": [{"by": "id", "value": "does-not-exist"}, {"by": "css", "value": "[data-test='nope']"}]},
        {"action": "assert_element_present", "strategies": [{"by": "tag", "value": "body"}]},
    ],
}

# Navigates to a page that returns HTTP 404 → network evidence
NOT_FOUND_PLAN = {
    "steps": [
        {"action": "navigate", "value": "/this-page-does-not-exist"},
        {"action": "assert_element_present", "description": "heading", "timeout": 2,
         "strategies": [{"by": "css", "value": "[data-test='page-title']"}]},
    ],
}

LOGIN_DOM = {
    "status": "ok",
    "url": "/login",
    "title": "Log in · Demo Shop",
    "headings": ["Log in"],
    "elements": [
        {"tag": "input", "id": "username", "name": "username", "dataTest": "username"},
        {"tag": "input", "id": "password", "name": "password", "type": "password", "dataTest": "password"},
        {"tag": "button", "id": "login-button", "type": "submit", "text": "Log in", "dataTest": "login-button"},
    ],
}


def create_run(client, requirement: str = "User should be able to log in with a username and password.",
               target_url: str | None = None) -> dict:
    payload = {"requirement": requirement}
    if target_url:
        payload["target_url"] = target_url
    resp = client.post("/api/v1/requirements", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def approve_first(client, run_id: str) -> dict:
    sc = client.get(f"/api/v1/requirements/{run_id}/scenarios").json()[0]
    resp = client.patch(f"/api/v1/requirements/{run_id}/scenarios/{sc['id']}", json={"is_approved": True})
    assert resp.status_code == 200
    return resp.json()


def generate_case(client, fake_llm, origin: str, plan: dict, path: str = "/login",
                  requirement: str = "User should be able to log in with a username and password.") -> dict:
    """Create run → approve one scenario → generate (real DOM inspection, scripted plan). Returns the test case."""
    run = create_run(client, requirement, target_url=origin + path)
    approve_first(client, run["id"])
    fake_llm.script("test_generation", plan)
    resp = client.post("/api/v1/test-cases/generate", json={"test_run_id": run["id"], "target_url": origin + path})
    assert resp.status_code == 202, resp.text
    status = client.get(f"/api/v1/test-runs/{run['id']}").json()
    assert status["status"] == "ready_to_execute", status
    cases = client.get(f"/api/v1/test-cases?test_run_id={run['id']}").json()
    assert len(cases) == 1
    return cases[0]


def execute(client, test_case_id: str, origin: str, max_retries: int = 0) -> dict:
    resp = client.post("/api/v1/executions", json={
        "test_case_id": test_case_id, "target_url": origin + "/login", "max_retries": max_retries,
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def seed_failed_execution(db, *, error: str = "", logs: str = "", network=None, console=None,
                          page_url: str | None = None, target_url: str = "http://localhost:8080/login",
                          scenario_priority: str = "high", plan: dict | None = None) -> Execution:
    """Persist a run → approved scenario → test case → failed execution with the given evidence."""
    run = TestRun(requirement_text="Seeded requirement for investigation", target_url=target_url,
                  status="completed_with_failures")
    db.add(run)
    db.flush()
    sc = Scenario(test_run_id=run.id, title="Seeded scenario", category="functional", is_approved=True,
                  priority=scenario_priority,
                  steps=[{"order": 1, "action": "Open login", "expected": "Login form shown"},
                         {"order": 2, "action": "Log in as alice", "expected": "Welcome back, alice!"}])
    db.add(sc)
    db.flush()
    tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title=sc.title, framework="playwright",
                  test_code="# seeded", file_path="generated_tests/seeded.py",
                  plan=plan or VALID_LOGIN_PLAN, generation_url=target_url)
    db.add(tc)
    db.flush()
    ex = Execution(test_run_id=run.id, test_case_id=tc.id, target_url=target_url, status="failed",
                   error_message=error, logs=logs, network_log=network or [], console_logs=console or [],
                   page_url=page_url, attempts=[{"attempt": 1, "status": "failed"}])
    db.add(ex)
    db.commit()
    return ex


def investigate(client, execution_id: str) -> dict:
    resp = client.post("/api/v1/investigations", json={"execution_id": execution_id})
    assert resp.status_code == 201, resp.text
    return resp.json()


def confirm(client, inv_id: str, correct: bool = True) -> dict:
    resp = client.patch(f"/api/v1/investigations/{inv_id}", json={"was_correct": correct, "reviewed_by": "qa-reviewer"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def get_inv(db, inv_id: str) -> Investigation:
    return db.query(Investigation).filter(Investigation.id == inv_id).first()
