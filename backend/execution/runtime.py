from __future__ import annotations
"""
Runtime helpers imported by every generated test (FR7, FR8) — Playwright.

Generated tests never contain absolute URLs. The Execution Engine validates
the target against the allow-list and passes the approved origin to the pytest
subprocess via the TARGET_ORIGIN environment variable. Tests navigate with
relative paths through `open_path`, and every navigation / click is followed by
an origin check so a test can never silently drift onto another host.

Every generated step is wrapped in `with step(...)`. It is a no-op today and is
the hook the live view uses to report progress.
"""

import contextlib
import os
import re
import time
from urllib.parse import urlparse

TARGET_ORIGIN_ENV = "TARGET_ORIGIN"


class TargetOriginError(AssertionError):
    """Raised when a test runs without an approved origin or leaves it."""


def target_origin() -> str:
    """Return the allow-listed origin chosen by the Execution Engine."""
    origin = (os.environ.get(TARGET_ORIGIN_ENV) or "").strip().rstrip("/")
    if not origin:
        raise TargetOriginError(
            f"{TARGET_ORIGIN_ENV} is not set. Generated tests must be launched by the "
            "Execution Engine, which validates the target against the allow-list (FR8)."
        )
    return origin


def _origin_of(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _page(session_or_page):
    return getattr(session_or_page, "page", session_or_page)


def current_url(session) -> str:
    try:
        return _page(session).url or ""
    except Exception:
        return ""


def assert_on_target(session) -> None:
    """Fail if the browser is no longer on the approved origin."""
    current = current_url(session)
    if current.startswith(("about:", "data:", "chrome-error:")):
        return
    if _origin_of(current) != target_origin():
        raise TargetOriginError(
            f"Browser left the allow-listed origin: expected {target_origin()}, got {_origin_of(current)}"
        )


# Firefox / WebKit report network failures differently from Chromium; normalise to ERR_* codes
_ENGINE_ERROR_MAP = [
    (re.compile(r"NS_ERROR_CONNECTION_REFUSED|Could not connect to (the )?server|Connection refused", re.I), "ERR_CONNECTION_REFUSED"),
    (re.compile(r"NS_ERROR_UNKNOWN_HOST|server with the specified hostname could not be found", re.I), "ERR_NAME_NOT_RESOLVED"),
    (re.compile(r"NS_ERROR_NET_RESET|connection was reset", re.I), "ERR_CONNECTION_RESET"),
    (re.compile(r"NS_ERROR_NET_TIMEOUT|request timed out", re.I), "ERR_CONNECTION_TIMED_OUT"),
    (re.compile(r"SSL_ERROR_\w+|SEC_ERROR_\w+|certificate", re.I), "ERR_CERT_INVALID"),
]


def navigation_error_code(message: str) -> str | None:
    """Map a Playwright navigation error message to a Chromium-style ERR_* code, if it is one."""
    text = message or ""
    match = re.search(r"\b(ERR_[A-Z_]+)\b", text)
    if match:
        return match.group(1)
    for pattern, code in _ENGINE_ERROR_MAP:
        if pattern.search(text):
            return code
    return None


def browser_error_code(session) -> str | None:
    """
    Return a network error code when the page is the browser's own error page
    instead of the application, else None. (Playwright normally raises from
    goto() instead; this covers error pages reached by clicks/redirects.)
    """
    url = current_url(session)
    if url.startswith(("chrome-error://", "edge-error://", "about:neterror")):
        try:
            text = _page(session).evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            text = ""
        return navigation_error_code(text) or "ERR_PAGE_LOAD_FAILED"
    return None


def goto(session, url: str) -> None:
    """Navigate to an absolute URL; network failures become ConnectionError(ERR_*)."""
    from playwright.sync_api import Error as PlaywrightError

    try:
        _page(session).goto(url, wait_until="load")
    except PlaywrightError as exc:
        code = navigation_error_code(str(exc))
        if code:
            raise ConnectionError(f"{code}: the target could not be loaded ({url})") from None
        raise
    code = browser_error_code(session)
    if code:
        raise ConnectionError(f"{code}: the target could not be loaded ({url})")


def open_path(session, path: str, timeout: int = 15) -> None:
    """Navigate to `path` (relative to TARGET_ORIGIN) and wait for the document body."""
    rel = path or "/"
    if urlparse(rel).scheme or rel.startswith("//"):
        raise TargetOriginError(f"Absolute URLs are not allowed in generated tests: {rel!r}")
    if not rel.startswith("/"):
        rel = "/" + rel
    goto(session, target_origin() + rel)
    _page(session).locator("body").wait_for(state="attached", timeout=timeout * 1000)
    assert_on_target(session)


def wait_url_contains(session, fragment: str, timeout: int = 10) -> bool:
    """Wait until the current URL contains `fragment`; returns whether it did."""
    page = _page(session)
    deadline = time.monotonic() + timeout
    while True:
        if fragment in current_url(session):
            return True
        if time.monotonic() >= deadline:
            return False
        page.wait_for_timeout(100)


def page_text(session, timeout: int = 10) -> str:
    """Visible text of the whole page body."""
    body = _page(session).locator("body")
    body.wait_for(state="attached", timeout=timeout * 1000)
    return body.inner_text() or ""


_LIVE = None  # LiveReporter of the current test, when this run is the live one


@contextlib.contextmanager
def step(idx: int, action: str, description: str = "", value=None, locator=None, session=None):
    """Marks one generated test step; reports it to the live view when one is attached."""
    live = _LIVE if _LIVE is not None and _LIVE.enabled else None
    if live is None:
        yield
        return
    ctx = live.step_start(idx, action, description, value, locator)
    try:
        yield
    except BaseException as exc:
        live.step_end(idx, action, description, locator, ctx, exc)
        raise
    live.step_end(idx, action, description, locator, ctx, None)


UNIQUE_TOKEN = "{{unique}}"
_RUN_SUFFIX = os.urandom(3).hex()


def unique_value(template: str) -> str:
    """
    Replace {{unique}} with a per-test-run random suffix so test data that must be
    new (e.g. a username to register) does not collide across re-runs. Within one
    test the same suffix is used everywhere, so assertions can reference it.
    """
    return (template or "").replace(UNIQUE_TOKEN, _RUN_SUFFIX)


def new_session(page_load_timeout: int = 20):
    """Create the headless browser session used by generated tests (with console/network capture)."""
    global _LIVE
    from execution.browser import create_browser_session

    from execution.browser import LIVE_VIEWPORT

    live = bool(os.environ.get("LIVE_URL"))
    session = create_browser_session(page_load_timeout=page_load_timeout,
                                     viewport=LIVE_VIEWPORT if live else None)
    if os.environ.get("LIVE_URL"):
        from execution.live import reporter_from_env

        _LIVE = reporter_from_env(session)
    return session


def close_session(session) -> None:
    global _LIVE
    from execution.browser import close_browser_session

    if _LIVE is not None:
        _LIVE.close()
        _LIVE = None
    close_browser_session(session)
