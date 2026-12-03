"""
Unit tests for the multi-provider LLM router (mocked failover, repair, caching, redaction, DB logging).
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from config.settings import settings
from db.models import LLMCallLog
from llm.redactor import redact_sensitive
from llm.router import LLMRouter, LLMRouterError
from llm.schemas import InvestigationLLM, ScenarioListLLM


def _fake_response(content: str, prompt_tokens: int = 120, completion_tokens: int = 45):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def _rate_limit_error(msg: str = "429 Too Many Requests"):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(429, request=req)
    return openai.RateLimitError(msg, response=resp, body=None)


def _server_error(msg: str = "503 Service Unavailable"):
    req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
    resp = httpx.Response(503, request=req)
    return openai.InternalServerError(msg, response=resp, body=None)


@pytest.fixture
def isolated_router(monkeypatch):
    """Router configured with groq, gemini, openrouter test keys and clean state."""
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_groq_key_1234567890")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaSyTestGeminiKey123456789012345")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "sk-or-test_openrouter_key_1234567890")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-proj-test_openai_key_1234567890")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "")
    monkeypatch.setattr(settings, "LLM_CACHE_ENABLED", False)
    monkeypatch.setattr(settings, "FORCE_LLM_TIMEOUT", False)
    monkeypatch.setattr(settings, "FORCE_BAD_JSON", False)
    monkeypatch.setattr(settings, "LLM_PROVIDER_COOLDOWN_SECONDS", 60)
    monkeypatch.setattr(settings, "LLM_MAX_ATTEMPTS", 4)

    router = LLMRouter()
    router.reset_state()
    return router


class TestFailoverAndCooldown:
    def test_429_rate_limit_fails_over_immediately_and_sets_cooldown(self, isolated_router, monkeypatch, db_session):
        import db.session as db_sess

        class _NoCloseSession:
            def __init__(self, s):
                self._s = s

            def add(self, obj):
                return self._s.add(obj)

            def commit(self):
                return self._s.commit()

            def close(self):
                pass

        monkeypatch.setattr(db_sess, "SessionLocal", lambda: _NoCloseSession(db_session))

        called_urls = []
        valid_json = '{"scenarios": [{"title": "Valid login", "category": "functional", "description": "Happy path", "preconditions": [], "steps": [{"order": 1, "action": "Login", "expected": "Success"}], "priority": "high"}]}'

        def fake_make_client(base_url, api_key, timeout):
            called_urls.append(base_url)
            client = MagicMock()
            if "groq.com" in base_url:
                client.chat.completions.create.side_effect = _rate_limit_error()
            else:
                client.chat.completions.create.return_value = _fake_response(valid_json)
            return client

        monkeypatch.setattr(isolated_router, "_make_client", fake_make_client)

        result, meta = isolated_router.complete_json(
            role="requirement",
            prompt="User should log in",
            response_model=ScenarioListLLM,
        )

        assert len(result.scenarios) == 1
        assert meta["provider"] == "gemini"
        assert meta["status"] == "ok"
        assert len(called_urls) == 2
        assert "groq.com" in called_urls[0]
        assert "generativelanguage" in called_urls[1]

        # Groq should now be in cooldown and skipped on the next call
        next_candidates = [c["name"] for c in isolated_router.get_candidates("requirement")]
        assert "groq" not in next_candidates
        assert next_candidates[0] == "gemini"

        # DB audit logs recorded without leaking keys
        logs = db_session.query(LLMCallLog).order_by(LLMCallLog.created_at.asc()).all()
        assert len(logs) == 2
        assert logs[0].provider == "groq"
        assert logs[0].status == "failed"
        assert logs[1].provider == "gemini"
        assert logs[1].status == "ok"
        assert logs[1].total_tokens == 165

    def test_5xx_chain_failover_reaches_third_provider(self, isolated_router, monkeypatch):
        valid_inv = '{"root_cause": "Auth token expired", "confidence_score": 88, "evidence_citations": ["401 Unauthorized"], "failure_category": "auth_error", "suggested_action": "Refresh token"}'

        def fake_make_client(base_url, api_key, timeout):
            client = MagicMock()
            if "generativelanguage" in base_url or "groq.com" in base_url:
                client.chat.completions.create.side_effect = _server_error()
            else:
                client.chat.completions.create.return_value = _fake_response(valid_inv)
            return client

        monkeypatch.setattr(isolated_router, "_make_client", fake_make_client)

        result, meta = isolated_router.complete_json(
            role="investigation",
            prompt="Analyze 401 failure",
            response_model=InvestigationLLM,
        )
        assert meta["provider"] == "openrouter"
        assert result.confidence_score == 88

    def test_force_llm_timeout_exhausts_providers(self, isolated_router, monkeypatch):
        monkeypatch.setattr(settings, "FORCE_LLM_TIMEOUT", True)
        with pytest.raises(LLMRouterError, match="Forced timeout"):
            isolated_router.complete_json(
                role="requirement",
                prompt="Test timeout",
                response_model=ScenarioListLLM,
            )


class TestJsonValidationAndRepair:
    def test_force_bad_json_triggers_single_repair_retry(self, isolated_router, monkeypatch):
        monkeypatch.setattr(settings, "FORCE_BAD_JSON", True)
        repaired_json = '```json\n{"scenarios": [{"title": "Repaired login", "category": "functional", "description": "ok", "preconditions": [], "steps": [], "priority": "medium"}]}\n```'

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _fake_response(repaired_json)
        monkeypatch.setattr(isolated_router, "_make_client", lambda *a, **kw: mock_client)

        result, meta = isolated_router.complete_json(
            role="requirement",
            prompt="Test repair",
            response_model=ScenarioListLLM,
        )
        assert meta["status"] == "repaired"
        assert result.scenarios[0].title == "Repaired login"
        assert mock_client.chat.completions.create.call_count == 1  # repair call only (first was FORCE_BAD_JSON)


class TestCachingAndRedaction:
    def test_prompt_hash_cache_returns_cached_without_second_api_call(self, isolated_router, monkeypatch):
        monkeypatch.setattr(settings, "LLM_CACHE_ENABLED", True)
        valid_json = '{"scenarios": [{"title": "Cached scenario", "category": "functional", "description": "ok", "preconditions": [], "steps": [], "priority": "low"}]}'
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _fake_response(valid_json)
        monkeypatch.setattr(isolated_router, "_make_client", lambda *a, **kw: mock_client)

        _, meta1 = isolated_router.complete_json(
            role="requirement",
            prompt="Cacheable requirement",
            response_model=ScenarioListLLM,
        )
        _, meta2 = isolated_router.complete_json(
            role="requirement",
            prompt="Cacheable requirement",
            response_model=ScenarioListLLM,
        )
        assert meta1["cached"] is False
        assert meta2["cached"] is True
        assert mock_client.chat.completions.create.call_count == 1

    def test_secret_and_pii_redaction(self, isolated_router, monkeypatch):
        captured_messages = []
        valid_inv = '{"root_cause": "Bad credentials", "confidence_score": 80, "evidence_citations": [], "failure_category": "auth", "suggested_action": "Rotate"}'

        def fake_make_client(base_url, api_key, timeout):
            client = MagicMock()

            def _create(**kwargs):
                captured_messages.extend(kwargs["messages"])
                return _fake_response(valid_inv)

            client.chat.completions.create.side_effect = _create
            return client

        monkeypatch.setattr(isolated_router, "_make_client", fake_make_client)

        raw = (
            "Error for user john.doe@example.com with key sk-proj-abcdef1234567890 "
            "and gsk_supersecretkey123456 at D:\\Projects\\SecretRepo\\app.py "
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
        )
        assert "sk-proj-" not in redact_sensitive(raw)
        assert "gsk_supersecret" not in redact_sensitive(raw)
        assert "john.doe@example.com" not in redact_sensitive(raw)
        assert "D:\\Projects" not in redact_sensitive(raw)

        isolated_router.complete_json(
            role="investigation",
            prompt=raw,
            response_model=InvestigationLLM,
        )
        sent_text = captured_messages[0]["content"]
        assert "sk-proj-" not in sent_text
        assert "gsk_supersecret" not in sent_text
        assert "john.doe@example.com" not in sent_text
        assert "[REDACTED_API_KEY]" in sent_text
        assert "[REDACTED_EMAIL]" in sent_text


class TestStatusAndLogsEndpoints:
    def test_llm_status_and_logs_endpoints(self, client):
        status_resp = client.get("/api/v1/llm/status")
        assert status_resp.status_code == 200
        data = status_resp.json()
        assert "providers" in data
        assert "roles" in data
        names = {p["name"] for p in data["providers"]}
        assert {"groq", "gemini", "openrouter", "openai", "ollama"} == names
        # Ollama is last in every role chain (local last-resort fallback)
        for role_cfg in data["roles"].values():
            assert role_cfg["fallbacks"][-1] == "ollama"

        logs_resp = client.get("/api/v1/llm/logs")
        assert logs_resp.status_code == 200
        assert isinstance(logs_resp.json(), list)


class TestOllamaFallback:
    def test_ollama_used_last_with_its_own_timeout(self, monkeypatch):
        monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_groq_key_1234567890")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
        monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")
        monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
        monkeypatch.setattr(settings, "OLLAMA_MODEL", "local-model:latest")
        monkeypatch.setattr(settings, "OLLAMA_TIMEOUT_SECONDS", 321.0)
        monkeypatch.setattr(settings, "LLM_CACHE_ENABLED", False)
        monkeypatch.setattr(settings, "LLM_MAX_ATTEMPTS", 0)
        router = LLMRouter()
        cands = router.get_candidates("investigation")
        assert [c["name"] for c in cands] == ["groq", "ollama"]
        assert cands[-1]["base_url"] == "http://localhost:11434/v1"
        assert cands[-1]["model"] == "local-model:latest"

        seen = []

        def fake_invoke(candidate, messages, temperature, max_tokens, timeout, force_bad_json=False):
            seen.append((candidate["name"], timeout))
            if candidate["name"] == "groq":
                raise _rate_limit_error()
            return ('{"root_cause": "x", "confidence_score": 50, "evidence_citations": [], '
                    '"failure_category": "c", "suggested_action": "a"}', 1, 1, 2)

        monkeypatch.setattr(router, "_invoke_once", fake_invoke)
        _, meta = router.complete_json(role="investigation", prompt="p", response_model=InvestigationLLM)
        assert meta["provider"] == "ollama"
        assert seen == [("groq", float(settings.LLM_TIMEOUT_STRONG)), ("ollama", 321.0)]

    def test_ollama_disabled_without_model(self, monkeypatch):
        monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
        monkeypatch.setattr(settings, "OLLAMA_MODEL", "")
        assert LLMRouter()._resolve_provider("ollama") is None


class TestAgentIntegration:
    def test_requirement_agent_uses_router_and_raises_when_unavailable(self, isolated_router, monkeypatch):
        import agents.requirement_agent as req_mod
        from agents.requirement_agent import RequirementAgent

        valid_json = '{"ambiguities": [], "scenarios": [{"title": "Login with SSO", "category": "functional", "description": "SSO flow", "preconditions": [], "steps": [{"order": 1, "action": "Click SSO", "expected": "Redirect"}], "priority": "high"}]}'
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _fake_response(valid_json)
        monkeypatch.setattr(isolated_router, "_make_client", lambda *a, **kw: mock_client)
        monkeypatch.setattr(req_mod, "get_llm_router", lambda: isolated_router)

        res = RequirementAgent().run("User should log in with SSO", rag_enabled=False)
        assert res["used_llm"] is True
        assert res["scenarios"][0]["title"] == "Login with SSO"

        # No template fallback: an outage surfaces as LLMRouterError
        monkeypatch.setattr(settings, "FORCE_LLM_TIMEOUT", True)
        with pytest.raises(LLMRouterError):
            RequirementAgent().run("User should log in with SSO", rag_enabled=False)

    def test_investigation_agent_uses_router_for_non_rule_failure(self, isolated_router, monkeypatch):
        import agents.investigation_agent as inv_mod
        from agents.investigation_agent import InvestigationAgent

        valid_inv = '{"root_cause": "OAuth state mismatch", "confidence_score": 82, "evidence_citations": ["invalid_state"], "failure_category": "oauth_error", "suggested_action": "Check session cookie"}'
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = _fake_response(valid_inv)
        monkeypatch.setattr(isolated_router, "_make_client", lambda *a, **kw: mock_client)
        monkeypatch.setattr(inv_mod, "get_llm_router", lambda: isolated_router)

        res = InvestigationAgent().run(
            execution_id="exec-1",
            error_message="CustomOAuthException: invalid_state",
            logs="OAuth callback returned invalid_state",
        )
        assert res["source"] == "llm"
        assert res["root_cause"] == "OAuth state mismatch"
        # verified citation, no human history → confidence equals the LLM's own estimate
        assert res["confidence_score"] == 82
        assert res["needs_human_review"] is False
