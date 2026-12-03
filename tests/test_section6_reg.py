"""§6 Regression Agent — FR18 (replays the original failing plan; human approval before joining the suite)."""

import pytest

from db.models import RegressionTest
from execution.codegen import validate_generated_code
from pipeline_helpers import VALID_LOGIN_PLAN, confirm, investigate, seed_failed_execution

ELEMENT_ERR = "E   AssertionError: Could not click login button"


def _fixed_bug(client, db_session, target_url="http://localhost:8080/login", title=None):
    ex = seed_failed_execution(db_session, error=ELEMENT_ERR, page_url=target_url, target_url=target_url,
                               plan=VALID_LOGIN_PLAN)
    inv = investigate(client, ex.id)
    if inv["needs_human_review"]:
        confirm(client, inv["id"])
    bug = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]}).json()
    if title:
        client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"title": title})
    client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved", "approved_by": "dev"})
    resp = client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "fixed"})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_reg_01_fixed_bug_generates_linked_regression(client, db_session):
    """REG-01: Approved → fixed generates a regression test linked to the bug, pending approval."""
    data = _fixed_bug(client, db_session)
    rt = data["regression_test"]
    assert rt["bug_report_id"] == data["id"] and rt["status"] == "pending_approval"
    assert validate_generated_code(rt["test_code"])[0]
    # it replays the original scenario's assertions, not a generic page check
    assert "welcome back, alice!" in rt["test_code"].lower()
    assert "@pytest.mark.regression" in rt["test_code"]


@pytest.mark.browser
def test_reg_02_regression_executes_against_app(client, db_session, allow_target):
    """REG-02: After approval the regression test runs for real against the (fixed) app and passes."""
    data = _fixed_bug(client, db_session, target_url=allow_target + "/login")
    rt_id = data["regression_test"]["id"]
    assert client.post(f"/api/v1/regression-tests/{rt_id}/execute", json={}).status_code == 409
    client.post(f"/api/v1/regression-tests/{rt_id}/approve", json={"approved_by": "qa-lead"})
    resp = client.post(f"/api/v1/regression-tests/{rt_id}/execute", json={"target_url": allow_target + "/login", "max_retries": 0})
    assert resp.status_code == 200
    assert resp.json()["execution"]["status"] == "passed", resp.json()["execution"]["error_message"]
    assert resp.json()["regression_test"]["last_run_status"] == "passed"


def test_reg_03_only_approved_bugs_can_be_fixed(client, db_session):
    """REG-03: draft → fixed is blocked."""
    ex = seed_failed_execution(db_session, error=ELEMENT_ERR)
    inv = investigate(client, ex.id)
    confirm(client, inv["id"])
    bug = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]}).json()
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "fixed"}).status_code == 409


def test_reg_04_mark_fixed_twice_no_duplicates(client, db_session):
    """REG-04: A second 'fixed' does not create another regression test."""
    data = _fixed_bug(client, db_session)
    assert client.patch(f"/api/v1/bug-reports/{data['id']}", json={"status": "fixed"}).status_code == 409
    assert db_session.query(RegressionTest).filter(RegressionTest.bug_report_id == data["id"]).count() == 1


def test_reg_05_ownership_inherited_from_bug(client, db_session):
    """REG-05: Regression owner = bug owner (OWNERS.yaml)."""
    data = _fixed_bug(client, db_session)
    assert data["regression_test"]["suggested_owner"] == data["suggested_owner"]


def test_reg_06_list_and_detail(client, db_session):
    """REG-06/07: List and detail endpoints."""
    rt = _fixed_bug(client, db_session)["regression_test"]
    assert any(r["id"] == rt["id"] for r in client.get("/api/v1/regression-tests").json())
    assert client.get(f"/api/v1/regression-tests/{rt['id']}").json()["title"] == rt["title"]


def test_reg_07_malicious_bug_title_cannot_inject_code(client, db_session):
    """REG-07: A bug title with quotes/code is emitted as data and the module still passes the gate."""
    title = 'Evil """ + __import__("os").system("calc") + """ title https://evil.example.org'
    rt = _fixed_bug(client, db_session, title=title)["regression_test"]
    ok, errors = validate_generated_code(rt["test_code"])
    assert ok, errors  # the gate rejects any real use of __import__ / os.system
    import ast
    tree = ast.parse(rt["test_code"])
    title_value = next(n.value.value for n in tree.body
                       if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BUG_TITLE")
    assert '__import__("os")' in title_value  # kept verbatim, but only as string data
    assert "https://" not in title_value      # URLs scrubbed from metadata


def test_reg_08_rejected_regression_never_runs(client, db_session):
    """REG-08: A rejected regression test cannot be executed."""
    rt = _fixed_bug(client, db_session)["regression_test"]
    client.post(f"/api/v1/regression-tests/{rt['id']}/approve", json={"approved_by": "qa", "approve": False})
    assert client.post(f"/api/v1/regression-tests/{rt['id']}/execute", json={}).status_code == 409


def test_reg_09_no_plan_means_honest_error(client, db_session):
    """REG-09: A legacy test case without a plan yields regression_error, not a fake test."""
    ex = seed_failed_execution(db_session, error=ELEMENT_ERR)
    from db.models import TestCase
    tc = db_session.query(TestCase).filter(TestCase.id == ex.test_case_id).first()
    tc.plan = None
    db_session.commit()
    inv = investigate(client, ex.id)
    confirm(client, inv["id"])
    bug = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]}).json()
    client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved", "approved_by": "d"})
    data = client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "fixed"}).json()
    assert "regression_test" not in data and "no stored step plan" in data["regression_error"]
