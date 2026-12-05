from __future__ import annotations
"""
Live view endpoints.

  WS  /api/v1/executions/{eid}/live   dashboard viewer (one per execution; later ones get close 4409)
  WS  /internal/live/{eid}?token=…    pytest subprocess ingest (localhost + per-execution token only)
  GET /api/v1/test-runs/{rid}/live    where the run's live execution is, for the dashboard to find it

Viewer auth follows require_auth_outside_localhost: direct localhost is allowed when
AUTH_ALLOW_LOCALHOST is on; otherwise the API key is sent as the WebSocket subprotocol
"apikey.<key>" (browsers cannot set headers on a WebSocket).
"""

import asyncio
import hmac
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from config.settings import settings
from db.models import Execution, TestCase, TestRun
from db.session import get_db
from live.hub import VIEWER_TAKEN_CODE, hub

logger = logging.getLogger(__name__)
router = APIRouter()

_LOCALHOST_HOSTS = {"127.0.0.1", "::1", "localhost"}
_FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")
_KEY_PROTOCOL_PREFIX = "apikey."
_MAX_INGEST_MESSAGE = 4 * 1024 * 1024


def _is_direct_localhost(ws: WebSocket) -> bool:
    host = ws.client.host if ws.client else ""
    return host in _LOCALHOST_HOSTS and not any(ws.headers.get(h) is not None for h in _FORWARDING_HEADERS)


def _viewer_auth(ws: WebSocket) -> tuple[bool, str | None]:
    """(allowed, subprotocol to echo back)."""
    protocols = [p.strip() for p in (ws.headers.get("sec-websocket-protocol") or "").split(",") if p.strip()]
    key_proto = next((p for p in protocols if p.startswith(_KEY_PROTOCOL_PREFIX)), None)
    if settings.AUTH_ALLOW_LOCALHOST and _is_direct_localhost(ws):
        return True, key_proto
    configured = (settings.API_KEY or "").strip()
    if not configured or not key_proto:
        return False, None
    provided = key_proto[len(_KEY_PROTOCOL_PREFIX):]
    return hmac.compare_digest(provided.encode(), configured.encode()), key_proto


def _record_event(test_run_id: str | None, execution_id: str, status: str, detail: str | None = None) -> None:
    """Audit trail (pipeline_events, step "live_view"): paused / resumed (reason: user | timeout)."""
    from db.models import PipelineEvent
    from db.session import SessionLocal

    db = SessionLocal()
    try:
        db.add(PipelineEvent(test_run_id=test_run_id, step="live_view", subject_id=execution_id,
                             status=status, attempt=1, duration_ms=0, error=detail))
        db.commit()
    except Exception as e:  # audit must never break the stream
        logger.debug(f"Could not record live event: {e}")
        db.rollback()
    finally:
        db.close()


@router.websocket("/api/v1/executions/{eid}/live")
async def live_viewer(ws: WebSocket, eid: str):
    allowed, subprotocol = _viewer_auth(ws)
    # Accept before closing so the dashboard receives a meaningful close code (not a bare HTTP 403)
    if not allowed:
        await ws.accept(subprotocol=subprotocol)
        await ws.close(code=4401, reason="unauthorized")
        return
    if not settings.LIVE_VIEW_ENABLED:
        await ws.accept(subprotocol=subprotocol)
        await ws.close(code=4404, reason="live view disabled")
        return
    hub.prune()
    s = hub.get(eid)
    if s is None:
        # Unknown to the hub: the run may not have reached this test yet, or it already finished
        from db.session import SessionLocal
        db = SessionLocal()
        try:
            ex = db.query(Execution).filter(Execution.id == eid).first()
        finally:
            db.close()
        if ex is None or ex.mode != "live":
            await ws.accept(subprotocol=subprotocol)
            await ws.close(code=4404, reason="no live execution")
            return
        s = hub.get_or_create(eid)
        if ex.status in ("passed", "failed", "error") and not s.done:
            s.status = ex.status
            s.done = {"type": "done", "status": ex.status, "error": ex.error_message, "execution_id": eid}

    await ws.accept(subprotocol=subprotocol)
    if not await hub.attach_viewer(s, ws):
        await ws.send_text(json.dumps({"type": "rejected", "reason": "already_watched"}))
        await ws.close(code=VIEWER_TAKEN_CODE, reason="already being watched")
        return
    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                await hub.send_control(s, msg)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"Live viewer for {eid} closed: {e}")
    finally:
        await hub.detach_viewer(s, ws)


@router.websocket("/internal/live/{eid}")
async def live_ingest(ws: WebSocket, eid: str):
    if not _is_direct_localhost(ws) or not hub.check_token(eid, ws.query_params.get("token")):
        await ws.close(code=4403, reason="forbidden")
        return
    s = hub.get(eid)
    await ws.accept()
    s.ingest = ws
    for msg in hub.initial_controls(s):
        await ws.send_text(json.dumps(msg))
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > _MAX_INGEST_MESSAGE:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                hub.on_ingest(s, msg)
                if msg.get("type") in ("paused", "resumed"):
                    detail = msg.get("reason") if msg.get("type") == "resumed" else None
                    await asyncio.to_thread(_record_event, s.test_run_id, eid, msg["type"], detail)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.debug(f"Live ingest for {eid} closed: {e}")
    finally:
        if s.ingest is ws:
            s.ingest = None


@router.get("/api/v1/test-runs/{rid}/live")
@router.get("/api/v1/requirements/{rid}/live")
def live_status(rid: str, db: Session = Depends(get_db)):
    """Where this run's live execution is: lets the dashboard open the viewer socket."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})
    out = {
        "test_run_id": rid,
        "enabled": bool(settings.LIVE_VIEW_ENABLED),
        "run_status": run.status,
        "live_test_case_id": run.live_test_case_id,
        "live_test_case_title": None,
        "execution_id": None,
        "status": "none",
        "viewer_attached": False,
    }
    if run.live_test_case_id:
        tc = db.query(TestCase).filter(TestCase.id == run.live_test_case_id).first()
        out["live_test_case_title"] = tc.title if tc else None
    starting = run.status in ("generating", "ready_to_execute", "running")
    # While a start is in progress only ITS live execution counts, never a previous run's finished result.
    # A run at rest shows its last live result (older rows predate live_execution_id).
    ex = db.query(Execution).filter(Execution.id == run.live_execution_id).first() if run.live_execution_id else None
    if ex is None and not starting:
        ex = (db.query(Execution).filter(Execution.test_run_id == rid, Execution.mode == "live")
              .order_by(Execution.created_at.desc()).first())
    if ex is None:
        if run.status == "generating":
            out["status"] = "generating"
        elif starting or run.status == "scenarios_ready":
            out["status"] = "waiting"  # approved / starting: the live test hasn't begun yet
        return out
    s = hub.get(ex.id)
    out["execution_id"] = ex.id
    out["status"] = s.status if s else ex.status
    out["viewer_attached"] = bool(s and s.viewer is not None)
    return out


@router.get("/api/v1/live/active")
def live_active():
    """Live runs streaming right now (for the dashboard's sidebar entry)."""
    hub.prune()
    out = []
    for s in hub.active():
        out.append({
            "test_run_id": s.test_run_id,
            "execution_id": s.execution_id,
            "status": s.status,
            "title": (s.hello or {}).get("title") or None,
            "viewer_attached": s.viewer is not None,
        })
    return out
