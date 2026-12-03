import os
import subprocess
import pytest
from config.settings import settings
from db.models import TestCase

def test_nfr_07_secrets_scan():
    """NFR-07: backend/.env is gitignored; no live-looking keys in tracked files (never prints values)."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert subprocess.run(["git", "check-ignore", "-q", "backend/.env"], cwd=root).returncode == 0
    tracked = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.splitlines()
    key = re.compile(r"\b(sk-proj-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,})")
    offenders = []
    for rel in tracked:
        path = os.path.join(root, rel)
        if not os.path.isfile(path) or rel.endswith((".png", ".jpg", ".ico")):
            continue
        with open(path, encoding="utf-8", errors="ignore") as f:
            hits = [m.group(0) for m in key.finditer(f.read())
                    if not re.search(r"test|fake|dummy|supersecret|1234567890", m.group(0), re.I)]
        if hits:
            offenders.append(rel)
    assert not offenders, f"Live-looking keys in tracked files: {offenders}"


def test_nfr_01_supervisor_records_and_escalates(client):
    """NFR-01 (§6 Reliability): failed steps are audited and escalate the run to a human."""
    from llm.router import get_llm_router
    get_llm_router()._test_responder.fail("requirement")
    resp = client.post("/api/v1/requirements", json={"requirement": "User should be able to log in to the shop."})
    run_id = resp.json()["detail"]["error"]["details"]["test_run_id"]
    events = client.get(f"/api/v1/pipeline/events?test_run_id={run_id}").json()
    statuses = [e["status"] for e in events if e["step"] == "requirement_analysis"]
    assert statuses.count("failed") == settings.SUPERVISOR_STEP_RETRIES + 1
    assert "escalated" in statuses
    run = client.get(f"/api/v1/requirements/{run_id}").json()
    assert run["status"] == "needs_human" and run["escalation_reason"]


def test_nfr_02_supervisor_timeout(monkeypatch):
    """NFR-02: A step that exceeds its timeout is abandoned and reported, not left hanging."""
    import time
    from agents.supervisor import StepFailed, Supervisor
    t0 = time.monotonic()
    with pytest.raises(StepFailed) as exc:
        Supervisor().run_step(None, test_run_id=None, step="slow", fn=lambda: time.sleep(5), timeout=0.5, retries=0)
    assert exc.value.timed_out and time.monotonic() - t0 < 3


def test_nfr_03_auditability_of_ai_artifacts(client):
    """NFR-03 (§6 Auditability): runs record which LLM and which knowledge-base sources were used."""
    run = client.post("/api/v1/requirements", json={"requirement": "User should be able to log in to the shop."}).json()
    assert run["analysis_meta"]["llm"] == "test-responder/fake"
    assert "rag_sources" in run["analysis_meta"]

def test_nfr_08_xss_payload_in_requirement(client):
    """NFR-08: XSS payload in requirement text -> Safely stored/returned as text."""
    xss_payload = "<script>alert('xss-attack')</script>"
    resp = client.post("/api/v1/requirements", json={"requirement": xss_payload})
    assert resp.status_code in (201, 422)
    if resp.status_code == 201:
        data = resp.json()
        assert data["requirement"] == xss_payload

def test_nfr_09_sql_injection_in_ids(client):
    """NFR-09: SQL injection in IDs -> Parameterized; 4xx, never 500."""
    sqli_id = "' OR '1'='1' --"
    resp = client.get(f"/api/v1/requirements/{sqli_id}")
    assert resp.status_code in (404, 422)
    assert resp.status_code != 500

    resp2 = client.get(f"/api/v1/bug-reports/{sqli_id}")
    assert resp2.status_code in (404, 422)
    assert resp2.status_code != 500

def test_nfr_10_path_traversal_on_screenshot_endpoint(client):
    """NFR-10: Path traversal on screenshot endpoint (../../etc/passwd) -> Blocked."""
    traversal_path = "../../etc/passwd"
    resp = client.get(f"/screenshots/{traversal_path}")
    assert resp.status_code in (400, 404, 422)

def test_nfr_15_human_in_the_loop_invariants(client):
    """NFR-15: Scenario approval cannot be bypassed to generate automation code."""
    r = client.post("/api/v1/requirements", json={"requirement": "User should be able to log in."})
    run_id = r.json()["id"]
    # All scenarios are draft
    gen_resp = client.post("/api/v1/test-cases/generate", json={
        "test_run_id": run_id,
        "target_url": "https://the-internet.herokuapp.com/login"
    })
    # Must be rejected because no scenarios are approved
    assert gen_resp.status_code == 400

def test_nfr_17_path_leakage_check(client, db_session):
    """NFR-17: UI and API never expose local host filesystem paths (e.g. D:\\...)."""
    # Check test cases endpoint
    resp = client.get("/api/v1/test-cases")
    if resp.status_code == 200:
        cases = resp.json()
        for tc in cases:
            file_path = tc.get("file_path")
            if file_path:
                # Per NFR-17: local host absolute paths like D:\... should not be exposed
                assert not file_path.startswith("D:\\") and not file_path.startswith("C:\\"), \
                    f"Path leakage detected: {file_path}"
