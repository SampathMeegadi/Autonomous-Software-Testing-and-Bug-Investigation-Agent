"""§3 Execution engine & safety — FR7, FR8, FR9, FR10, FR11 evidence capture."""

import glob
import os
import tempfile
import threading
import uuid

import pytest

from config.settings import settings
from db.models import Scenario, TestCase, TestRun
from execution.runner import run_test_file, validate_target_url
from pipeline_helpers import (
    NOT_FOUND_PLAN,
    VALID_LOGIN_PLAN,
    WRONG_EXPECTATION_PLAN,
    execute,
    generate_case,
)


def _write_test(source: str) -> str:
    """Write a hand-made pytest module into the generated-tests dir (runner fixtures, not agent output)."""
    os.makedirs(settings.GENERATED_TESTS_DIR, exist_ok=True)
    path = os.path.join(settings.GENERATED_TESTS_DIR, f"test_fixture_{uuid.uuid4().hex[:8]}.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(source)
    return path


PASSING = "def test_ok():\n    assert 1 + 1 == 2\n"
FAILING = "def test_bad():\n    assert 'expected' == 'actual', 'Expected value mismatch'\n"


@pytest.fixture
def allow_local(monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_TEST_ENVIRONMENTS", ["http://localhost:8080"])
    return "http://localhost:8080"


# ── Allow-list (FR7/FR8) ─────────────────────────────────────────

def test_exe_01_valid_login_passes_and_persists(client, fake_llm, allow_target, db_session):
    """EXE-01: Valid-login test on an allow-listed target passes; duration/timestamps/attempts persisted."""
    pytest.importorskip("playwright")
    case = generate_case(client, fake_llm, allow_target, VALID_LOGIN_PLAN)
    result = execute(client, case["id"], allow_target)
    assert result["status"] == "passed", result["error_message"]
    assert result["duration_ms"] > 0 and result["created_at"] and result["finished_at"]
    assert result["attempts"] == [{"attempt": 1, "status": "passed", "duration_ms": result["attempts"][0]["duration_ms"],
                                   "error_message": None}]


def test_exe_02_non_allow_listed_target_rejected_before_browser(client):
    """EXE-02: Non-allow-listed target → 422 before anything runs."""
    resp = client.post("/api/v1/executions", json={"test_case_id": "x", "target_url": "https://example.com/login"})
    assert resp.status_code == 422
    assert "environment_not_allowed" in resp.text


@pytest.mark.parametrize("url", [
    "https://the-internet.herokuapp.com.evil.com/login",
    "http://the-internet.herokuapp.com@evil.com/login",
    "HTTPS://THE-INTERNET.HEROKUAPP.COM/login",
    "https://the-internet.herokuapp.com.:80/login",
    "http://localhost:9999",
    "file:///etc/passwd",
    "https://the-internet%2Eherokuapp%2Ecom/login",
    "http://169.254.169.254/latest/meta-data/",
])
def test_exe_03_allowlist_bypass_attacks(url):
    """EXE-03: Bypass attempts are all rejected."""
    assert validate_target_url(url) is False


@pytest.mark.browser
def test_exe_04_runtime_origin_guard(client, allow_target, monkeypatch):
    """EXE-04: A test that tries to leave the approved origin fails with TargetOriginError."""
    path = _write_test(
        "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))\n"
        "from execution.runtime import open_path, new_session, close_session, assert_on_target, goto\n"
        "class TestEscape:\n"
        "    def setup_method(self):\n        self.session = new_session()\n"
        "    def teardown_method(self):\n        close_session(self.session)\n"
        "    def test_absolute_url_refused(self):\n        open_path(self.session, 'https://example.org/')\n"
        "    def test_drift_detected(self):\n"
        "        open_path(self.session, '/login')\n"
        "        self.session.page.goto('data:text/html,<p>x</p>')\n"
        "        goto(self.session, 'http://localhost:9/')\n"
        "        assert_on_target(self.session)\n"
    )
    result = run_test_file(path, allow_target + "/login", max_retries=0)
    assert result["status"] == "failed"
    assert "Absolute URLs are not allowed" in result["logs"]
    assert result["logs"].count("FAILED") >= 2


def test_exe_05_empty_allow_list_rejects_everything(monkeypatch):
    """EXE-05: Empty allow-list rejects everything."""
    monkeypatch.setattr(settings, "ALLOWED_TEST_ENVIRONMENTS", [])
    assert validate_target_url("https://the-internet.herokuapp.com/login") is False
    assert validate_target_url("http://localhost:8080/") is False


# ── Evidence at the moment of failure (FR9/FR11) ─────────────────

@pytest.mark.browser
def test_exe_06_failure_screenshot_of_failing_page(client, fake_llm, allow_target):
    """EXE-06: Failing test → screenshot of the failing page saved and served."""
    case = generate_case(client, fake_llm, allow_target, WRONG_EXPECTATION_PLAN)
    result = execute(client, case["id"], allow_target)
    assert result["status"] == "failed"
    assert result["screenshot_url"]
    shot = os.path.join(settings.SCREENSHOTS_DIR, os.path.basename(result["screenshot_path"]))
    assert os.path.getsize(shot) > 1000
    # page captured is the page the test was on when it failed
    assert result["page_url"].endswith("/login")
    assert "Log in" in result["page_title"]


@pytest.mark.browser
def test_exe_07_network_errors_captured(client, fake_llm, allow_target):
    """EXE-07: Network responses >= 400 at failure time are recorded on the execution."""
    case = generate_case(client, fake_llm, allow_target, NOT_FOUND_PLAN)
    result = execute(client, case["id"], allow_target)
    assert result["status"] == "failed"
    statuses = [n.get("status") for n in result["network_log"]]
    assert 404 in statuses
    assert result["logs"]


def test_exe_08_persistent_failure_retries_exactly(allow_local):
    """EXE-08: Persistent failure with 2 retries → 3 attempts, retry_count 2."""
    result = run_test_file(_write_test(FAILING), allow_local, max_retries=2)
    assert result["status"] == "failed"
    assert result["retry_count"] == 2
    assert [a["status"] for a in result["attempts"]] == ["failed", "failed", "failed"]
    assert "Expected value mismatch" in result["error_message"]


def test_exe_09_flaky_test_pass_after_fail_is_visible(allow_local, tmp_path):
    """EXE-09: Fails once then passes → final passed, retries > 0, and the failed attempt is recorded."""
    counter = tmp_path / "count.txt"
    path = _write_test(
        "import pathlib\n"
        f"C = pathlib.Path({str(counter)!r})\n"
        "def test_flaky():\n"
        "    n = int(C.read_text()) if C.exists() else 0\n"
        "    C.write_text(str(n + 1))\n"
        "    assert n >= 1, 'first attempt fails'\n"
    )
    result = run_test_file(path, allow_local, max_retries=2)
    assert result["status"] == "passed"
    assert result["retry_count"] == 1
    assert [a["status"] for a in result["attempts"]] == ["failed", "passed"]


@pytest.mark.parametrize("retries,attempts", [(0, 1), (3, 4)])
def test_exe_10_retry_limit_parameter(allow_local, retries, attempts):
    """EXE-10: RETRY_LIMIT 0 and 3 are honoured."""
    result = run_test_file(_write_test(FAILING), allow_local, max_retries=retries)
    assert len(result["attempts"]) == attempts


def _case_with_attempts(db, attempt_lists):
    from db.models import Execution
    run = TestRun(requirement_text="flake history", status="completed")
    db.add(run)
    db.flush()
    sc = Scenario(test_run_id=run.id, title="flaky", category="functional", is_approved=True, steps=[])
    db.add(sc)
    db.flush()
    tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title="flaky", framework="playwright", test_code="#")
    db.add(tc)
    db.flush()
    for statuses in attempt_lists:
        db.add(Execution(test_run_id=run.id, test_case_id=tc.id, target_url="http://localhost:8080",
                         status=statuses[-1], attempts=[{"attempt": i + 1, "status": s} for i, s in enumerate(statuses)]))
    db.commit()
    return tc.id


def test_exe_11_flake_score_5_pass_5_fail(client, db_session):
    """EXE-11: 5 passing + 5 failing attempts → 1.0."""
    tc_id = _case_with_attempts(db_session, [["passed"]] * 5 + [["failed"]] * 5)
    data = client.get(f"/api/v1/test-cases/{tc_id}/flake-rate").json()
    assert data["flake_rate"] == 1.0 and data["reliable"] is True


def test_exe_12_flake_scores_and_retry_awareness(client, db_session):
    """EXE-12: 10/0 → 0.0; 3/1 → 0.5; pass-after-fail inside ONE execution counts as flaky."""
    stable = _case_with_attempts(db_session, [["passed"]] * 10)
    assert client.get(f"/api/v1/test-cases/{stable}/flake-rate").json()["flake_rate"] == 0.0
    mixed = _case_with_attempts(db_session, [["passed"]] * 3 + [["failed"]])
    assert client.get(f"/api/v1/test-cases/{mixed}/flake-rate").json()["flake_rate"] == 0.5
    hidden = _case_with_attempts(db_session, [["failed", "passed"]])
    data = client.get(f"/api/v1/test-cases/{hidden}/flake-rate").json()
    assert data["flake_rate"] == 1.0 and data["passed_on_retry"] == 1
    assert data["reliable"] is False  # 2 attempts < FLAKE_MIN_SAMPLES


def test_exe_13_flake_value_consistent_between_endpoint_and_execution(client, db_session, allow_local):
    """EXE-13: The execution row's flakiness_score equals the flake-rate endpoint after a run."""
    run = TestRun(requirement_text="consistency", status="ready_to_execute")
    db_session.add(run)
    db_session.flush()
    sc = Scenario(test_run_id=run.id, title="c", category="functional", is_approved=True, steps=[])
    db_session.add(sc)
    db_session.flush()
    tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title="c", framework="playwright", test_code="#",
                  file_path=os.path.basename(_write_test(PASSING)))
    db_session.add(tc)
    db_session.commit()
    ex = client.post("/api/v1/executions", json={"test_case_id": tc.id, "target_url": allow_local, "max_retries": 0}).json()
    assert ex["flakiness_score"] == client.get(f"/api/v1/test-cases/{tc.id}/flake-rate").json()["flake_rate"]


def test_exe_14_hanging_test_is_killed(allow_local, monkeypatch):
    """EXE-14: A test that hangs is killed at the timeout and reported as an error."""
    monkeypatch.setattr(settings, "TEST_EXECUTION_TIMEOUT_SECONDS", 3)
    result = run_test_file(_write_test("def test_hang():\n    while True:\n        pass\n"), allow_local, max_retries=0)
    assert result["status"] == "error"
    assert "timed out after 3 seconds" in result["error_message"]


def test_exe_15_parallel_executions_are_isolated(allow_local):
    """EXE-15: Concurrent runs do not leak results or evidence into each other."""
    good, bad = _write_test(PASSING), _write_test(FAILING)
    results = {}
    threads = [threading.Thread(target=lambda k=k, p=p: results.__setitem__(k, run_test_file(p, allow_local, max_retries=0)))
               for k, p in (("good", good), ("bad", bad))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results["good"]["status"] == "passed" and results["good"]["error_message"] is None
    assert results["bad"]["status"] == "failed" and "Expected value mismatch" in results["bad"]["error_message"]


def test_exe_16_driver_failure_is_clear_error(allow_local):
    """EXE-16: Browser/driver cannot start → clear error, no hang."""
    result = run_test_file(_write_test(
        "from playwright.sync_api import Error as PlaywrightError\n"
        "class TestNoDriver:\n"
        "    def setup_method(self):\n        raise PlaywrightError('Executable does not exist: browser not installed')\n"
        "    def test_x(self):\n        pass\n"
    ), allow_local, max_retries=0)
    assert result["status"] in ("failed", "error")
    assert "browser not installed" in result["logs"]


def test_exe_17_execute_unapproved_scenario_blocked(client, db_session, allow_local):
    """EXE-17: A test whose scenario is not approved cannot run."""
    run = TestRun(requirement_text="unapproved", status="ready_to_execute")
    db_session.add(run)
    db_session.flush()
    sc = Scenario(test_run_id=run.id, title="u", category="functional", is_approved=False, steps=[])
    db_session.add(sc)
    db_session.flush()
    tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title="u", framework="playwright", test_code="#",
                  file_path="generated_tests/x.py")
    db_session.add(tc)
    db_session.commit()
    resp = client.post("/api/v1/executions", json={"test_case_id": tc.id, "target_url": allow_local})
    assert resp.status_code == 400 and "scenario_not_approved" in resp.text


@pytest.mark.browser
def test_exe_18_temp_files_and_profiles_cleaned(client, fake_llm, allow_target):
    """EXE-18: Evidence temp dirs and browser profiles are removed after execution."""
    tmp = tempfile.gettempdir()
    before = set(glob.glob(os.path.join(tmp, "evidence_*")) + glob.glob(os.path.join(tmp, "test_agent_browser_*")))
    case = generate_case(client, fake_llm, allow_target, WRONG_EXPECTATION_PLAN)
    execute(client, case["id"], allow_target)
    after = set(glob.glob(os.path.join(tmp, "evidence_*")) + glob.glob(os.path.join(tmp, "test_agent_browser_*")))
    assert after - before == set()


def _email_plan(email: str) -> dict:
    field = [{"by": "css", "value": "[data-test='email']"}, {"by": "id", "value": "email"}]
    return {"steps": [
        {"action": "navigate", "description": "registration page", "value": "/register"},
        {"action": "type", "description": "email", "value": email, "strategies": field},
        {"action": "click", "description": "create account",
         "strategies": [{"by": "css", "value": "button[type='submit']"}, {"by": "xpath", "value": "//button"}]},
        {"action": "assert_field_invalid", "description": "email rejected by the browser", "strategies": field,
         "timeout": 3},
    ]}


def test_exe_11_browser_validation_is_asserted_not_waited_for(client, fake_llm, allow_target):
    """EXE-11: a type=email field blocks the form in the browser; assert_field_invalid checks exactly that."""
    pytest.importorskip("playwright")
    blocked = generate_case(client, fake_llm, allow_target, _email_plan("invalid-email"), path="/register")
    result = execute(client, blocked["id"], allow_target)
    assert result["status"] == "passed", result["error_message"]

    accepted = generate_case(client, fake_llm, allow_target, _email_plan("someone@example.com"), path="/register")
    result = execute(client, accepted["id"], allow_target)
    assert result["status"] == "failed"
    assert "Expected the browser to reject this field" in result["error_message"]
