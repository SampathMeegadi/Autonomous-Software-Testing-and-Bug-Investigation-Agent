from __future__ import annotations
"""
In-memory live-session hub (one per backend process — run uvicorn with a single worker).

Each live execution has a LiveSession:
  - the INGEST socket: the pytest subprocess sends hello / frame / step / console /
    network / paused / resumed / done messages, and receives pause / resume / slowmo
  - at most ONE VIEWER socket (the dashboard). The first viewer keeps the slot; a later
    one is rejected with close code 4409 and only sees the final result elsewhere.

The hub keeps the last hello, step states, newest frame and recent logs so a viewer who
connects late sees the current state at once. Nothing is persisted: a session is
dropped LIVE_RETAIN_SECONDS after it finishes (live only, no replay).

Frames are never queued for a slow viewer: only the newest pending frame is kept, so a
slow connection can never back-pressure the test.
"""

import asyncio
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field

from fastapi import WebSocket

logger = logging.getLogger(__name__)

VIEWER_TAKEN_CODE = 4409
LIVE_RETAIN_SECONDS = 60
_MAX_LOG = 200


@dataclass
class LiveSession:
    execution_id: str
    test_run_id: str | None = None
    token: str | None = None
    ingest: WebSocket | None = None
    viewer: WebSocket | None = None
    hello: dict | None = None
    steps: dict = field(default_factory=dict)          # idx -> last step message
    last_frame: dict | None = None
    console: list = field(default_factory=list)
    network: list = field(default_factory=list)
    paused: bool = False
    slowmo_ms: int | None = None
    done: dict | None = None
    status: str = "waiting"                             # waiting | running | paused | passed | failed | error
    finished_at: float | None = None
    # viewer send pipeline
    _queue: asyncio.Queue | None = None
    _pending_frame: dict | None = None
    _wake: asyncio.Event | None = None
    _sender: asyncio.Task | None = None
    _loop: object = None

    def snapshot(self) -> list[dict]:
        """Messages that bring a newly attached viewer up to date."""
        msgs: list[dict] = [{"type": "state", "status": self.status, "paused": self.paused,
                             "slowmo_ms": self.slowmo_ms, "execution_id": self.execution_id}]
        if self.hello:
            msgs.append(self.hello)
        msgs += [self.steps[k] for k in sorted(self.steps)]
        msgs += self.console[-50:] + self.network[-50:]
        if self.last_frame:
            msgs.append(self.last_frame)
        if self.done:
            msgs.append(self.done)
        return msgs


class LiveHub:
    def __init__(self) -> None:
        self._sessions: dict[str, LiveSession] = {}
        self._lock = threading.Lock()

    # ── registration (called from runner threads) ───────────────
    def register(self, execution_id: str, test_run_id: str | None = None, slowmo_ms: int | None = None) -> str:
        """Create (or reuse) the session for an execution and return its ingest token."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            s = self._sessions.get(execution_id) or LiveSession(execution_id=execution_id)
            s.token, s.test_run_id = token, test_run_id or s.test_run_id
            if s.slowmo_ms is None:
                s.slowmo_ms = slowmo_ms
            self._sessions[execution_id] = s
        return token

    def get(self, execution_id: str) -> LiveSession | None:
        return self._sessions.get(execution_id)

    def get_or_create(self, execution_id: str) -> LiveSession:
        with self._lock:
            s = self._sessions.get(execution_id)
            if s is None:
                s = self._sessions[execution_id] = LiveSession(execution_id=execution_id)
            return s

    def check_token(self, execution_id: str, token: str | None) -> bool:
        s = self._sessions.get(execution_id)
        return bool(s and s.token and token and secrets.compare_digest(s.token, token))

    def mark_finished(self, execution_id: str, status: str, error: str | None = None, retrying: bool = False) -> None:
        """Called by the runner when the live attempt's subprocess exits (the authoritative result)."""
        s = self._sessions.get(execution_id)
        if not s or s.done:
            return
        s.status = status
        s.done = {"type": "done", "status": status, "error": (error or "")[:2000] or None,
                  "retrying": retrying, "execution_id": execution_id}
        s.finished_at = time.time()
        self._push_threadsafe(s, s.done)

    def mark_final(self, execution_id: str, status: str) -> None:
        """Outcome after headless retries (the Execution record's final status)."""
        s = self._sessions.get(execution_id)
        if not s:
            return
        msg = {"type": "final", "status": status, "execution_id": execution_id}
        if s.done is not None:
            s.done["final_status"] = status
        self._push_threadsafe(s, msg)

    # ── viewer side ─────────────────────────────────────────────
    async def attach_viewer(self, s: LiveSession, ws: WebSocket) -> bool:
        if s.viewer is not None:
            return False
        s.viewer = ws
        s._queue = asyncio.Queue()
        s._wake = asyncio.Event()
        s._pending_frame = None
        s._loop = asyncio.get_running_loop()
        for msg in s.snapshot():
            self._enqueue(s, msg)
        s._sender = asyncio.create_task(self._send_loop(s, ws))
        return True

    async def detach_viewer(self, s: LiveSession, ws: WebSocket) -> None:
        if s.viewer is ws:
            s.viewer = None
            if s._sender:
                s._sender.cancel()
            s._sender = s._queue = s._wake = None
            s._pending_frame = None
            # Nobody is left to press Resume: don't hold the test for the full pause limit
            if s.paused and s.done is None:
                await self.send_control(s, {"type": "resume"})

    async def _send_loop(self, s: LiveSession, ws: WebSocket) -> None:
        try:
            while True:
                await s._wake.wait()
                s._wake.clear()
                while s._queue and not s._queue.empty():
                    await ws.send_text(json.dumps(s._queue.get_nowait()))
                frame, s._pending_frame = s._pending_frame, None
                if frame is not None:
                    await ws.send_text(json.dumps(frame))
        except asyncio.CancelledError:
            pass
        except Exception as e:  # viewer went away
            logger.debug(f"Live viewer send stopped for {s.execution_id}: {e}")

    def _enqueue(self, s: LiveSession, msg: dict) -> None:
        if s.viewer is None or s._queue is None:
            return
        if msg.get("type") == "frame":
            s._pending_frame = msg        # newest frame wins; never queue frames
        else:
            s._queue.put_nowait(msg)
        s._wake.set()

    def _push_threadsafe(self, s: LiveSession, msg: dict) -> None:
        loop = getattr(s, "_loop", None)
        if loop is not None and s.viewer is not None:
            loop.call_soon_threadsafe(self._enqueue, s, msg)

    # ── ingest side ─────────────────────────────────────────────
    def on_ingest(self, s: LiveSession, msg: dict) -> None:
        """Record a subprocess message and forward it to the viewer."""
        kind = msg.get("type")
        if kind == "hello":
            s.hello, s.status = msg, ("paused" if s.paused else "running")
        elif kind == "frame":
            s.last_frame = msg
        elif kind == "step":
            s.steps[int(msg.get("idx", 0))] = msg
        elif kind == "console":
            s.console = (s.console + [msg])[-_MAX_LOG:]
        elif kind == "network":
            s.network = (s.network + [msg])[-_MAX_LOG:]
        elif kind == "paused":
            s.paused, s.status = True, "paused"
        elif kind == "resumed":
            s.paused, s.status = False, "running"
        elif kind == "done":
            msg["execution_id"] = s.execution_id
            s.done, s.status, s.finished_at = msg, msg.get("status", "error"), time.time()
        else:
            return
        self._enqueue(s, msg)

    async def send_control(self, s: LiveSession, msg: dict) -> None:
        """Viewer → subprocess. Remember the setting so a late ingest connection gets it too."""
        kind = msg.get("type")
        if kind == "slowmo":
            from config.settings import settings
            s.slowmo_ms = max(0, min(int(msg.get("ms") or 0), settings.LIVE_MAX_SLOWMO_MS))
            msg = {"type": "slowmo", "ms": s.slowmo_ms}
            self._enqueue(s, {"type": "state", "status": s.status, "paused": s.paused, "slowmo_ms": s.slowmo_ms,
                              "execution_id": s.execution_id})
        elif kind not in ("pause", "resume"):
            return
        if s.ingest is not None:
            try:
                await s.ingest.send_text(json.dumps(msg))
            except Exception as e:
                logger.debug(f"Could not forward control to {s.execution_id}: {e}")

    def initial_controls(self, s: LiveSession) -> list[dict]:
        out = []
        if s.slowmo_ms is not None:
            out.append({"type": "slowmo", "ms": s.slowmo_ms})
        return out

    # ── housekeeping ────────────────────────────────────────────
    def prune(self) -> None:
        now = time.time()
        with self._lock:
            for eid in [e for e, s in self._sessions.items()
                        if s.finished_at and now - s.finished_at > LIVE_RETAIN_SECONDS and s.viewer is None]:
                self._sessions.pop(eid, None)

    def active(self) -> list[LiveSession]:
        """Registered sessions whose test has not finished yet."""
        return [s for s in list(self._sessions.values()) if s.token and s.done is None and s.test_run_id]

    def for_run(self, test_run_id: str) -> LiveSession | None:
        for s in list(self._sessions.values()):
            if s.test_run_id == test_run_id:
                return s
        return None


hub = LiveHub()
