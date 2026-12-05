from __future__ import annotations
"""
Execution Engine (PRD §3.1 — FR7, FR8, FR9)

Runs generated PyTest test files against target environments.

  - FR8: the target URL is validated against the allow-list, and only the
    validated origin is handed to the test (TARGET_ORIGIN env var). Generated
    tests contain no absolute URLs, so the validated origin is where they run.
  - FR9: auto-retries on failure; every attempt's outcome is recorded so a
    pass-after-fail is visible as flakiness instead of being hidden.
  - FR11: evidence (screenshot, console errors, failed network requests, page
    URL/title) is captured by the pytest_evidence plugin at the moment of failure.
"""

import ipaddress
import logging
import os
import subprocess
import sys
import json
import shutil
import tempfile
import time
import uuid
from urllib.parse import urlparse

from config.settings import settings

logger = logging.getLogger(__name__)

_BLOCKED_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.azure.internal",
    "169.254.169.254",
    "100.100.100.200",
    "0.0.0.0",
}


class EnvironmentNotAllowedError(Exception):
    """Raised when a target URL is not in ALLOWED_TEST_ENVIRONMENTS."""
    pass


def extract_safe_origin(target_url: str) -> str | None:
    """
    Validate URL structure and reject unsafe schemes, userinfo spoofing,
    cloud metadata / link-local IPs, and BLOCKED_PRODUCTION_DOMAINS.

    Returns normalized `scheme://netloc` if safe, otherwise None.
    """
    if not target_url or not isinstance(target_url, str):
        return None

    if "@" in target_url:
        return None

    parsed = urlparse(target_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return None

    # Reject uppercase schemes in raw URL (e.g. HTTPS://...)
    raw_scheme = target_url.strip().split(":", 1)[0]
    if raw_scheme != raw_scheme.lower() or parsed.scheme not in ("http", "https"):
        return None

    netloc_parts = parsed.netloc.split(":")
    if len(netloc_parts) > 2:
        return None
    host = netloc_parts[0]
    if not host or host != host.lower() or host.endswith(".") or "%" in host:
        return None
    if len(netloc_parts) == 2:
        port_str = netloc_parts[1]
        if not port_str.isdigit() or not (1 <= int(port_str) <= 65535):
            return None

    # Block cloud metadata hosts & link-local/unspecified IPs
    if host in _BLOCKED_METADATA_HOSTS:
        return None
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            return None
    except ValueError:
        pass

    # Block explicitly configured production domains
    for blocked in getattr(settings, "BLOCKED_PRODUCTION_DOMAINS", []) or []:
        b_host = blocked.strip().lower()
        if not b_host:
            continue
        if "://" in b_host:
            b_host = urlparse(b_host).hostname or b_host
        if host == b_host or host.endswith(f".{b_host}"):
            return None

    return f"{parsed.scheme}://{parsed.netloc}"


def validate_target_url(target_url: str, db=None) -> bool:
    """
    FR8: Enforce the URL allow-list.
    Checks static ALLOWED_TEST_ENVIRONMENTS from settings, and (when `db` is
    provided) UI-authorized origins in `allowed_environments`.
    Strict netloc comparison prevents subdomain bypass attacks.
    """
    origin = extract_safe_origin(target_url)
    if not origin:
        return False

    parsed = urlparse(origin)
    for allowed in settings.ALLOWED_TEST_ENVIRONMENTS:
        allowed_parsed = urlparse(allowed.rstrip("/"))
        if parsed.scheme == allowed_parsed.scheme and parsed.netloc == allowed_parsed.netloc:
            return True

    if db is not None:
        from db.models import AllowedEnvironment
        if db.query(AllowedEnvironment).filter(AllowedEnvironment.origin == origin).first():
            return True

    return False


def resolve_test_file_path(test_file_path: str) -> str:
    """Resolve stored test file paths independent of the current working directory."""
    if not test_file_path:
        return test_file_path
    candidate = os.path.join(settings.GENERATED_TESTS_DIR, os.path.basename(test_file_path))
    if os.path.exists(candidate):
        return os.path.abspath(candidate)
    if os.path.isabs(test_file_path) and os.path.exists(test_file_path):
        return test_file_path
    return candidate


_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _empty_result(status: str, message: str) -> dict:
    return {
        "status": status,
        "error_message": message,
        "duration_ms": 0,
        "retry_count": 0,
        "attempts": [],
        "logs": "",
        "screenshot_path": None,
        "console_logs": [],
        "network_log": [],
        "page_url": None,
        "page_title": None,
    }


def _read_evidence(ev_dir: str) -> dict:
    path = os.path.join(ev_dir, "evidence.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            records = json.load(f)
    except (ValueError, OSError):
        return {}
    if not records:
        return {}
    with_browser = [r for r in records if r.get("screenshot") or r.get("console") or r.get("network")]
    return (with_browser or records)[-1]


def _persist_screenshot(src: str | None, test_name: str) -> str | None:
    if not src or not os.path.exists(src):
        return None
    os.makedirs(settings.SCREENSHOTS_DIR, exist_ok=True)
    filename = f"failure_{test_name}_{uuid.uuid4().hex[:8]}.png"
    shutil.copyfile(src, os.path.join(settings.SCREENSHOTS_DIR, filename))
    return f"screenshots/{filename}"


def _ensure_generated_ini(test_dir: str) -> str:
    """Isolated pytest config so generated tests never inherit the repo's test settings."""
    ini = os.path.join(test_dir, "pytest_generated.ini")
    if not os.path.exists(ini):
        os.makedirs(test_dir, exist_ok=True)
        with open(ini, "w", encoding="utf-8") as f:
            f.write("[pytest]\nmarkers =\n    regression: regression test generated from a fixed bug\n")
    return ini


def live_steps_from_plan(plan: dict | None) -> list[dict]:
    """Step list shown in the live view; mirrors codegen.compile_plan's numbering (0 = implicit start page)."""
    from execution.live import mask_secrets, secret_values_from_plan

    hidden = secret_values_from_plan(plan)
    steps = (plan or {}).get("steps") or []
    out = []
    if steps and steps[0].get("action") != "navigate":
        out.append({"idx": 0, "action": "navigate", "description": "Open start page"})
    for i, st in enumerate(steps, start=1):
        # The LLM sometimes writes the password into a step's description: never show it
        desc = mask_secrets(st.get("description") or st.get("action"), hidden)
        out.append({"idx": i, "action": st.get("action"), "description": desc})
    return out


# On Windows, `uvicorn --reload` restarts by sending Ctrl+C to the whole console; a test
# subprocess sharing that console would die with KeyboardInterrupt. A new process group
# keeps console Ctrl+C away from it (timeouts still kill it via TerminateProcess).
DETACHED_FROM_CONSOLE_CTRL_C = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def run_pytest_attempt(test_file: str, origin: str, timeout: int | None = None, live: dict | None = None) -> dict:
    """
    Run one pytest attempt with TARGET_ORIGIN set to an already-validated origin.
    Internal: callers must validate the origin first (run_test_file does; the
    mutation runner uses an app instance it launched itself on 127.0.0.1).
    """
    timeout = int(timeout or settings.TEST_EXECUTION_TIMEOUT_SECONDS)
    test_dir = os.path.dirname(test_file) or "."
    ini = _ensure_generated_ini(test_dir)
    ev_dir = tempfile.mkdtemp(prefix="evidence_")
    env = dict(os.environ)
    env["TARGET_ORIGIN"] = origin
    env["BROWSER_ENGINE"] = settings.BROWSER_ENGINE
    env["EVIDENCE_DIR"] = ev_dir
    env["PYTHONPATH"] = _BACKEND_DIR + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for key in ("LIVE_URL", "LIVE_TOKEN", "LIVE_STEPS_FILE"):
        env.pop(key, None)
    if live:
        # Only this attempt streams to the dashboard (first attempt of the run's live test)
        steps_file = os.path.join(ev_dir, "live_steps.json")
        with open(steps_file, "w", encoding="utf-8") as f:
            json.dump(live.get("steps") or [], f)
        env.update({
            "LIVE_URL": settings.LIVE_INGEST_URL.rstrip("/") + f"/internal/live/{live['execution_id']}",
            "LIVE_TOKEN": live["token"],
            "LIVE_STEPS_FILE": steps_file,
            "LIVE_TEST_TITLE": str(live.get("title") or "")[:200],
            "LIVE_MASK_VALUES": json.dumps(live.get("mask") or []),
            "LIVE_SLOWMO_MS": str(live.get("slowmo_ms", settings.LIVE_DEFAULT_SLOWMO_MS)),
            "LIVE_MAX_SLOWMO_MS": str(settings.LIVE_MAX_SLOWMO_MS),
            "LIVE_MAX_PAUSE_SECONDS": str(settings.LIVE_MAX_PAUSE_SECONDS),
            "LIVE_MAX_FPS": str(settings.LIVE_MAX_FPS),
            "LIVE_JPEG_QUALITY": str(settings.LIVE_JPEG_QUALITY),
            "LIVE_MAX_WIDTH": str(settings.LIVE_MAX_WIDTH),
        })
        # Room for the longest pause plus the slowest slow-motion on every step
        timeout += settings.LIVE_MAX_PAUSE_SECONDS + len(live.get("steps") or []) * (settings.LIVE_MAX_SLOWMO_MS // 1000 + 2)
    start = time.time()
    try:
        proc = subprocess.run(
            [
                sys.executable, "-m", "pytest", test_file,
                "-v", "--tb=short", "--no-header", "--color=no",  # plain text in stored logs
                "-p", "execution.pytest_evidence",
                "-p", "no:cacheprovider",
                "--rootdir", test_dir,
                "-c", ini,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=test_dir,
            env=env,
            creationflags=DETACHED_FROM_CONSOLE_CTRL_C,
        )
        logs = proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else "")
        status = "passed" if proc.returncode == 0 else ("failed" if proc.returncode == 1 else "error")
        error = None if status == "passed" else _extract_error(logs)
    except subprocess.TimeoutExpired as exc:
        logs = exc.stdout if isinstance(exc.stdout, str) else ""
        status, error = "error", f"Test execution timed out after {timeout} seconds"
    evidence = _read_evidence(ev_dir) if status != "passed" else {}
    return {
        "status": status,
        "error_message": error,
        "duration_ms": int((time.time() - start) * 1000),
        "logs": logs,
        "evidence": evidence,
        "evidence_dir": ev_dir,
    }


def run_test_file(
    test_file_path: str,
    target_url: str,
    max_retries: int | None = None,
    db=None,
    live: dict | None = None,
) -> dict:
    """
    Execute a generated pytest file against an allow-listed target.

    FR7/FR8: the URL is validated, then only its origin is passed to the test.
    FR9: retries up to max_retries; `attempts` lists every attempt's outcome.
    Live view: when `live` is given, only the FIRST attempt streams; retries run headless.
    """
    if not validate_target_url(target_url, db=db):
        raise EnvironmentNotAllowedError(
            f"URL '{target_url}' is not in the test-environment allow-list."
        )
    origin = extract_safe_origin(target_url)
    retries = settings.RETRY_LIMIT if max_retries is None else max(0, int(max_retries))

    resolved_path = resolve_test_file_path(test_file_path)
    if not os.path.exists(resolved_path):
        return _empty_result("error", f"Test file not found: {os.path.basename(test_file_path)}")

    attempts: list[dict] = []
    last: dict = {}
    total_ms = 0
    for attempt in range(retries + 1):
        logger.info(f"Execution attempt {attempt + 1}/{retries + 1}: {os.path.basename(resolved_path)} @ {origin}")
        is_live = bool(live) and attempt == 0
        last = run_pytest_attempt(resolved_path, origin, live=live if is_live else None)
        total_ms += last["duration_ms"]
        attempts.append({
            "attempt": attempt + 1,
            "status": last["status"],
            "duration_ms": last["duration_ms"],
            "error_message": (last["error_message"] or "")[-1500:] or None,
            **({"live": True} if is_live else {}),
        })
        if is_live:
            from live.hub import hub
            from execution.live import mask_secrets
            hub.mark_finished(live["execution_id"], last["status"],
                              mask_secrets(last["error_message"], live.get("mask") or []),
                              retrying=last["status"] != "passed" and attempt < retries)
        if last["status"] == "passed":
            break
        if attempt < retries:
            shutil.rmtree(last["evidence_dir"], ignore_errors=True)

    evidence = last.get("evidence") or {}
    test_name = os.path.splitext(os.path.basename(resolved_path))[0]
    screenshot = _persist_screenshot(evidence.get("screenshot"), test_name) if last["status"] != "passed" else None
    shutil.rmtree(last["evidence_dir"], ignore_errors=True)

    return {
        "status": last["status"],
        "error_message": last["error_message"],
        "duration_ms": total_ms,
        "retry_count": len(attempts) - 1,
        "attempts": attempts,
        "logs": last["logs"],
        "screenshot_path": screenshot,
        "console_logs": evidence.get("console", []),
        "network_log": evidence.get("network", []),
        "page_url": evidence.get("page_url"),
        "page_title": evidence.get("page_title"),
    }


def _extract_error(logs: str) -> str:
    """Extract the most relevant error block from pytest output."""
    lines = logs.split("\n")
    if "test session starts" not in logs:
        # Python/pytest crashed before running anything (e.g. during imports): the cause is the LAST line
        non_empty = [l for l in lines if l.strip() and not l.startswith("--- STDERR")]
        return "\n".join(non_empty[-12:]) if non_empty else "Test failed with unknown error"
    error_lines: list[str] = []
    capture = False
    for line in lines:
        if line.startswith("E ") or "Error" in line or "FAILED" in line or "Exception" in line:
            capture = True
        if capture:
            error_lines.append(line)
        if len(error_lines) >= 25:
            break
    if error_lines:
        return "\n".join(error_lines)
    non_empty = [l for l in lines if l.strip()]
    return "\n".join(non_empty[-8:]) if non_empty else "Test failed with unknown error"
