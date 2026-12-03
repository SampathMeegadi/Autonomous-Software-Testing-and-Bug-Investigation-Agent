import pytest

def test_api_01_openapi_schema(client):
    """API-01: OpenAPI schema matches contract."""
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    paths = schema.get("paths", {})
    # Core endpoints must be present
    assert "/health" in paths
    assert "/api/v1/requirements" in paths or "/api/v1/test-runs" in paths
    assert "/api/v1/test-cases" in paths
    assert "/api/v1/executions" in paths
    assert "/api/v1/investigations" in paths
    assert "/api/v1/bug-reports" in paths
    assert "/api/v1/metrics" in paths

def test_api_02_unknown_ids_error_shape(client):
    """API-02: Unknown IDs return 404 with error detail."""
    resp = client.get("/api/v1/requirements/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
    data = resp.json()
    assert "detail" in data

def test_api_04_health_returns_200(client):
    """API-04: GET /health returns 200."""
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"

def test_api_06_illegal_state_transition_handling(client, db_session):
    """API-06: Illegal transitions return 4xx with a machine-readable error code."""
    from pipeline_helpers import confirm, investigate, seed_failed_execution
    inv = investigate(client, seed_failed_execution(db_session, error="E   AssertionError: Could not click x").id)
    confirm(client, inv["id"])
    bug = client.post("/api/v1/bug-reports", json={"investigation_id": inv["id"]}).json()
    cases = [
        ({"status": "fixed"}, 409, "conflict"),             # draft → fixed
        ({"status": "closed"}, 422, "invalid_status"),      # unknown status
        ({"status": "approved"}, 422, "bad_request"),       # approval without approver
    ]
    for body, code, err in cases:
        resp = client.patch(f"/api/v1/bug-reports/{bug['id']}", json=body)
        assert resp.status_code == code
        assert resp.json()["detail"]["error"]["code"] == err
