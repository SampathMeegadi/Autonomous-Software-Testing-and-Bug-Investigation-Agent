"""
Live end-to-end suite — real LLM providers from backend/.env, real browser, bundled Demo Shop.

Run:  pytest -m live -s
Nothing is faked: requirement analysis, plan generation and investigation use the
configured providers (cloud first, Ollama last). Assertions check properties of the
outcome (valid, executed, grounded), not exact LLM wording.
"""

import urllib.request

import pytest

from config.settings import settings
from llm.router import get_llm_router

pytestmark = [pytest.mark.live, pytest.mark.browser]

DEMO = "http://localhost:8080"


def _demo_up() -> bool:
    try:
        with urllib.request.urlopen(DEMO + "/healthz", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


@pytest.fixture(scope="module")
def demo_shop():
    """Use a running Demo Shop on :8080 (so its knowledge-base docs apply), or start one."""
    from pathlib import Path
    from execution.mutation import AppInstance

    if _demo_up():
        yield DEMO
        return
    with AppInstance(str(Path(__file__).resolve().parents[1] / "target_app"), 8080):
        yield DEMO


@pytest.fixture(autouse=True)
def _require_llm(monkeypatch, demo_shop, client):  # after `client`, which resets the allow-list
    if not get_llm_router().is_available("requirement"):
        pytest.skip("No LLM provider configured in backend/.env")
    monkeypatch.setattr(settings, "ALLOWED_TEST_ENVIRONMENTS", [*settings.ALLOWED_TEST_ENVIRONMENTS, DEMO])


def test_live_full_pipeline_against_demo_shop(client):
    requirement = (
        "Users log in to Demo Shop at /login with username and password. Valid credentials open the account page "
        "with a welcome message; a wrong password shows the documented error message; an empty form shows the "
        "'required' message."
    )
    resp = client.post("/api/v1/requirements", json={"requirement": requirement, "target_url": DEMO + "/login"})
    assert resp.status_code == 201, resp.text
    run = resp.json()
    if run["status"] == "needs_clarification":
        run = client.post(f"/api/v1/requirements/{run['id']}/clarify", json={
            "clarification": "Use the accounts, messages and limits documented in the Demo Shop knowledge base."}).json()
    assert run["status"] == "scenarios_ready", run
    scenarios = client.get(f"/api/v1/requirements/{run['id']}/scenarios").json()
    print(f"\n{len(scenarios)} scenarios via {run['analysis_meta']['llm']}; RAG sources: {run['analysis_meta']['rag_sources']}")
    assert len(scenarios) >= 3
    assert any(s["source_citations"] for s in scenarios), "expected knowledge-base grounding"

    chosen = [s for s in scenarios if s["category"] in ("functional", "negative")][:3]
    client.post(f"/api/v1/requirements/{run['id']}/scenarios/approve", json={"scenario_ids": [s["id"] for s in chosen]})

    gen = client.post("/api/v1/test-cases/generate", json={"test_run_id": run["id"], "target_url": DEMO + "/login"})
    assert gen.status_code == 202
    status = client.get(f"/api/v1/test-runs/{run['id']}").json()
    cases = client.get(f"/api/v1/test-cases?test_run_id={run['id']}").json()
    print(f"generated {len(cases)}/{len(chosen)} test cases; errors: {status['generation_errors']}")
    assert cases, status

    results = []
    for tc in cases:
        ex = client.post("/api/v1/executions", json={"test_case_id": tc["id"], "target_url": DEMO + "/login", "max_retries": 1}).json()
        results.append(ex)
        print(f"  [{ex['status']}] {tc['title']}" + (f" — {ex['error_message'][:160]}" if ex["error_message"] else ""))
    assert all(r["status"] in ("passed", "failed") for r in results), "executions must complete (no infrastructure errors)"
    assert any(r["status"] == "passed" for r in results), "at least one generated test should pass against the correct app"

    for r in results:
        if r["status"] == "failed":
            assert r["investigation_id"], "failed executions are auto-investigated"


def test_live_llm_investigation_cites_real_evidence(client, db_session):
    from pipeline_helpers import investigate, seed_failed_execution
    ex = seed_failed_execution(db_session, error="WidgetRenderError: carousel slot 3 returned an empty template",
                               logs="loading carousel\nWidgetRenderError: carousel slot 3 returned an empty template\nteardown")
    inv = investigate(client, ex.id)
    print(f"\nLLM diagnosis ({inv['confidence_score']}): {inv['root_cause']}")
    assert inv["source"] == "llm"
    for c in inv["evidence_citations"]:
        assert c.startswith("[llm-cited] ")
