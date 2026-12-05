from __future__ import annotations
"""
Live reporter used inside the pytest subprocess of a live execution.

Enabled only when the Execution Engine sets LIVE_URL + LIVE_TOKEN (first attempt of the
run's chosen live test). It connects to the backend's ingest socket and sends:

  hello    engine, viewport and the step list (from LIVE_STEPS_FILE)
  frame    JPEG frames — Chromium: CDP Page.startScreencast (≤ LIVE_MAX_FPS);
           Firefox/WebKit: page screenshots while the reporter waits (≈ 2–4 fps)
  step     running / passed / failed per step, with the element's box
  console  page console messages
  network  responses (status) and failed requests
  paused / resumed

and receives pause / resume / slowmo from the viewer.

Rules:
  * a broken socket disables the reporter; the test keeps running headless
  * the element highlight is removed BEFORE the action runs, so it can't affect it
  * values typed into password fields are sent as "••••"
  * a pause lasts at most LIVE_MAX_PAUSE_SECONDS, then the test resumes by itself
"""

import base64
import json
import logging
import os
import re
import threading
import time

logger = logging.getLogger(__name__)

MASK = "••••"
_SECRET_HINT = re.compile(r"pass(word)?|pwd|secret|\bpin\b|otp|token", re.IGNORECASE)
_ELEMENT_ACTIONS = {"type", "click", "select_by_value", "select_by_text", "wait_visible",
                    "assert_element_present", "assert_text_contains", "assert_text_not_contains",
                    "assert_value_equals", "assert_field_invalid"}
_MAX_LOG_MESSAGES = 400

_OVERLAY_ADD = """([box, color, label]) => {
  let host = document.getElementById('__qa_live_overlay__');
  if (!host) {
    host = document.createElement('div');
    host.id = '__qa_live_overlay__';
    host.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647;';
    host.__root = host.attachShadow({mode: 'closed'});
    document.documentElement.appendChild(host);
  }
  const root = host.__root;
  if (!root) return;
  root.innerHTML = '';
  const r = document.createElement('div');
  r.style.cssText = `position:fixed;left:${box.x - 3}px;top:${box.y - 3}px;width:${box.width + 6}px;` +
    `height:${box.height + 6}px;border:3px solid ${color};border-radius:6px;` +
    `box-shadow:0 0 0 4px ${color}33;pointer-events:none;box-sizing:border-box;`;
  root.appendChild(r);
  if (label) {
    const t = document.createElement('div');
    t.textContent = label;
    t.style.cssText = `position:fixed;left:${box.x - 3}px;top:${Math.max(0, box.y - 26)}px;background:${color};` +
      'color:#fff;font:600 12px system-ui,sans-serif;padding:3px 8px;border-radius:4px;pointer-events:none;';
    root.appendChild(t);
  }
}"""
_OVERLAY_REMOVE = "() => { const h = document.getElementById('__qa_live_overlay__'); if (h) h.remove(); }"


def secret_values_from_plan(plan: dict | None) -> list[str]:
    """Values the plan types into password-like fields (by description or locator)."""
    out = []
    for st in (plan or {}).get("steps") or []:
        if st.get("action") != "type":
            continue
        value = str(st.get("value") or "")
        hint = " ".join([str(st.get("description") or "")] +
                        [str(s.get("value", "")) for s in st.get("strategies") or []])
        if len(value) >= 3 and "{{" not in value and _SECRET_HINT.search(hint):
            out.append(value)
    return sorted(set(out), key=len, reverse=True)


def mask_secrets(text: str | None, values: list[str]) -> str | None:
    if not text or not values:
        return text
    for value in values:
        text = text.replace(value, MASK)
    return text


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


class LiveReporter:
    def __init__(self, url: str, token: str, session):
        self.session = session
        self.page = session.page
        self.engine = getattr(session, "engine", "chromium")
        self.enabled = False
        self.paused = False
        self.slowmo_ms = _env_int("LIVE_SLOWMO_MS", 500)
        try:
            self._mask_values = [str(v) for v in json.loads(os.environ.get("LIVE_MASK_VALUES") or "[]") if v]
        except ValueError:
            self._mask_values = []
        self.max_slowmo_ms = _env_int("LIVE_MAX_SLOWMO_MS", 2000)
        self.max_pause_s = _env_int("LIVE_MAX_PAUSE_SECONDS", 300)
        self.max_fps = max(1, _env_int("LIVE_MAX_FPS", 10))
        self.quality = _env_int("LIVE_JPEG_QUALITY", 60)
        self.max_width = _env_int("LIVE_MAX_WIDTH", 1280)
        self._ws = None
        self._send_lock = threading.Lock()
        self._last_frame_at = 0.0
        self._log_count = 0
        self._cdp = None
        try:
            from websockets.sync.client import connect
            self._ws = connect(f"{url}?token={token}", open_timeout=5, close_timeout=2, max_size=None)
            self.enabled = True
        except Exception as e:
            logger.warning(f"Live view unavailable, running headless only: {e}")
            return
        threading.Thread(target=self._receive_loop, name="live-control", daemon=True).start()
        self._hook_page_events()
        self._send_hello()
        self._start_frames()

    # ── transport ───────────────────────────────────────────────
    def send(self, msg: dict) -> None:
        if not self.enabled:
            return
        if self._mask_values and msg.get("type") != "frame":
            for key in ("description", "value", "error", "text", "url"):
                if isinstance(msg.get(key), str):
                    msg[key] = mask_secrets(msg[key], self._mask_values)
        try:
            with self._send_lock:
                self._ws.send(json.dumps(msg))
        except Exception as e:
            logger.warning(f"Live stream lost, continuing headless: {e}")
            self.enabled = False

    def _receive_loop(self) -> None:
        try:
            for raw in self._ws:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                kind = msg.get("type")
                if kind == "pause":
                    self.paused = True
                elif kind == "resume":
                    self.paused = False
                elif kind == "slowmo":
                    self.slowmo_ms = max(0, min(int(msg.get("ms") or 0), self.max_slowmo_ms))
        except Exception:
            pass

    # ── startup ─────────────────────────────────────────────────
    def _send_hello(self) -> None:
        steps = []
        path = os.environ.get("LIVE_STEPS_FILE")
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    steps = json.load(f)
            except (OSError, ValueError):
                steps = []
        vp = self.page.viewport_size or {"width": 1920, "height": 1080}
        self.send({
            "type": "hello",
            "engine": self.engine,
            "viewport": {"w": vp["width"], "h": vp["height"]},
            "steps": steps,
            "title": os.environ.get("LIVE_TEST_TITLE", ""),
            "slowmo_ms": self.slowmo_ms,
            "max_pause_seconds": self.max_pause_s,
        })

    def _hook_page_events(self) -> None:
        def log(msg):
            if self._log_count < _MAX_LOG_MESSAGES:
                self._log_count += 1
                self.send(msg)

        def on_console(m):
            log({"type": "console", "level": m.type, "text": str(m.text)[:500]})

        def on_page_error(exc):
            log({"type": "console", "level": "error", "text": f"Uncaught: {exc}"[:500]})

        def on_response(r):
            req = r.request
            if req.resource_type in ("image", "font", "media"):
                return
            log({"type": "network", "method": req.method, "url": r.url[:500], "status": r.status,
                 "resource_type": req.resource_type})

        def on_failed(req):
            log({"type": "network", "method": req.method, "url": req.url[:500], "status": None,
                 "error": req.failure or "failed", "resource_type": req.resource_type})

        self.page.on("console", on_console)
        self.page.on("pageerror", on_page_error)
        self.page.on("response", on_response)
        self.page.on("requestfailed", on_failed)

    def _start_frames(self) -> None:
        if self.engine != "chromium":
            return
        try:
            self._cdp = self.session.context.new_cdp_session(self.page)
            self._cdp.on("Page.screencastFrame", self._on_screencast)
            self._cdp.send("Page.startScreencast", {
                "format": "jpeg", "quality": self.quality,
                "maxWidth": self.max_width, "maxHeight": self.max_width, "everyNthFrame": 1,
            })
        except Exception as e:
            logger.warning(f"Screencast unavailable, using screenshots: {e}")
            self._cdp = None

    def _on_screencast(self, params) -> None:
        try:
            self._cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:
            return  # page closing
        now = time.monotonic()
        if now - self._last_frame_at >= 1.0 / self.max_fps:
            self._last_frame_at = now
            self.send({"type": "frame", "data": params["data"]})

    def _poll_frame(self) -> None:
        """Screenshot frame for engines without screencast (and a guaranteed final frame)."""
        try:
            data = self.page.screenshot(type="jpeg", quality=self.quality, timeout=3000)
        except Exception:
            return
        self._last_frame_at = time.monotonic()
        self.send({"type": "frame", "data": base64.b64encode(data).decode("ascii")})

    # ── waiting (keeps frames flowing) ─────────────────────────
    def pump(self, ms: int) -> None:
        end = time.monotonic() + ms / 1000.0
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            if self._cdp is None and time.monotonic() - self._last_frame_at >= 1.0 / min(self.max_fps, 4):
                self._poll_frame()
            try:
                self.page.wait_for_timeout(min(100, max(1, int(left * 1000))))
            except Exception:
                break

    def wait_if_paused(self) -> None:
        if not self.paused or not self.enabled:
            return
        self.send({"type": "paused"})
        start = time.monotonic()
        while self.paused and self.enabled:
            if time.monotonic() - start >= self.max_pause_s:
                self.paused = False
                self.send({"type": "resumed", "reason": "timeout"})
                return
            self.pump(250)
        self.send({"type": "resumed", "reason": "user"})

    # ── steps ──────────────────────────────────────────────────
    def _resolve(self, locator):
        """First strategy that matches right now (no waiting); returns (locator, box) or (None, None)."""
        if not locator:
            return None, None
        from execution.locators import to_playwright_locator

        for strat in locator.get("strategies", []):
            if not strat.get("value"):
                continue
            try:
                loc = to_playwright_locator(self.page, strat.get("by", "css"), strat["value"])
                if loc.count() and loc.is_visible():
                    return loc, loc.bounding_box()
            except Exception:
                continue
        return None, None

    def _is_secret(self, loc, locator, description: str) -> bool:
        try:
            if loc is not None and (loc.get_attribute("type") or "").lower() == "password":
                return True
        except Exception:
            pass
        hint = " ".join([description or ""] + [str(s.get("value", "")) for s in (locator or {}).get("strategies", [])])
        return bool(_SECRET_HINT.search(hint))

    def _overlay(self, box, color: str, label: str | None) -> None:
        if not box:
            return
        try:
            self.page.evaluate(_OVERLAY_ADD, [box, color, label])
        except Exception:
            pass

    def _clear_overlay(self) -> None:
        try:
            self.page.evaluate(_OVERLAY_REMOVE)
        except Exception:
            pass

    def step_start(self, idx, action, description, value, locator):
        self.wait_if_paused()
        loc, box = (None, None)
        if action in _ELEMENT_ACTIONS:
            loc, box = self._resolve(locator)
        shown = None
        if action == "type":
            secret = self._is_secret(loc, locator, description)
            if secret and value and str(value) not in self._mask_values and len(str(value)) >= 3:
                self._mask_values = sorted(set(self._mask_values) | {str(value)}, key=len, reverse=True)
            shown = MASK if secret else str(value)
        self.send({"type": "step", "idx": idx, "state": "running", "action": action,
                   "description": description, "value": shown, "box": box})
        if box:
            self._overlay(box, "#2563eb", description[:60] if description else action)
        if self.slowmo_ms:
            self.pump(self.slowmo_ms)
        # The highlight must be gone before the action runs, so it can't affect what the test does or reads
        self._clear_overlay()
        return {"box": box, "value": shown}

    def step_end(self, idx, action, description, locator, ctx, error: BaseException | None):
        if error is None:
            self.send({"type": "step", "idx": idx, "state": "passed", "action": action,
                       "description": description, "value": ctx.get("value"), "box": ctx.get("box")})
            if self._cdp is None:
                self._poll_frame()
            return
        _, box = self._resolve(locator) if action in _ELEMENT_ACTIONS else (None, None)
        box = box or ctx.get("box")
        message = str(error).strip().splitlines()[0][:500] if str(error).strip() else type(error).__name__
        self.send({"type": "step", "idx": idx, "state": "failed", "action": action, "description": description,
                   "value": ctx.get("value"), "box": box, "error": message})
        # Freeze-frame: show the failing element, then make sure that frame reaches the viewer
        self._overlay(box, "#dc2626", "Failed here")
        if self._cdp is not None:
            self.pump(400)
        self._poll_frame()

    def close(self) -> None:
        if self._cdp is not None:
            try:
                self._cdp.send("Page.stopScreencast")
            except Exception:
                pass
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
        self.enabled = False


def reporter_from_env(session) -> LiveReporter | None:
    url, token = os.environ.get("LIVE_URL"), os.environ.get("LIVE_TOKEN")
    if not url or not token:
        return None
    reporter = LiveReporter(url, token, session)
    return reporter if reporter.enabled else None
