"""§2 Test Generation Agent — FR4, FR5, FR6 (real browser against the bundled Demo Shop)."""

import os
import py_compile

import pytest

from agents.test_generation_agent import TestGenerationAgent, TestGenerationError, inspect_dom
from config.settings import settings
from db.models import TestCase
from execution.codegen import validate_generated_code
from execution.runner import resolve_test_file_path
from pipeline_helpers import (
    BROKEN_SELECTOR_PLAN,
    LOGIN_DOM,
    VALID_LOGIN_PLAN,
    approve_first,
    create_run,
    execute,
    generate_case,
)

pytestmark = pytest.mark.browser


@pytest.fixture
def login_case(client, fake_llm, allow_target):
    return generate_case(client, fake_llm, allow_target, VALID_LOGIN_PLAN)


def test_gen_01_generated_file_compiles(login_case):
    """GEN-01: Generated Playwright + PyTest file exists and compiles."""
    path = resolve_test_file_path(login_case["file_path"])
    assert os.path.exists(path)
    assert py_compile.compile(path, doraise=True)


def test_gen_02_dom_inspection_reads_live_page(allow_target):
    """GEN-02: inspect_dom returns the real interactive elements of the page."""
    dom = inspect_dom(allow_target + "/login")
    assert dom["status"] == "ok"
    ids = {el.get("id") for el in dom["elements"]}
    assert {"username", "password", "login-button"} <= ids


def test_gen_03_plan_prompt_is_grounded_in_live_dom(login_case, fake_llm):
    """GEN-03 (FR5): The plan prompt contains the live DOM (not inferred from text alone)."""
    prompt = fake_llm.calls_for("test_generation")[-1]["prompt"]
    assert '"id": "login-button"' in prompt and '"dataTest": "username"' in prompt


def test_gen_04_target_url_unreachable():
    """GEN-04: Unreachable target → clear error, no fake test generated."""
    dom = inspect_dom("http://127.0.0.1:9/login")
    assert dom["status"] == "unreachable"
    with pytest.raises(TestGenerationError, match="DOM"):
        TestGenerationAgent().run({"title": "x"}, "http://127.0.0.1:9/login", dom_info=dom)


def test_gen_05_no_sleeps_or_implicit_waits(login_case):
    """GEN-05: Explicit waits only."""
    code = login_case["test_code"]
    assert "time.sleep" not in code and "implicitly_wait" not in code
    assert validate_generated_code(code)[0]


def test_gen_06_all_lookups_use_self_healing_helpers(login_case):
    """GEN-06: Every element interaction goes through the locator chain helpers."""
    code = login_case["test_code"]
    assert ".locator(" not in code and "page." not in code
    assert code.count("find_and_type(") == 2 and code.count("find_and_click(") == 1


def test_gen_07_self_healing_fallback_at_runtime(client, login_case, allow_target):
    """GEN-07: The primary username locator is stale; the fallback finds the element and the test passes."""
    result = execute(client, login_case["id"], allow_target)
    assert result["status"] == "passed", result["error_message"]


def test_gen_08_all_strategies_broken_fails_clearly(client, fake_llm, allow_target):
    """GEN-08: When every strategy fails, the failure names the element."""
    case = generate_case(client, fake_llm, allow_target, BROKEN_SELECTOR_PLAN)
    result = execute(client, case["id"], allow_target)
    assert result["status"] == "failed"
    assert "Could not click missing submit button" in result["error_message"]


def test_gen_09_each_script_maps_to_a_scenario(login_case, db_session):
    """GEN-09: Each test case is linked to its scenario."""
    tc = db_session.query(TestCase).filter(TestCase.id == login_case["id"]).first()
    assert tc.scenario_id and tc.plan and tc.generation_url


def test_gen_10_regenerate_same_scenario_no_duplicates(client, login_case):
    """GEN-10: Re-running generation for an already automated scenario adds nothing and does not crash."""
    run_id = login_case["test_run_id"]
    url = client.get(f"/api/v1/test-runs/{run_id}").json()["target_url"]
    assert client.post("/api/v1/test-cases/generate", json={"test_run_id": run_id, "target_url": url}).status_code == 202
    assert len(client.get(f"/api/v1/test-cases?test_run_id={run_id}").json()) == 1


def test_gen_11_no_secrets_or_absolute_urls(login_case):
    """GEN-11: Generated code has no absolute URLs (origin comes from the runner) and no secrets."""
    code = login_case["test_code"]
    body = code.split('"""', 2)[2]
    assert "http://" not in body and "https://" not in body
    assert "sk-" not in body


def test_gen_12_assertions_check_expected_outcome(login_case):
    """GEN-12: Assertions verify the scenario outcome, none trivially true."""
    code = login_case["test_code"]
    assert "welcome back, alice!" in code.lower()
    assert "assert True" not in code


def test_gen_13_destructive_payloads_rejected(fake_llm):
    """GEN-13: A plan with destructive SQL never reaches disk."""
    plan = {"steps": [
        {"action": "type", "value": "'; DROP TABLE users; --", "strategies": [{"by": "id", "value": "username"}]},
        {"action": "assert_element_present", "strategies": [{"by": "tag", "value": "body"}]},
    ]}
    fake_llm.script("test_generation", plan)
    fake_llm.script("test_generation", plan)
    with pytest.raises(TestGenerationError, match="Destructive SQL"):
        TestGenerationAgent().run({"title": "SQL injection"}, "http://localhost:8080/login",
                                  dom_info=LOGIN_DOM, rag_context={"chunks": []})


def test_gen_14_db_code_equals_file_on_disk(login_case):
    """GEN-14: Code stored in the DB equals the file on disk."""
    with open(resolve_test_file_path(login_case["file_path"]), encoding="utf-8") as f:
        assert f.read() == login_case["test_code"]


def test_gen_15_generation_failure_is_reported_per_scenario(client, fake_llm, allow_target):
    """GEN-15: A scenario whose plan stays invalid is listed in generation_errors; nothing fake is created."""
    run = create_run(client, target_url=allow_target + "/login")
    approve_first(client, run["id"])
    bad = {"steps": [{"action": "click", "strategies": [{"by": "id", "value": "x"}]}]}
    for _ in range(4):  # 2 plan attempts x 2 supervisor attempts
        fake_llm.script("test_generation", bad)
    client.post("/api/v1/test-cases/generate", json={"test_run_id": run["id"], "target_url": allow_target + "/login"})
    status = client.get(f"/api/v1/test-runs/{run['id']}").json()
    assert status["status"] == "needs_human"
    assert status["generation_errors"] and "assertion" in status["generation_errors"][0]["error"]
    assert client.get(f"/api/v1/test-cases?test_run_id={run['id']}").json() == []
