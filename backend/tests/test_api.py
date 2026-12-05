"""
Unit tests for Phase 1 MVP API endpoints.

Tests cover:
  - Health check
  - Requirement creation + scenario generation
  - Scenario listing, editing, approval
  - Test case generation (mocked browser)
  - Execution with allow-list enforcement
  - Error cases (404, 422, 409)
"""

from unittest.mock import patch


# ── Health ─────────────────────────────────────────────────────

class TestHealthEndpoint:
    def test_health_returns_200(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert "app" in data
        assert "version" in data


# ── Requirements ───────────────────────────────────────────────

class TestRequirementEndpoints:
    def test_create_requirement_returns_201(self, client):
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        assert resp.status_code == 201
        data = resp.json()
        assert data["id"]
        assert data["requirement"] == "User should be able to log in with valid username and password"
        assert data["status"] in ("scenarios_ready", "needs_clarification", "analyzing")
        assert data["scenario_count"] >= 1

    def test_create_requirement_too_short(self, client):
        resp = client.post("/api/v1/requirements", json={"requirement": "short"})
        assert resp.status_code == 422

    def test_create_requirement_missing_body(self, client):
        resp = client.post("/api/v1/requirements", json={})
        assert resp.status_code == 422

    def test_create_requirement_with_disallowed_url(self, client):
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid credentials",
            "target_url": "https://evil-site.com/admin"
        })
        assert resp.status_code == 422

    def test_list_requirements_empty(self, client):
        resp = client.get("/api/v1/requirements")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_requirements_after_create(self, client):
        client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        resp = client.get("/api/v1/requirements")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_get_requirement_by_id(self, client):
        create_resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        run_id = create_resp.json()["id"]

        resp = client.get(f"/api/v1/requirements/{run_id}")
        assert resp.status_code == 200
        assert resp.json()["id"] == run_id

    def test_get_requirement_not_found(self, client):
        resp = client.get("/api/v1/requirements/nonexistent-id")
        assert resp.status_code == 404


# ── Scenarios ─────────────────────────────────────────────────

class TestScenarioEndpoints:
    def _create_run(self, client) -> str:
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        return resp.json()["id"]

    def test_list_scenarios(self, client):
        run_id = self._create_run(client)
        resp = client.get(f"/api/v1/requirements/{run_id}/scenarios")
        assert resp.status_code == 200
        scenarios = resp.json()
        assert len(scenarios) >= 1
        # Check scenario structure
        s = scenarios[0]
        assert "id" in s
        assert "title" in s
        assert "category" in s
        assert s["category"] in ("functional", "negative", "boundary", "security")

    def test_approve_scenario(self, client):
        run_id = self._create_run(client)
        scenarios = client.get(f"/api/v1/requirements/{run_id}/scenarios").json()
        sid = scenarios[0]["id"]

        resp = client.patch(f"/api/v1/requirements/{run_id}/scenarios/{sid}", json={
            "is_approved": True
        })
        assert resp.status_code == 200
        assert resp.json()["is_approved"] is True

    def test_edit_scenario(self, client):
        run_id = self._create_run(client)
        scenarios = client.get(f"/api/v1/requirements/{run_id}/scenarios").json()
        sid = scenarios[0]["id"]

        resp = client.patch(f"/api/v1/requirements/{run_id}/scenarios/{sid}", json={
            "title": "Updated Title",
            "priority": "critical"
        })
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated Title"
        assert resp.json()["priority"] == "critical"

    def test_scenario_not_found(self, client):
        run_id = self._create_run(client)
        resp = client.patch(f"/api/v1/requirements/{run_id}/scenarios/fake-id", json={
            "title": "Nope"
        })
        assert resp.status_code == 404


# ── Test Cases ─────────────────────────────────────────────────

class TestTestCaseEndpoints:
    @patch("api.routes.test_gen_agent")
    def test_generate_test_cases(self, mock_agent, client):
        # Create and approve a scenario
        run_id = self._create_and_approve(client)

        # Mock the agent to avoid a real browser
        mock_agent.inspect_dom.return_value = {"status": "ok", "url": "https://the-internet.herokuapp.com/login",
                                               "title": "Login", "elements": []}
        mock_agent.run.return_value = {
            "test_code": "def test_example(): pass",
            "file_path": "/tmp/test_mock.py",
            "selectors": [{"name": "username", "primary": "By.ID, 'username'", "fallbacks": []}],
            "framework": "playwright",
        }

        resp = client.post("/api/v1/test-cases/generate", json={
            "test_run_id": run_id,
            "target_url": "https://the-internet.herokuapp.com/login"
        })
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "generating"
        assert data["scenario_count"] >= 1

        # Poll run status & generated test cases after BackgroundTasks completion
        run_resp = client.get(f"/api/v1/test-runs/{run_id}")
        assert run_resp.status_code == 200
        assert run_resp.json()["status"] == "ready_to_execute"

        cases_resp = client.get(f"/api/v1/test-cases?test_run_id={run_id}")
        assert cases_resp.status_code == 200
        assert len(cases_resp.json()) >= 1

    def test_generate_without_approved_scenarios(self, client):
        create_resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        run_id = create_resp.json()["id"]

        resp = client.post("/api/v1/test-cases/generate", json={
            "test_run_id": run_id,
            "target_url": "https://the-internet.herokuapp.com/login"
        })
        assert resp.status_code == 400

    def test_generate_with_disallowed_url(self, client):
        run_id = self._create_and_approve(client)
        resp = client.post("/api/v1/test-cases/generate", json={
            "test_run_id": run_id,
            "target_url": "https://evil.com"
        })
        assert resp.status_code == 422

    def test_list_test_cases_empty(self, client):
        resp = client.get("/api/v1/test-cases")
        assert resp.status_code == 200
        assert resp.json() == []

    def _create_and_approve(self, client) -> str:
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password"
        })
        run_id = resp.json()["id"]
        scenarios = client.get(f"/api/v1/requirements/{run_id}/scenarios").json()
        sid = scenarios[0]["id"]
        client.patch(f"/api/v1/requirements/{run_id}/scenarios/{sid}", json={"is_approved": True})
        return run_id


# ── Executions ─────────────────────────────────────────────────

class TestExecutionEndpoints:
    def test_execution_disallowed_url(self, client):
        resp = client.post("/api/v1/executions", json={
            "test_case_id": "fake-id",
            "target_url": "https://production.company.com"
        })
        assert resp.status_code == 422

    def test_execution_test_case_not_found(self, client):
        resp = client.post("/api/v1/executions", json={
            "test_case_id": "nonexistent-id",
            "target_url": "https://the-internet.herokuapp.com/login"
        })
        assert resp.status_code == 404

    def test_list_executions_empty(self, client):
        resp = client.get("/api/v1/executions")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_get_execution_not_found(self, client):
        resp = client.get("/api/v1/executions/fake-id")
        assert resp.status_code == 404


# ── Allow-list Enforcement ─────────────────────────────────────

class TestAllowListEnforcement:
    """FR8: Verify URL allow-list is enforced consistently."""

    def test_requirement_with_allowed_url(self, client):
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password",
            "target_url": "https://the-internet.herokuapp.com/login"
        })
        assert resp.status_code == 201

    def test_requirement_with_disallowed_url(self, client):
        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid username and password",
            "target_url": "https://production.company.com"
        })
        assert resp.status_code == 422
        assert "environment_not_allowed" in str(resp.json())


class TestClarificationAndGuards:
    """Verify FR2 clarification resume, FR3 unapproved execution block, FR18 regression run, and NFR-17 path sanitization."""

    def test_clarify_ambiguous_requirement_resumes_generation(self, client):
        create_resp = client.post("/api/v1/requirements", json={
            "requirement": "Users should be able to reset their password easily.",
            "target_url": "https://the-internet.herokuapp.com/login",
        })
        assert create_resp.status_code == 201
        run = create_resp.json()
        assert run["status"] == "needs_clarification"
        assert run["scenario_count"] == 0
        assert len(run["clarifying_questions"]) >= 1

        clarify_resp = client.post(f"/api/v1/requirements/{run['id']}/clarify", json={
            "answers": ["Send a 15-minute reset link to verified email and require 12+ character password."],
        })
        assert clarify_resp.status_code == 200
        resumed = clarify_resp.json()
        assert resumed["status"] == "scenarios_ready"
        assert resumed["scenario_count"] >= 1
        assert resumed["clarifying_questions"] == []

    def test_execute_unapproved_scenario_blocked(self, client, db_session):
        from db.models import TestRun, Scenario, TestCase
        run = TestRun(requirement_text="Login flow test", target_url="https://the-internet.herokuapp.com/login")
        db_session.add(run)
        db_session.flush()
        sc = Scenario(test_run_id=run.id, title="Unapproved", category="functional", is_approved=False, steps=[])
        db_session.add(sc)
        db_session.flush()
        tc = TestCase(
            test_run_id=run.id,
            scenario_id=sc.id,
            title="Unapproved TC",
            framework="playwright",
            test_code="def test_x(): pass",
            file_path="D:\\secret\\host\\path\\backend\\generated_tests\\test_x.py",
        )
        db_session.add(tc)
        db_session.commit()

        # NFR-17: list endpoint sanitizes host path
        list_resp = client.get("/api/v1/test-cases")
        assert list_resp.status_code == 200
        assert list_resp.json()[0]["file_path"] == "backend/generated_tests/test_x.py"

        # FR3: executing unapproved scenario is blocked
        exec_resp = client.post("/api/v1/executions", json={
            "test_case_id": tc.id,
            "target_url": "https://the-internet.herokuapp.com/login",
        })
        assert exec_resp.status_code == 400
        assert "scenario_not_approved" in str(exec_resp.json())

    @patch("api.routes.run_test_file")
    def test_execute_regression_test_requires_approval_then_records_result(self, mock_runner, client, db_session):
        from db.models import TestRun, Investigation, BugReport, RegressionTest, Execution, Scenario, TestCase
        run = TestRun(requirement_text="Login", target_url="https://the-internet.herokuapp.com/login")
        db_session.add(run)
        db_session.flush()
        sc = Scenario(test_run_id=run.id, title="Login", category="functional", is_approved=True, steps=[])
        db_session.add(sc)
        db_session.flush()
        tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title="TC", framework="playwright", test_code="pass")
        db_session.add(tc)
        db_session.flush()
        ex = Execution(test_run_id=run.id, test_case_id=tc.id, target_url="https://the-internet.herokuapp.com/login", status="failed")
        db_session.add(ex)
        db_session.flush()
        inv = Investigation(execution_id=ex.id, test_run_id=run.id, root_cause="Broken", confidence_score=90)
        db_session.add(inv)
        db_session.flush()
        bug = BugReport(investigation_id=inv.id, test_run_id=run.id, title="Bug", status="fixed")
        db_session.add(bug)
        db_session.flush()
        rt = RegressionTest(
            bug_report_id=bug.id,
            test_run_id=run.id,
            title="Regression: Bug",
            test_code="def test_reg(): assert True",
            file_path="backend/generated_tests/reg.py",
        )
        db_session.add(rt)
        db_session.commit()
        assert rt.status == "pending_approval"

        mock_runner.return_value = {"status": "passed", "duration_ms": 120, "retry_count": 0, "logs": "ok"}
        blocked = client.post(f"/api/v1/regression-tests/{rt.id}/execute", json={})
        assert blocked.status_code == 409  # not in the suite until a human approves it

        approve = client.post(f"/api/v1/regression-tests/{rt.id}/approve", json={"approved_by": "qa-lead"})
        assert approve.status_code == 200
        assert approve.json()["status"] == "approved"

        resp = client.post(f"/api/v1/regression-tests/{rt.id}/execute", json={})
        assert resp.status_code == 200
        assert resp.json()["regression_test"]["last_run_status"] == "passed"


ADMIN_KEY = "test-admin-key"


class TestHybridAllowList:
    """FR8: allow-list changes are admin-only; hard security/production blocklist."""

    def test_allow_list_changes_require_admin_key(self, client, monkeypatch):
        from config.settings import settings
        monkeypatch.setattr(settings, "ADMIN_API_KEY", "")
        assert client.post("/api/v1/environments", json={"url": "https://qa-app.example.org"}).status_code == 403
        monkeypatch.setattr(settings, "ADMIN_API_KEY", ADMIN_KEY)
        # the normal API key is not enough, even from localhost
        assert client.post("/api/v1/environments", json={"url": "https://qa-app.example.org"}).status_code == 401
        assert client.post("/api/v1/environments", json={"url": "https://qa-app.example.org"},
                           headers={"X-Admin-Key": "wrong"}).status_code == 401
        assert client.delete("/api/v1/environments/x").status_code == 401

    def test_authorize_and_revoke_origin_lifecycle(self, client, monkeypatch):
        from config.settings import settings
        monkeypatch.setattr(settings, "ADMIN_API_KEY", ADMIN_KEY)
        admin = {"X-Admin-Key": ADMIN_KEY}

        resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid credentials",
            "target_url": "https://qa-app.example.org/login",
        })
        assert resp.status_code == 422
        err_details = resp.json()["detail"]["error"]["details"]
        assert err_details["can_authorize"] is True
        assert err_details["origin"] == "https://qa-app.example.org"

        add_resp = client.post("/api/v1/environments", json={"url": "https://qa-app.example.org/login", "label": "QA Staging"},
                               headers=admin)
        assert add_resp.status_code == 201
        env_id = add_resp.json()["id"]
        assert add_resp.json()["origin"] == "https://qa-app.example.org"

        ok_resp = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid credentials",
            "target_url": "https://qa-app.example.org/login",
        })
        assert ok_resp.status_code == 201

        del_resp = client.delete(f"/api/v1/environments/{env_id}", headers=admin)
        assert del_resp.status_code == 200
        blocked_again = client.post("/api/v1/requirements", json={
            "requirement": "User should be able to log in with valid credentials",
            "target_url": "https://qa-app.example.org/login",
        })
        assert blocked_again.status_code == 422

    def test_hard_blocks_metadata_userinfo_schemes_and_production(self, client, monkeypatch):
        from config.settings import settings
        monkeypatch.setattr(settings, "BLOCKED_PRODUCTION_DOMAINS", ["prod.company.com"])
        monkeypatch.setattr(settings, "ADMIN_API_KEY", ADMIN_KEY)

        for bad_url in [
            "file:///etc/passwd",
            "http://169.254.169.254/latest/meta-data/",
            "https://user@evil.com/login",
            "https://prod.company.com/login",
            "https://api.prod.company.com/v1",
        ]:
            env_resp = client.post("/api/v1/environments", json={"url": bad_url}, headers={"X-Admin-Key": ADMIN_KEY})
            assert env_resp.status_code == 422, f"Expected 422 for {bad_url}"

            req_resp = client.post("/api/v1/requirements", json={
                "requirement": "User should be able to log in with valid credentials",
                "target_url": bad_url,
            })
            assert req_resp.status_code == 422
            assert req_resp.json()["detail"]["error"]["details"]["can_authorize"] is False
