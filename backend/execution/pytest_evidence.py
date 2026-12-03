from __future__ import annotations
"""
Pytest plugin loaded by the Execution Engine (`-p execution.pytest_evidence`).

When a generated test fails, it captures evidence from the *live* browser at the
moment of failure (FR9, FR11) — before teardown closes it:
  - screenshot of the failing page state
  - current URL and page title
  - browser console messages (SEVERE / WARNING)
  - network responses with HTTP status >= 400 and failed requests
    (from Chrome/Edge performance logs)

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


def _console_entries(driver) -> list[dict]:
    try:
        entries = driver.get_log("browser")
    except Exception:
        return []
    out = []
    for e in entries:
        level = str(e.get("level", "")).upper()
        if level in ("SEVERE", "WARNING"):
            out.append({"level": level, "message": str(e.get("message", ""))[:1000]})
    return out[-_MAX_CONSOLE:]


def _network_entries(driver) -> list[dict]:
    try:
        entries = driver.get_log("performance")
    except Exception:
        return []
    requests: dict[str, dict] = {}
    out: list[dict] = []
    for e in entries:
        try:
            msg = json.loads(e.get("message", "{}")).get("message", {})
        except (ValueError, TypeError):
            continue
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "Network.requestWillBeSent":
            req = params.get("request", {})
            requests[params.get("requestId", "")] = {"url": req.get("url", ""), "method": req.get("method", "")}
        elif method == "Network.responseReceived":
            resp = params.get("response", {})
            status = int(resp.get("status") or 0)
            if status >= 400:
                req = requests.get(params.get("requestId", ""), {})
                out.append({
                    "type": "http_error",
                    "status": status,
                    "status_text": resp.get("statusText", ""),
                    "url": resp.get("url", req.get("url", "")),
                    "method": req.get("method", ""),
                    "resource_type": params.get("type", ""),
                })
        elif method == "Network.loadingFailed":
            if params.get("canceled"):
                continue
            req = requests.get(params.get("requestId", ""), {})
            out.append({
                "type": "request_failed",
                "error": params.get("errorText", ""),
                "url": req.get("url", ""),
                "method": req.get("method", ""),
                "resource_type": params.get("type", ""),
            })
    return out[-_MAX_NETWORK:]


def _find_driver(item):
    instance = getattr(item, "instance", None)
    driver = getattr(instance, "driver", None) if instance is not None else None
    if driver is None:
        driver = item.funcargs.get("driver") if hasattr(item, "funcargs") else None
    return driver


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
    driver = _find_driver(item)
    if driver is not None:
        safe = re.sub(r"[^A-Za-z0-9_]+", "_", item.name)[:80]
        shot = os.path.join(ev_dir, f"failure_{safe}.png")
        try:
            driver.save_screenshot(shot)
            record["screenshot"] = shot
        except Exception as exc:
            record["screenshot_error"] = str(exc)[:300]
        try:
            record["page_url"] = driver.current_url
            record["page_title"] = driver.title
        except Exception:
            pass
        record["console"] = _console_entries(driver)
        record["network"] = _network_entries(driver)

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
