"""Unit tests for the live view: hub frame handling, pause limit, password masking."""

import asyncio
import json

from execution.live import MASK, LiveReporter
from live.hub import LiveHub


class _FakeWS:
    def __init__(self, delay: float = 0.0):
        self.sent: list[dict] = []
        self.delay = delay

    async def send_text(self, text: str) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        self.sent.append(json.loads(text))


def test_slow_viewer_gets_newest_frame_only_and_all_steps():
    async def scenario():
        hub = LiveHub()
        s = hub.get_or_create("e1")
        viewer = _FakeWS(delay=0.05)
        assert await hub.attach_viewer(s, viewer)
        assert not await hub.attach_viewer(s, _FakeWS())  # first viewer keeps the slot
        for i in range(50):
            hub.on_ingest(s, {"type": "frame", "data": f"f{i}"})
        hub.on_ingest(s, {"type": "step", "idx": 1, "state": "passed"})
        await asyncio.sleep(0.4)
        await hub.detach_viewer(s, viewer)
        return viewer.sent

    sent = asyncio.run(scenario())
    frames = [m["data"] for m in sent if m["type"] == "frame"]
    assert len(frames) < 50, "frames must not queue up behind a slow viewer"
    assert frames[-1] == "f49"
    assert any(m["type"] == "step" for m in sent)


def test_late_viewer_gets_snapshot():
    async def scenario():
        hub = LiveHub()
        s = hub.get_or_create("e2")
        hub.on_ingest(s, {"type": "hello", "steps": [{"idx": 1}]})
        hub.on_ingest(s, {"type": "step", "idx": 1, "state": "running"})
        hub.on_ingest(s, {"type": "frame", "data": "latest"})
        v = _FakeWS()
        await hub.attach_viewer(s, v)
        await asyncio.sleep(0.05)
        return v.sent

    kinds = [m["type"] for m in asyncio.run(scenario())]
    assert kinds[:2] == ["state", "hello"] and "step" in kinds and kinds[-1] == "frame"


def test_token_check():
    hub = LiveHub()
    token = hub.register("e3")
    assert hub.check_token("e3", token)
    assert not hub.check_token("e3", "nope") and not hub.check_token("other", token)


class _FakePage:
    def __init__(self):
        self.waited_ms = 0

    def wait_for_timeout(self, ms):
        self.waited_ms += ms

    def screenshot(self, **_):
        return b"x"


def _reporter(max_pause_s: int) -> LiveReporter:
    r = LiveReporter.__new__(LiveReporter)
    r.page, r.enabled, r.paused, r._cdp = _FakePage(), True, True, None
    r.max_pause_s, r.max_fps, r.quality, r._last_frame_at = max_pause_s, 10, 60, 0.0
    r.sent = []
    r.send = r.sent.append
    return r


def test_pause_auto_resumes_after_limit(monkeypatch):
    import execution.live as live_mod

    clock = {"t": 0.0}
    monkeypatch.setattr(live_mod.time, "monotonic", lambda: clock["t"])
    r = _reporter(max_pause_s=300)

    def advance(ms):
        clock["t"] += ms / 1000.0

    r.pump = advance
    r.wait_if_paused()
    assert r.paused is False
    assert r.sent[0] == {"type": "paused"}
    assert r.sent[-1] == {"type": "resumed", "reason": "timeout"}
    assert clock["t"] >= 300


def test_password_detection():
    r = _reporter(300)
    locator = {"strategies": [{"by": "id", "value": "user-password"}]}
    assert r._is_secret(None, locator, "secret field")
    assert r._is_secret(None, {"strategies": [{"by": "id", "value": "x"}]}, "Password")
    assert not r._is_secret(None, {"strategies": [{"by": "id", "value": "username"}]}, "username")
    assert MASK == "••••"


def test_new_columns_get_model_default_on_existing_sqlite_db(tmp_path):
    """Columns added to an existing DB must not be NULL for old rows (watch_live broke the scenarios API)."""
    from sqlalchemy import Boolean, Column, String, create_engine, text
    from sqlalchemy.orm import declarative_base

    from db.session import ensure_sqlite_columns

    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE things (id VARCHAR(36) PRIMARY KEY)'))
        conn.execute(text("INSERT INTO things (id) VALUES ('a')"))
    Base = declarative_base()

    class Thing(Base):
        __tablename__ = "things"
        id = Column(String(36), primary_key=True)
        flag = Column(Boolean, nullable=False, default=False)
        mode = Column(String(16), nullable=False, default="headless")

    ensure_sqlite_columns(engine, Base)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT flag, mode FROM things")).one() == (0, "headless")


def test_viewer_leaving_a_paused_test_resumes_it():
    async def scenario():
        hub = LiveHub()
        s = hub.get_or_create("e4")
        ingest, viewer = _FakeWS(), _FakeWS()
        s.ingest = ingest
        await hub.attach_viewer(s, viewer)
        await hub.send_control(s, {"type": "pause"})
        hub.on_ingest(s, {"type": "paused"})
        await hub.detach_viewer(s, viewer)
        return ingest.sent

    assert asyncio.run(scenario()) == [{"type": "pause"}, {"type": "resume"}]


def test_password_values_masked_in_logs():
    from execution.live import mask_secrets, secret_values_from_plan

    plan = {"steps": [
        {"action": "type", "description": "password", "value": "Wonderland#1", "strategies": [{"by": "id", "value": "x"}]},
        {"action": "type", "description": "username", "value": "alice", "strategies": [{"by": "id", "value": "user"}]},
        {"action": "type", "description": "new pwd", "value": "pw_{{unique}}", "strategies": []},
    ]}
    hidden = secret_values_from_plan(plan)
    assert hidden == ["Wonderland#1"]
    assert mask_secrets("E  value_3 = 'Wonderland#1' for alice", hidden) == "E  value_3 = '••••' for alice"


def test_password_in_step_description_is_masked():
    from execution.runner import live_steps_from_plan

    plan = {"steps": [
        {"action": "navigate", "description": "Open login page", "value": "/login"},
        {"action": "type", "description": "Enter password 'Wonderland#1' into password field", "value": "Wonderland#1",
         "strategies": [{"by": "id", "value": "password"}]},
    ]}
    steps = live_steps_from_plan(plan)
    assert steps[1]["description"] == "Enter password '••••' into password field"
    assert "Wonderland#1" not in str(steps)
