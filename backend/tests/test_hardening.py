"""
Automated tests for Milestone M1 Production Hardening:
  - R1a: Dynamic CORS from settings.ALLOWED_ORIGINS (JSON + CSV env parsing, anchored .env)
  - R1b: DEBUG=false, SQLAlchemy query log suppression, sanitized JSON 500 handler
  - R1c: API key authentication outside localhost (and proxy header bypass prevention)
  - R2: Async BackgroundTasks + polling for generate & test-runs execute, plus nginx.conf timeout check
"""

import json
import logging
import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from config.settings import Settings, settings
from db.models import BugReport, Execution, Investigation, RegressionTest, Scenario, TestCase, TestRun
from db.session import configure_sqlalchemy_logging, engine, get_db
from main import app


# ── R1a: Dynamic CORS & Settings Anchoring ───────────────────────

class TestDynamicCORSAndSettings:
    def test_cors_allows_configured_origin_and_blocks_unlisted_origin(self, client):
        # Allowed origin from settings.ALLOWED_ORIGINS
        allowed_origin = "http://localhost:5173"
        assert allowed_origin in settings.ALLOWED_ORIGINS

        preflight_ok = client.options(
            "/health",
            headers={
                "Origin": allowed_origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-API-Key, Content-Type",
            },
        )
        assert preflight_ok.status_code == 200
        assert preflight_ok.headers.get("access-control-allow-origin") == allowed_origin

        get_ok = client.get("/health", headers={"Origin": allowed_origin})
        assert get_ok.status_code == 200
        assert get_ok.headers.get("access-control-allow-origin") == allowed_origin

        # Unlisted origin must be blocked (no access-control-allow-origin header)
        evil_origin = "https://untrusted-attacker.example.org"
        preflight_blocked = client.options(
            "/health",
            headers={
                "Origin": evil_origin,
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight_blocked.headers.get("access-control-allow-origin") is None

        get_blocked = client.get("/health", headers={"Origin": evil_origin})
        assert get_blocked.status_code == 200
        assert get_blocked.headers.get("access-control-allow-origin") is None

    def test_allowed_origins_parses_csv_and_json_env(self, monkeypatch):
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example.org, https://admin.example.org")
        s_csv = Settings()
        assert s_csv.ALLOWED_ORIGINS == [
            "https://app.example.org",
            "https://admin.example.org",
        ]

        monkeypatch.setenv("ALLOWED_ORIGINS", json.dumps(["https://one.example.org", "https://two.example.org"]))
        s_json = Settings()
        assert s_json.ALLOWED_ORIGINS == [
            "https://one.example.org",
            "https://two.example.org",
        ]

    def test_settings_env_file_anchored_regardless_of_cwd(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        env_file = Path(Settings.model_config["env_file"])
        assert env_file.is_absolute()
        assert env_file.name == ".env"
        assert env_file.parent.name == "backend"


# ── R1b: DEBUG=false, Safe SQL Logging & 500 Handler ──────────────

class TestDebugModeAndSafeErrors:
    def test_secrets_live_only_in_gitignored_env(self):
        """
        Real provider keys belong in backend/.env, which must be gitignored.
        The committed template (.env.example) must hold placeholders only and DEBUG=false.
        Assertion messages never echo file contents (no secret leakage in CI logs).
        """
        import subprocess

        repo_root = Path(__file__).resolve().parents[2]
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", "backend/.env"], cwd=repo_root, capture_output=True
        )
        assert ignored.returncode == 0, "backend/.env must be gitignored"

        example = (repo_root / "backend" / ".env.example").read_text(encoding="utf-8")
        assert re.search(r"(?m)^DEBUG=false\s*$", example), ".env.example must set DEBUG=false"
        for var in ("ALLOWED_ORIGINS=", "API_KEY=", "ADMIN_API_KEY=", "OLLAMA_MODEL="):
            assert var in example, f".env.example must document {var.rstrip('=')}"
        live_key = re.compile(r"\b(sk-(proj|or)-[A-Za-z0-9_-]{12,}|sk-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,})")
        assert not live_key.search(example), ".env.example contains something that looks like a live key"

        tracked = subprocess.run(["git", "ls-files"], cwd=repo_root, capture_output=True, text=True).stdout.splitlines()
        leaking = []
        for rel in tracked:
            path = repo_root / rel
            if path.suffix in (".png", ".jpg", ".ico", ".lock") or not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
                # Obvious fixtures ("..._test_...", "abcdefghij...") are allowed in test code
                real = [m.group(0) for m in live_key.finditer(text)
                        if not re.search(r"test|abcdefghij|1234567890|supersecret|fake|dummy", m.group(0), re.IGNORECASE)]
                if real:
                    leaking.append(rel)
            except OSError:
                continue
        assert not leaking, f"Tracked files contain live-looking keys: {leaking}"

    def test_sqlalchemy_query_logging_disabled_when_debug_false(self, caplog, db_session):
        configure_sqlalchemy_logging(False)
        assert engine.echo is False
        assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING
        assert logging.getLogger("sqlalchemy.pool").level == logging.WARNING

        with caplog.at_level(logging.DEBUG, logger="sqlalchemy.engine"):
            db_session.add(TestRun(requirement_text="Check SQL log suppression", target_url="https://the-internet.herokuapp.com/login"))
            db_session.commit()
            _ = db_session.query(TestRun).all()

        sql_logs = [
            rec for rec in caplog.records
            if rec.name.startswith("sqlalchemy") and rec.levelno < logging.WARNING
        ]
        assert sql_logs == []

    def test_unhandled_exception_returns_sanitized_500_when_debug_false(self, monkeypatch, db_session):
        monkeypatch.setattr(settings, "DEBUG", False)

        def _boom(_db):
            raise RuntimeError("SELECT * FROM users -- C:\\secret\\internal\\path.py")

        def _override_db():
            yield db_session

        monkeypatch.setattr("api.routes._compute_coverage", _boom)
        app.dependency_overrides[get_db] = _override_db
        try:
            with TestClient(app, raise_server_exceptions=False) as c:
                resp = c.get("/api/v1/metrics/coverage")
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 500
        body = resp.json()
        assert body == {
            "error": {
                "code": "internal_error",
                "message": "Internal server error",
            }
        }
        raw = resp.text
        assert "Traceback" not in raw
        assert "SELECT * FROM" not in raw
        assert "secret" not in raw


# ── R1c: Authentication Outside Localhost ────────────────────────

class TestAuthOutsideLocalhost:
    def _seed_run_and_regression(self, db_session):
        run = TestRun(
            requirement_text="Auth test requirement",
            target_url="https://the-internet.herokuapp.com/login",
            status="scenarios_ready",
        )
        db_session.add(run)
        db_session.flush()

        sc = Scenario(
            test_run_id=run.id,
            title="Valid login",
            category="functional",
            is_approved=True,
            steps=[],
        )
        db_session.add(sc)
        db_session.flush()

        tc = TestCase(
            test_run_id=run.id,
            scenario_id=sc.id,
            title="Valid login TC",
            framework="playwright",
            test_code="def test_ok(): assert True",
            file_path="backend/generated_tests/test_ok.py",
        )
        db_session.add(tc)
        db_session.flush()

        ex = Execution(
            test_run_id=run.id,
            test_case_id=tc.id,
            target_url="https://the-internet.herokuapp.com/login",
            status="failed",
        )
        db_session.add(ex)
        db_session.flush()

        inv = Investigation(
            execution_id=ex.id,
            test_run_id=run.id,
            root_cause="Broken",
            confidence_score=90,
        )
        db_session.add(inv)
        db_session.flush()

        bug = BugReport(
            investigation_id=inv.id,
            test_run_id=run.id,
            title="Bug",
            status="fixed",
        )
        db_session.add(bug)
        db_session.flush()

        rt = RegressionTest(
            bug_report_id=bug.id,
            test_run_id=run.id,
            title="Regression test",
            test_code="def test_reg(): assert True",
            file_path="backend/generated_tests/test_reg.py",
        )
        db_session.add(rt)
        db_session.commit()
        return run.id, tc.id, rt.id

    def test_protected_endpoints_reject_unauthenticated_non_localhost(self, raw_client, db_session):
        run_id, tc_id, rt_id = self._seed_run_and_regression(db_session)

        protected_calls = [
            ("POST", "/api/v1/rag/ingest", None),
            ("POST", "/api/v1/mutations/run", None),
            ("POST", "/api/v1/executions", {"test_case_id": tc_id, "target_url": "https://the-internet.herokuapp.com/login"}),
            ("POST", "/api/v1/test-cases/generate", {"test_run_id": run_id, "target_url": "https://the-internet.herokuapp.com/login"}),
            ("POST", f"/api/v1/test-runs/{run_id}/execute", {"target_url": "https://the-internet.herokuapp.com/login"}),
            ("POST", f"/api/v1/requirements/{run_id}/execute", {"target_url": "https://the-internet.herokuapp.com/login"}),
            ("POST", f"/api/v1/regression-tests/{rt_id}/execute", {"target_url": "https://the-internet.herokuapp.com/login"}),
        ]

        for method, path, payload in protected_calls:
            resp = raw_client.request(method, path, json=payload)
            assert resp.status_code in (401, 403), f"{method} {path} unexpectedly returned {resp.status_code}"

            bad_key_resp = raw_client.request(
                method,
                path,
                json=payload,
                headers={"X-API-Key": "wrong-key"},
            )
            assert bad_key_resp.status_code == 401, f"{method} {path} with bad key returned {bad_key_resp.status_code}"

    def test_admin_endpoints_need_admin_key_even_on_localhost(self, db_session, monkeypatch):
        monkeypatch.setattr(settings, "ADMIN_API_KEY", "admin-secret")

        def _override_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_db
        try:
            with TestClient(app, client=("127.0.0.1", 54321)) as local_client:
                for method, path, payload in (
                    ("POST", "/api/v1/rag/reset", None),
                    ("POST", "/api/v1/environments", {"url": "https://qa-env.example.org"}),
                    ("DELETE", "/api/v1/environments/nonexistent-id", None),
                ):
                    no_key = local_client.request(method, path, json=payload,
                                                  headers={"X-API-Key": settings.API_KEY})
                    assert no_key.status_code == 401, f"{method} {path} must require the admin key"
                with patch("rag.vector_store.get_vector_store") as mock_store:
                    mock_store.return_value.reset.return_value = {"status": "reset", "count": 0}
                    ok = local_client.post("/api/v1/rag/reset", headers={"X-Admin-Key": "admin-secret"})
                    assert ok.status_code == 200
        finally:
            app.dependency_overrides.clear()

    def test_empty_api_key_fails_closed_outside_localhost(self, raw_client, monkeypatch):
        monkeypatch.setattr(settings, "API_KEY", "")
        resp = raw_client.post("/api/v1/rag/ingest")
        assert resp.status_code == 403

    def test_valid_api_key_and_bearer_succeed_outside_localhost(self, client, raw_client):
        expected_key = settings.API_KEY
        with patch("rag.ingest.ingest_corpus") as mock_ingest:
            mock_ingest.return_value = {"files_processed": 1, "total_chunks": 1, "collection_size": 1, "corpus_dir": "corpus"}
            ok_header = client.post("/api/v1/rag/ingest")
            assert ok_header.status_code == 200

            ok_bearer = raw_client.post(
                "/api/v1/rag/ingest",
                headers={"Authorization": f"Bearer {expected_key}"},
            )
            assert ok_bearer.status_code == 200

    def test_direct_localhost_allowed_and_proxied_localhost_blocked_without_key(self, db_session):
        expected_key = settings.API_KEY

        def _override_db():
            yield db_session

        app.dependency_overrides[get_db] = _override_db
        try:
            with patch("rag.ingest.ingest_corpus") as mock_ingest:
                mock_ingest.return_value = {"files_processed": 1, "total_chunks": 1, "collection_size": 1, "corpus_dir": "corpus"}
                with TestClient(app, client=("127.0.0.1", 54321)) as local_client:
                    # Direct localhost without forwarding headers succeeds
                    direct_resp = local_client.post("/api/v1/rag/ingest")
                    assert direct_resp.status_code == 200

                    # Proxied request from 127.0.0.1 with X-Forwarded-For / X-Real-IP / Forwarded requires API key
                    for hdr in (
                        {"X-Forwarded-For": "203.0.113.10"},
                        {"Forwarded": "for=203.0.113.10"},
                        {"X-Real-IP": "203.0.113.10"},
                    ):
                        proxied_resp = local_client.post("/api/v1/rag/ingest", headers=hdr)
                        assert proxied_resp.status_code == 401

                    # Proxied request WITH valid X-API-Key succeeds
                    authed_proxied = local_client.post(
                        "/api/v1/rag/ingest",
                        headers={
                            "X-Forwarded-For": "203.0.113.10",
                            "X-API-Key": expected_key,
                        },
                    )
                    assert authed_proxied.status_code == 200
        finally:
            app.dependency_overrides.clear()


# ── R2: Async BackgroundTasks + Polling & Reverse Proxy ──────────

class TestAsyncBackgroundJobsAndProxy:
    @patch("api.routes.test_gen_agent")
    def test_generate_runs_in_background_reuses_dom_and_polls_to_completion(self, mock_agent, client, db_session):
        run = TestRun(
            requirement_text="Login flow with multiple scenarios",
            target_url="https://the-internet.herokuapp.com/login",
            status="scenarios_ready",
        )
        db_session.add(run)
        db_session.flush()

        sc1 = Scenario(test_run_id=run.id, title="Valid login", category="functional", is_approved=True, steps=[])
        sc2 = Scenario(test_run_id=run.id, title="Invalid password", category="negative", is_approved=True, steps=[])
        db_session.add_all([sc1, sc2])
        db_session.commit()

        mock_agent.inspect_dom.return_value = {"url": "https://the-internet.herokuapp.com/login", "elements": [], "status": "ok"}
        mock_agent.run.side_effect = [
            {
                "test_code": "def test_1(): assert True",
                "file_path": "backend/generated_tests/test_1.py",
                "selectors": [],
                "framework": "playwright",
            },
            {
                "test_code": "def test_2(): assert True",
                "file_path": "backend/generated_tests/test_2.py",
                "selectors": [],
                "framework": "playwright",
            },
        ]

        gen_resp = client.post(
            "/api/v1/test-cases/generate",
            json={
                "test_run_id": run.id,
                "target_url": "https://the-internet.herokuapp.com/login",
            },
        )
        assert gen_resp.status_code == 202
        gen_data = gen_resp.json()
        assert gen_data["status"] == "generating"
        assert gen_data["scenario_count"] == 2
        assert gen_data["test_cases"] == []

        # inspect_dom called once for the entire batch
        assert mock_agent.inspect_dom.call_count == 1
        assert mock_agent.run.call_count == 2

        # Polling endpoints expose completed status and generated test cases
        run_status = client.get(f"/api/v1/test-runs/{run.id}")
        assert run_status.status_code == 200
        assert run_status.json()["status"] == "ready_to_execute"

        cases_resp = client.get(f"/api/v1/test-cases?test_run_id={run.id}")
        assert cases_resp.status_code == 200
        assert len(cases_resp.json()) == 2

    @patch("api.routes.test_gen_agent")
    def test_generate_background_failure_escalates_to_human(self, mock_agent, client, db_session):
        run = TestRun(
            requirement_text="Failing gen test",
            target_url="https://the-internet.herokuapp.com/login",
            status="scenarios_ready",
        )
        db_session.add(run)
        db_session.flush()
        sc = Scenario(test_run_id=run.id, title="Broken gen", category="functional", is_approved=True, steps=[])
        db_session.add(sc)
        db_session.commit()

        mock_agent.inspect_dom.return_value = {"url": "https://the-internet.herokuapp.com/login", "elements": [], "status": "ok"}
        mock_agent.run.side_effect = RuntimeError("Simulated generator crash")

        gen_resp = client.post(
            "/api/v1/test-cases/generate",
            json={
                "test_run_id": run.id,
                "target_url": "https://the-internet.herokuapp.com/login",
            },
        )
        assert gen_resp.status_code == 202

        run_status = client.get(f"/api/v1/test-runs/{run.id}")
        assert run_status.status_code == 200
        body = run_status.json()
        assert body["status"] == "needs_human"
        assert "Simulated generator crash" in body["escalation_reason"]
        assert body["generation_errors"][0]["title"] == "Broken gen"

    @patch("api.routes.run_test_file")
    def test_execute_test_run_returns_202_and_completes_via_background_tasks(self, mock_runner, client, db_session):
        run = TestRun(
            requirement_text="Execute full run async",
            target_url="https://the-internet.herokuapp.com/login",
            status="ready_to_execute",
        )
        db_session.add(run)
        db_session.flush()

        sc = Scenario(test_run_id=run.id, title="Valid login", category="functional", is_approved=True, steps=[])
        db_session.add(sc)
        db_session.flush()

        tc = TestCase(
            test_run_id=run.id,
            scenario_id=sc.id,
            title="Valid login test",
            framework="playwright",
            test_code="def test_login(): assert True",
            file_path="backend/generated_tests/test_login_async.py",
        )
        db_session.add(tc)
        db_session.commit()

        mock_runner.return_value = {
            "status": "passed",
            "duration_ms": 340,
            "retry_count": 0,
            "logs": "1 passed",
        }

        exec_resp = client.post(
            f"/api/v1/test-runs/{run.id}/execute",
            json={"target_url": "https://the-internet.herokuapp.com/login", "max_retries": 1},
        )
        assert exec_resp.status_code == 202
        exec_data = exec_resp.json()
        assert exec_data["status"] == "running"
        assert exec_data["test_case_count"] == 1
        assert exec_data["executions"] == []

        # Poll run & executions
        run_status = client.get(f"/api/v1/test-runs/{run.id}")
        assert run_status.status_code == 200
        assert run_status.json()["status"] == "completed"

        execs_resp = client.get(f"/api/v1/test-runs/{run.id}/executions")
        assert execs_resp.status_code == 200
        execs = execs_resp.json()
        assert len(execs) == 1
        assert execs[0]["status"] == "passed"
        assert execs[0]["duration_ms"] == 340

    def test_nginx_config_sets_high_proxy_read_timeout(self):
        repo_root = Path(__file__).resolve().parents[2]
        nginx_conf = repo_root / "deploy" / "nginx.conf"
        assert nginx_conf.exists(), "deploy/nginx.conf must exist"
        content = nginx_conf.read_text(encoding="utf-8")
        assert "/api/" in content
        assert "/health" in content
        assert "/screenshots/" in content
        timeouts = [int(m) for m in re.findall(r"proxy_read_timeout\s+(\d+)s;", content)]
        assert timeouts and max(timeouts) >= 180
