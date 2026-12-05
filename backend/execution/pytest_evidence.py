from __future__ import annotations
"""
Pytest plugin loaded by the Execution Engine (`-p execution.pytest_evidence`).

When a generated test fails, it captures evidence from the *live* browser at the
moment of failure (FR9, FR11) — before teardown closes it:
  - screenshot of the failing page state
  - current URL and page title
  - browser console messages (SEVERE / WARNING)
  - network responses with HTTP status >= 400 and failed requests
    (captured by the Playwright BrowserSession from page start)

Evidence is written as JSON to $EVIDENCE_DIR/evidence.json for the runner to read.
"""

import json
import os
import re

import pytest

_MAX_CONSOLE = 50
_MAX_NETWORK = 50


def _evidence_dir() -> str | None:
    path = os.environ.get("EVIDENCE_DIR")
    if not path:
        return None
    os.makedirs(path, exist_ok=True)
    return path


def _find_session(item):
    """The BrowserSession a generated test keeps on `self.session` (or a `session` fixture)."""
    instance = getattr(item, "instance", None)
    session = getattr(instance, "session", None) if instance is not None else None
    if session is None and hasattr(item, "funcargs"):
        session = item.funcargs.get("session")
    return session if getattr(session, "page", None) is not None else None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.failed or report.when not in ("setup", "call"):
        return
    ev_dir = _evidence_dir()
    if not ev_dir:
        return

    record: dict = {
        "nodeid": item.nodeid,
        "phase": report.when,
        "error": str(call.excinfo.value)[:2000] if call.excinfo else "",
        "error_type": call.excinfo.type.__name__ if call.excinfo else "",
    }
    session = _find_session(item)
    if session is not None:
        page = session.page
        safe = re.sub(r"[^A-Za-z0-9_]+", "_", item.name)[:80]
        shot = os.path.join(ev_dir, f"failure_{safe}.png")
        try:
            page.screenshot(path=shot, full_page=False, timeout=10000)
            record["screenshot"] = shot
        except Exception as exc:
            record["screenshot_error"] = str(exc)[:300]
        try:
            record["page_url"] = page.url
            record["page_title"] = page.title()
        except Exception:
            pass
        record["console"] = list(session.console)[-_MAX_CONSOLE:]
        record["network"] = list(session.network)[-_MAX_NETWORK:]

    path = os.path.join(ev_dir, "evidence.json")
    existing = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except (ValueError, OSError):
            existing = []
    existing.append(record)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)
