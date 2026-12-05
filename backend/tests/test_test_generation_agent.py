"""Test Generation Agent + code generation gate (FR4, FR5, FR6, FR8)."""

import os

import pytest

from agents.test_generation_agent import TestGenerationAgent, TestGenerationError
from config.settings import settings
from execution.codegen import (
    PlanCompileError,
    build_module,
    compile_plan,
    to_relative_path,
    validate_generated_code,
)
from llm.schemas import GeneratedTestPlanLLM

DOM = {
    "status": "ok",
    "url": "http://localhost:8080/login",
    "title": "Log in · Demo Shop",
    "headings": ["Log in"],
    "elements": [
        {"tag": "input", "id": "username", "name": "username", "type": None, "dataTest": "username"},
        {"tag": "input", "id": "password", "name": "password", "type": "password", "dataTest": "password"},
        {"tag": "button", "id": "login-button", "type": "submit", "text": "Log in", "dataTest": "login-button"},
    ],
}
SCENARIO = {
    "title": "Valid login shows welcome message",
    "category": "functional",
    "description": "alice logs in",
    "preconditions": [],
    "steps": [{"order": 1, "action": "log in as alice", "expected": "Welcome back, alice!"}],
}
LOGIN_PLAN = {
    "steps": [
        {"action": "navigate", "description": "login page", "value": "/login"},
        {"action": "type", "description": "username", "value": "alice",
         "strategies": [{"by": "id", "value": "username"}, {"by": "css", "value": "[data-test='username']"}]},
        {"action": "type", "description": "password", "value": "Wonderland#1",
         "strategies": [{"by": "id", "value": "password"}]},
        {"action": "click", "description": "login button", "strategies": [{"by": "id", "value": "login-button"}]},
        {"action": "assert_url_contains", "description": "account page", "value": "/account"},
        {"action": "assert_text_contains", "description": "welcome", "value": "Welcome back, alice!",
         "strategies": [{"by": "css", "value": "[data-test='welcome-message']"}]},
    ],
    "final_assertion_note": "welcome shown",
}


def _compile(plan: dict, url: str = "http://localhost:8080/login") -> str:
    body = compile_plan(GeneratedTestPlanLLM.model_validate(plan), url, "sample")
    return build_module(class_name="TestSample", docstring_lines=["doc"], test_body_lines=body)


class TestCodegen:
    def test_compiled_plan_passes_gate_and_has_no_absolute_urls(self):
        code = _compile(LOGIN_PLAN)
        ok, errors = validate_generated_code(code)
        assert ok, errors
        assert "http://" not in code.split('"""', 2)[2]
        assert "open_path(s, '/login')" in code
        assert "find_and_type(" in code and "find_and_click(" in code
        assert "assert_on_target(s)" in code and "with step(" in code

    def test_plan_values_cannot_inject_code(self):
        plan = {"steps": [
            {"action": "type", "description": "x'); import os; os.system('calc') #", "value": "'''\"\"\"; __import__('os')",
             "strategies": [{"by": "id", "value": "username\")]; import os #"}]},
            {"action": "assert_element_present", "description": "body", "strategies": [{"by": "tag", "value": "body"}]},
        ]}
        code = _compile(plan)
        ok, errors = validate_generated_code(code)
        assert ok, errors  # payload only ever appears inside string literals

    def test_off_origin_navigation_is_rejected(self):
        plan = {"steps": [
            {"action": "navigate", "value": "https://evil.example.org/phish"},
            {"action": "assert_element_present", "strategies": [{"by": "tag", "value": "body"}]},
        ]}
        with pytest.raises(PlanCompileError):
            _compile(plan)

    def test_same_origin_absolute_url_becomes_relative(self):
        assert to_relative_path("http://localhost:8080/cart?x=1", "http://localhost:8080/login") == "/cart?x=1"

    def test_plan_without_assertion_is_rejected(self):
        with pytest.raises(PlanCompileError):
            _compile({"steps": [{"action": "click", "strategies": [{"by": "id", "value": "b"}]}]})

    @pytest.mark.parametrize("value", ["{{valid_username}}", "{{ password }}", "<password>"])
    def test_unresolved_placeholders_rejected(self, value):
        plan = {"steps": [
            {"action": "type", "value": value, "strategies": [{"by": "id", "value": "username"}]},
            {"action": "assert_element_present", "strategies": [{"by": "tag", "value": "body"}]},
        ]}
        with pytest.raises(PlanCompileError, match="Unresolved placeholder"):
            _compile(plan)

    def test_unique_token_resolved_at_runtime(self):
        plan = {"steps": [
            {"action": "type", "value": "user_{{unique}}", "strategies": [{"by": "id", "value": "username"}]},
            {"action": "assert_text_contains", "value": "Account created for user_{{unique}}",
             "strategies": [{"by": "id", "value": "register-success"}]},
        ]}
        code = _compile(plan, "http://localhost:8080/register")
        assert code.count("unique_value('") == 2

    @pytest.mark.parametrize("snippet,expected", [
        ("import subprocess\n", "not allowed"),
        ("x = eval('1')\n", "'eval'"),
        ("x = 'https://example.org'\n", "Absolute URL"),
        ("x = 'DROP TABLE users'\n", "Destructive SQL"),
        ("import time\ntime.sleep(1)\n", "not allowed"),
        ("x = 'sk-abcdefghijklmnopqrstuvwxyz'\n", "Secret"),
    ])
    def test_gate_rejects_dangerous_code(self, snippet, expected):
        code = _compile(LOGIN_PLAN) + "\n" + snippet
        ok, errors = validate_generated_code(code)
        assert not ok
        assert any(expected in e for e in errors), errors

    def test_gate_rejects_constant_assertions_and_raw_find_element(self):
        code = (
            "import pytest\nfrom execution.runtime import open_path\n"
            "class TestX:\n    def test_a(self):\n        open_path(self.session, '/')\n"
            "        self.session.page.locator('#x')\n        assert True\n"
        )
        ok, errors = validate_generated_code(code)
        assert not ok
        assert any("constant assertion" in e for e in errors)
        assert any("self-healing" in e for e in errors)


class TestAgent:
    def test_generates_valid_test_from_dom_and_plan(self, fake_llm):
        fake_llm.script("test_generation", LOGIN_PLAN)
        result = TestGenerationAgent().run(SCENARIO, "http://localhost:8080/login", dom_info=DOM, rag_context={"chunks": []})
        assert result["generation_source"] == "llm"
        assert result["plan"]["steps"][0]["action"] == "navigate"
        assert os.path.exists(os.path.join(settings.GENERATED_TESTS_DIR, os.path.basename(result["file_path"])))
        assert validate_generated_code(result["test_code"])[0]
        # FR5: the prompt was grounded in the live DOM
        prompt = fake_llm.calls_for("test_generation")[0]["prompt"]
        assert '"id": "login-button"' in prompt

    def test_invalid_plan_gets_one_repair_round(self, fake_llm):
        bad = {"steps": [{"action": "navigate", "value": "https://other.example.net/"},
                         {"action": "assert_element_present", "strategies": [{"by": "tag", "value": "body"}]}]}
        fake_llm.script("test_generation", bad)
        fake_llm.script("test_generation", LOGIN_PLAN)
        result = TestGenerationAgent().run(SCENARIO, "http://localhost:8080/login", dom_info=DOM, rag_context={"chunks": []})
        calls = fake_llm.calls_for("test_generation")
        assert len(calls) == 2
        assert "YOUR PREVIOUS PLAN WAS REJECTED" in calls[1]["prompt"]
        assert result["file_path"]

    def test_gives_up_after_repair_without_fallback_test(self, fake_llm):
        bad = {"steps": [{"action": "click", "strategies": [{"by": "id", "value": "x"}]}]}
        fake_llm.script("test_generation", bad)
        fake_llm.script("test_generation", bad)
        with pytest.raises(TestGenerationError):
            TestGenerationAgent().run(SCENARIO, "http://localhost:8080/login", dom_info=DOM, rag_context={"chunks": []})

    def test_unreachable_dom_fails_instead_of_guessing(self):
        with pytest.raises(TestGenerationError, match="DOM"):
            TestGenerationAgent().run(SCENARIO, "http://localhost:8080/login",
                                      dom_info={"status": "unreachable", "error": "refused"})
