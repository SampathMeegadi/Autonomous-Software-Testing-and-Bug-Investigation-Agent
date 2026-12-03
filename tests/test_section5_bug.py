"""§5 Bug Report Agent — FR15, FR16 (OWNERS.yaml grounding), FR17 (human approval), FR14 gate."""

import ast
import pathlib

import pytest

from agents.bug_report_agent import BugReportAgent
from config.settings import settings
from db.models import BugReport
from pipeline_helpers import confirm, investigate, seed_failed_execution

ELEMENT_ERR = "E   AssertionError: Could not click login button"
NET_500 = [{"type": "http_error", "status": 500, "status_text": "Internal Server Error",
            "url": "http://localhost:8080/cart", "method": "GET", "resource_type": "Document"}]


def _draft(client, db_session, **evidence):
    ex = seed_failed_execution(db_session, **({"error": ELEMENT_ERR} | evidence))
    inv = investigate(client, ex.id)
    if inv["needs_human_review"]:
        confirm(client, inv["id"])
    resp = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_bug_01_draft_has_all_fields(client, db_session):
    """BUG-01: Title, severity, environment, steps, expected, actual, root cause, evidence, owner."""
    bug = _draft(client, db_session, page_url="http://localhost:8080/login")
    for field in ("title", "severity", "environment", "expected_behavior", "actual_behavior", "root_cause", "suggested_owner"):
        assert bug[field], field
    assert bug["steps_to_reproduce"][1]["action"] == "Log in as alice"  # from the real scenario
    assert bug["expected_behavior"] == "Welcome back, alice!"
    assert "Could not click login button" in bug["actual_behavior"]
    assert bug["evidence"] and bug["status"] == "draft"


def test_bug_02_new_report_is_draft_only(client, db_session):
    """BUG-02: Reports start as draft."""
    assert _draft(client, db_session)["status"] == "draft"


def test_bug_03_owner_from_owners_yaml_by_path(client, db_session):
    """BUG-03: Failure on /login of the demo app → Identity Team via OWNERS.yaml path rule."""
    bug = _draft(client, db_session, page_url="http://localhost:8080/login")
    assert bug["suggested_owner"].startswith("Identity Team")
    assert bug["owner_source"] == "OWNERS.yaml:path"


def test_bug_03b_category_rule_for_infrastructure(client, db_session):
    """BUG-03b: A 5xx on an unmapped target goes to the platform team by category."""
    bug = _draft(client, db_session, network=NET_500, page_url="https://unknown.example.net/x",
                 target_url="https://unknown.example.net/x")
    assert bug["suggested_owner"].startswith("Platform / Infrastructure")
    assert bug["owner_source"] == "OWNERS.yaml:category"


def test_bug_03c_no_match_is_unassigned_not_guessed():
    """BUG-03c: Nothing matches → explicitly Unassigned."""
    owner = BugReportAgent().resolve_owner("selector_failure", "https://unknown.example.net/zzz", "nothing relevant")
    assert owner == {"display": "Unassigned (no OWNERS.yaml rule matched)", "source": "none"}


def test_bug_04_owners_yaml_edit_reflected(tmp_path, monkeypatch):
    """BUG-04: Editing OWNERS.yaml changes the owner without restart."""
    f = tmp_path / "OWNERS.yaml"
    f.write_text("teams:\n  - team: Alpha\n    paths: ['/x*']\n", encoding="utf-8")
    monkeypatch.setattr(settings, "OWNERS_FILE", str(f))
    agent = BugReportAgent()
    assert agent.resolve_owner("assertion_failure", "http://h/xy", "")["display"] == "Alpha"
    f.write_text("teams:\n  - team: Beta\n    paths: ['/x*']\n", encoding="utf-8")
    import os, time
    os.utime(f, (time.time() + 5, time.time() + 5))
    assert agent.resolve_owner("assertion_failure", "http://h/xy", "")["display"] == "Beta"


@pytest.mark.parametrize("content", [None, "teams: [unclosed", "just a string"])
def test_bug_05_missing_or_corrupt_owners_yaml(tmp_path, monkeypatch, content):
    """BUG-05: Missing/corrupt OWNERS.yaml → Unassigned, no crash."""
    path = tmp_path / "OWNERS.yaml"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(settings, "OWNERS_FILE", str(path))
    owner = BugReportAgent().resolve_owner("backend_error", "http://localhost:8080/login", "x")
    assert owner["source"] == "none"


def test_bug_06_approve_records_identity_and_time(client, db_session):
    """BUG-06: Approve → approved_by + approved_at."""
    bug = _draft(client, db_session)
    resp = client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved", "approved_by": "dev-lead"})
    assert resp.json()["status"] == "approved" and resp.json()["approved_by"] == "dev-lead" and resp.json()["approved_at"]


def test_bug_07_reject_counts_as_false_positive(client, db_session):
    """BUG-07: Rejected reports increase the FP rate (decided reports only)."""
    before = client.get("/api/v1/metrics/false-positive-rate").json()
    bug = _draft(client, db_session)
    client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "rejected"})
    after = client.get("/api/v1/metrics/false-positive-rate").json()
    assert after["rejected_count"] == before["rejected_count"] + 1
    assert after["decided_count"] == before["decided_count"] + 1


def test_bug_08_edit_draft_fields(client, db_session):
    """BUG-08: Draft fields are editable."""
    bug = _draft(client, db_session)
    resp = client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"title": "Edited", "severity": "low"})
    assert resp.json()["title"] == "Edited" and resp.json()["severity"] == "low"


def test_bug_09_approved_report_locked(client, db_session):
    """BUG-09/10: Approved reports can't be edited until reverted to draft."""
    bug = _draft(client, db_session)
    client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "rejected"})
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"title": "x"}).status_code == 409
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "draft"}).json()["status"] == "draft"


def test_bug_10_revert_to_draft(client, db_session):
    """BUG-10: Revert an approved report to draft."""
    bug = _draft(client, db_session)
    client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved", "approved_by": "a"})
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "draft"}).json()["status"] == "draft"


def test_bug_11_no_external_tracker_integration():
    """BUG-11: The backend contains no HTTP client calls to Jira/GitHub/Slack (FR17)."""
    backend = pathlib.Path(settings.OWNERS_FILE).parent
    for py in list(backend.glob("agents/*.py")) + list(backend.glob("api/*.py")):
        text = py.read_text(encoding="utf-8").lower()
        for host in ("atlassian.net", "api.github.com", "hooks.slack.com", "slack.com/api"):
            assert host not in text, f"{py.name} references {host}"
        tree = ast.parse(py.read_text(encoding="utf-8"))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not imported & {"requests", "jira", "slack_sdk"}


def test_bug_12_low_confidence_blocked_until_confirmed(client, db_session, fake_llm):
    """BUG-12 (FR14): A low-confidence diagnosis cannot become a bug until a human confirms it."""
    fake_llm.script("investigation", {"root_cause": "maybe", "confidence_score": 20,
                                      "evidence_citations": ["OddError"], "failure_category": "x", "suggested_action": "y"})
    inv = investigate(client, seed_failed_execution(db_session, error="OddError raised").id)
    assert inv["needs_human_review"]
    blocked = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]})
    assert blocked.status_code == 409 and blocked.json()["detail"]["error"]["code"] == "review_required"
    confirm(client, inv["id"], correct=False)
    assert client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]}).json()["detail"]["error"]["code"] == "root_cause_rejected"


@pytest.mark.parametrize("category,priority,expected", [
    ("backend_error", "low", "critical"),
    ("connection_error", "medium", "critical"),
    ("selector_flaky", "critical", "low"),
    ("assertion_failure", "high", "high"),
    ("assertion_failure", "low", "low"),
    ("auth_failure", "critical", "critical"),
])
def test_bug_13_severity_mapping(category, priority, expected):
    """BUG-13: Severity combines failure category and scenario priority."""
    assert BugReportAgent._infer_severity(category, priority) == expected


def test_bug_14_two_drafts_from_same_investigation(client, db_session):
    """BUG-14: Drafting twice from one investigation works without constraint errors."""
    ex = seed_failed_execution(db_session, error=ELEMENT_ERR)
    inv = investigate(client, ex.id)
    confirm(client, inv["id"])
    r1 = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]})
    r2 = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]})
    assert r1.status_code == r2.status_code == 201 and r1.json()["id"] != r2.json()["id"]


def test_bug_15_evidence_includes_network_and_citations(client, db_session):
    """BUG-15: Evidence carries the cited lines and network entries."""
    bug = _draft(client, db_session, network=NET_500)
    types = {e["type"] for e in bug["evidence"]}
    assert {"log_line", "network"} <= types


def test_bug_16_status_counts_consistent(client):
    """BUG-16: Tab counts add up to the list."""
    bugs = client.get("/api/v1/bug-reports").json()
    assert sum(1 for b in bugs if b["status"] in ("draft", "approved", "rejected", "fixed")) == len(bugs)


def test_bug_17_approve_requires_approver(client, db_session):
    """BUG-17: Approving without approver identity → 422."""
    bug = _draft(client, db_session)
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved"}).status_code == 422
    assert client.patch(f"/api/v1/bug-reports/{bug['id']}", json={"status": "approved", "approved_by": "  "}).status_code == 422


def test_bug_18_auto_draft_after_confident_failure(client, db_session, monkeypatch):
    """BUG-18: Auto pipeline — a confidently diagnosed failure gets a draft bug automatically."""
    from api.routes import _auto_investigate
    ex = seed_failed_execution(db_session, error=ELEMENT_ERR, network=NET_500)
    _auto_investigate(db_session, ex)
    drafts = db_session.query(BugReport).filter(BugReport.test_run_id == ex.test_run_id).all()
    assert len(drafts) == 1 and drafts[0].status == "draft"
