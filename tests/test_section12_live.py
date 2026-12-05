"""§12 Live view — stream the chosen test's browser into the dashboard.

Runs a real uvicorn server (the pytest subprocess must reach the backend's ingest socket)
and a real headless browser against the bundled target app.
"""

import json
import threading
import time

import pytest
import uvicorn
from websockets.sync.client import connect

from config.settings import settings
from db.models import Execution, PipelineEvent, TestCase
from live.hub import VIEWER_TAKEN_CODE, hub
from main import app
from pipeline_helpers import VALID_LOGIN_PLAN, WRONG_EXPECTATION_PLAN, generate_case

pytestmark = pytest.mark.browser


@pytest.fixture
def live_server(client, monkeypatch):
    """The app on a real port (dependency overrides from `client` stay active)."""
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "live test server did not start"
    monkeypatch.setattr(settings, "LIVE_INGEST_URL", f"ws://127.0.0.1:{port}")
    monkeypatch.setattr(settings, "LIVE_DEFAULT_SLOWMO_MS", 100)
    monkeypatch.setattr(settings, "LIVE_VIEW_ENABLED", True)
    yield f"ws://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def _run_live(db_session, case: dict, origin: str, path: str = "/login"):
    """Execute `case` live in a thread; return (viewer messages, execution, second-viewer close code)."""
    from api.routes import _execute_one

    tc = db_session.query(TestCase).filter(TestCase.id == case["id"]).first()
    result: dict = {}

    def run():
        result["execution"] = _execute_one(db_session, tc, origin + path, 0, live=True)

    worker = threading.Thread(target=run)
    worker.start()
    deadline = time.time() + 15
    session = None
    while session is None and time.time() < deadline:
        session = hub.for_run(tc.test_run_id)
        time.sleep(0.05)
    assert session is not None, "live session was never registered"
    return session, worker, result


def _watch(ws_base: str, execution_id: str, until_s: float = 90) -> tuple[list[dict], int | None]:
    msgs: list[dict] = []
    second_code = None
    with connect(f"{ws_base}/api/v1/executions/{execution_id}/live", max_size=None, open_timeout=10) as viewer:
        # A second viewer is turned away while the first one watches
        with connect(f"{ws_base}/api/v1/executions/{execution_id}/live", open_timeout=10) as second:
            first = json.loads(second.recv(timeout=10))
            assert first == {"type": "rejected", "reason": "already_watched"}
            try:
                second.recv(timeout=5)
            except Exception:
                pass
            second_code = second.close_code
        deadline = time.time() + until_s
        while time.time() < deadline:
            try:
                msg = json.loads(viewer.recv(timeout=deadline - time.time()))
            except TimeoutError:
                break
            msgs.append(msg)
            if msg.get("type") == "done":
                # take the frames/steps already queued behind it, then stop
                try:
                    while True:
                        msgs.append(json.loads(viewer.recv(timeout=1)))
                except Exception:
                    break
    return msgs, second_code


def test_live_01_passing_test_streams_frames_steps_and_masks_password(client, fake_llm, allow_target, db_session, live_server):
    """LIVE-01: hello + frames + steps in order, password masked, single viewer, done=passed."""
    case = generate_case(client, fake_llm, allow_target, VALID_LOGIN_PLAN)
    session, worker, result = _run_live(db_session, case, allow_target)
    msgs, second_code = _watch(live_server, session.execution_id)
    worker.join(timeout=120)

    assert second_code == VIEWER_TAKEN_CODE
    hello = next(m for m in msgs if m["type"] == "hello")
    assert [s["idx"] for s in hello["steps"]] == [1, 2, 3, 4, 5, 6]
    assert hello["viewport"] == {"w": 1280, "h": 720}
    frames = [m for m in msgs if m["type"] == "frame"]
    assert len(frames) >= 3 and all(len(f["data"]) > 1000 for f in frames)

    passed_steps = [m["idx"] for m in msgs if m["type"] == "step" and m["state"] == "passed"]
    assert passed_steps == [1, 2, 3, 4, 5, 6]
    typed = {m["description"]: m["value"] for m in msgs if m["type"] == "step" and m.get("action") == "type"}
    assert typed["username"] == "alice"
    assert typed["password"] == "••••"
    assert not any("Wonderland#1" in json.dumps(m) for m in msgs if m["type"] != "frame")
    clicked = next(m for m in msgs if m["type"] == "step" and m.get("action") == "click" and m["state"] == "running")
    assert clicked["box"] and clicked["box"]["width"] > 0
    assert any(m["type"] == "network" for m in msgs)

    done = next(m for m in msgs if m["type"] == "done")
    assert done["status"] == "passed"
    ex = result["execution"]
    assert ex.mode == "live" and ex.status == "passed"
    assert ex.attempts[0].get("live") is True
    events = db_session.query(PipelineEvent).filter(PipelineEvent.subject_id == ex.id, PipelineEvent.step == "live_view").all()
    assert {e.status for e in events} >= {"started", "succeeded"}


def test_live_02_failure_freezes_on_failing_step_and_keeps_evidence(client, fake_llm, allow_target, db_session, live_server):
    """LIVE-02: a failing test ends with step=failed + final frame + done=failed; evidence still saved."""
    case = generate_case(client, fake_llm, allow_target, WRONG_EXPECTATION_PLAN)
    session, worker, result = _run_live(db_session, case, allow_target)
    msgs, _ = _watch(live_server, session.execution_id)
    worker.join(timeout=120)

    failed = [m for m in msgs if m["type"] == "step" and m["state"] == "failed"]
    assert len(failed) == 1 and failed[0]["error"]
    last_step_at = max(i for i, m in enumerate(msgs) if m["type"] == "step")
    assert any(m["type"] == "frame" for m in msgs[last_step_at:]), "no freeze frame after the failing step"
    done = next(m for m in msgs if m["type"] == "done")
    assert done["status"] == "failed"
    ex = db_session.query(Execution).filter(Execution.id == session.execution_id).first()
    db_session.refresh(ex)
    assert ex.status == "failed" and ex.screenshot_path


def test_live_03_viewer_auth_and_unknown_execution(client, live_server, monkeypatch):
    """LIVE-03: non-live execution ids are refused; ingest needs the per-execution token."""
    with connect(f"{live_server}/api/v1/executions/does-not-exist/live", open_timeout=5) as ws:
        with pytest.raises(Exception):
            ws.recv(timeout=5)
        assert ws.close_code == 4404
    hub.register("exec-token-check")
    from websockets.exceptions import InvalidStatus
    with pytest.raises(InvalidStatus) as rejected:
        connect(f"{live_server}/internal/live/exec-token-check?token=wrong", open_timeout=5)
    assert rejected.value.response.status_code == 403


def test_live_04_live_status_endpoint(client, fake_llm, allow_target):
    """LIVE-04: approval with live_scenario_id records the choice; /live reports it."""
    from pipeline_helpers import create_run

    run = create_run(client, target_url=allow_target + "/login")
    scenarios = client.get(f"/api/v1/requirements/{run['id']}/scenarios").json()
    ids = [s["id"] for s in scenarios]
    bad = client.post(f"/api/v1/test-runs/{run['id']}/scenarios/approve",
                      json={"scenario_ids": ids[:1], "live_scenario_id": "not-approved"})
    assert bad.status_code == 400
    ok = client.post(f"/api/v1/test-runs/{run['id']}/scenarios/approve",
                     json={"scenario_ids": ids, "live_scenario_id": ids[-1]})
    assert ok.status_code == 200 and ok.json()["live_scenario_id"] == ids[-1]
    flags = {s["id"]: s["watch_live"] for s in client.get(f"/api/v1/requirements/{run['id']}/scenarios").json()}
    assert flags[ids[-1]] is True and sum(flags.values()) == 1
    status = client.get(f"/api/v1/test-runs/{run['id']}/live").json()
    assert status["status"] == "waiting" and status["execution_id"] is None


def test_live_05_new_start_never_shows_previous_result(client, db_session):
    """LIVE-05: while a run is starting again, /live must not return the previous (finished) live execution."""
    from db.models import Scenario, TestRun

    run = TestRun(requirement_text="r", target_url="http://localhost:8080/login", status="completed")
    db_session.add(run)
    db_session.flush()
    sc = Scenario(test_run_id=run.id, title="s", category="functional", steps=[], is_approved=True, watch_live=True)
    db_session.add(sc)
    db_session.flush()
    tc = TestCase(test_run_id=run.id, scenario_id=sc.id, title="t", framework="playwright", test_code="#")
    db_session.add(tc)
    db_session.flush()
    old = Execution(test_run_id=run.id, test_case_id=tc.id, target_url=run.target_url, status="passed", mode="live")
    db_session.add(old)
    run.live_test_case_id = tc.id
    db_session.commit()

    at_rest = client.get(f"/api/v1/test-runs/{run.id}/live").json()
    assert at_rest["execution_id"] == old.id and at_rest["status"] == "passed"

    run.status, run.live_execution_id = "running", None   # what the execute endpoints do on a new start
    db_session.commit()
    starting = client.get(f"/api/v1/test-runs/{run.id}/live").json()
    assert starting["execution_id"] is None and starting["status"] == "waiting"
