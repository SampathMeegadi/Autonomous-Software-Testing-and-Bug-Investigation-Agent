from __future__ import annotations
"""
Headless Browser Lifecycle Helper (FR5, FR7, FR11, EXE-18) — Playwright.

`create_browser_session()` starts Playwright, launches a headless browser
(Chromium by default, or Firefox / WebKit via settings.BROWSER_ENGINE) in a
fresh, isolated context and opens one page. Console messages and failed /
error network responses are captured on the session from the start so a
failing test carries real evidence (FR11). If Chromium cannot start, the
installed Microsoft Edge (channel "msedge") is tried as a fallback.
"""

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_MAX_CAPTURED = 200
VIEWPORT = {"width": 1920, "height": 1080}
LIVE_VIEWPORT = {"width": 1280, "height": 720}  # live view: readable when shrunk into the dashboard
SUPPORTED_ENGINES = ("chromium", "firefox", "webkit")


@dataclass
class BrowserSession:
    """One headless browser + context + page, with captured console/network evidence."""

    playwright: object
    browser: object
    context: object
    page: object
    engine: str
    console: list[dict] = field(default_factory=list)
    network: list[dict] = field(default_factory=list)

    # Convenience for evidence/debugging
    @property
    def url(self) -> str:
        try:
            return self.page.url or ""
        except Exception:
            return ""


def _attach_capture(session: BrowserSession) -> None:
    page = session.page

    def on_console(msg):
        level = {"error": "SEVERE", "warning": "WARNING"}.get(msg.type)
        if level and len(session.console) < _MAX_CAPTURED:
            session.console.append({"level": level, "message": str(msg.text)[:1000]})

    def on_page_error(exc):
        if len(session.console) < _MAX_CAPTURED:
            session.console.append({"level": "SEVERE", "message": f"Uncaught: {exc}"[:1000]})

    def on_response(resp):
        try:
            status = int(resp.status or 0)
        except Exception:
            return
        if status >= 400 and len(session.network) < _MAX_CAPTURED:
            req = resp.request
            session.network.append({
                "type": "http_error",
                "status": status,
                "status_text": resp.status_text or "",
                "url": resp.url,
                "method": req.method,
                "resource_type": req.resource_type,
            })

    def on_request_failed(req):
        error = req.failure or ""
        if "ERR_ABORTED" in error or "cancel" in error.lower():
            return
        if len(session.network) < _MAX_CAPTURED:
            session.network.append({
                "type": "request_failed",
                "error": error,
                "url": req.url,
                "method": req.method,
                "resource_type": req.resource_type,
            })

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    page.on("response", on_response)
    page.on("requestfailed", on_request_failed)


def _resolve_engine(engine: str | None) -> str:
    if engine:
        name = engine
    else:
        try:
            from config.settings import settings
            name = getattr(settings, "BROWSER_ENGINE", "chromium")
        except Exception:
            name = "chromium"
    name = (name or "chromium").strip().lower()
    if name not in SUPPORTED_ENGINES:
        logger.warning(f"Unknown BROWSER_ENGINE {name!r}; using chromium")
        name = "chromium"
    return name


def create_browser_session(page_load_timeout: int = 20, engine: str | None = None,
                           viewport: dict | None = None) -> BrowserSession:
    """Start a headless browser in an isolated context and return the session."""
    from playwright.sync_api import sync_playwright

    name = _resolve_engine(engine)
    pw = sync_playwright().start()
    browser = None
    try:
        launcher = getattr(pw, name)
        try:
            browser = launcher.launch(headless=True)
        except Exception as primary_err:
            if name != "chromium":
                raise
            logger.warning(f"Chromium startup failed ({primary_err}); trying installed Edge")
            try:
                browser = pw.chromium.launch(headless=True, channel="msedge")
            except Exception:
                raise primary_err
        context = browser.new_context(viewport=viewport or VIEWPORT, ignore_https_errors=False)
        context.set_default_navigation_timeout(page_load_timeout * 1000)
        context.set_default_timeout(page_load_timeout * 1000)
        page = context.new_page()
        session = BrowserSession(playwright=pw, browser=browser, context=context, page=page, engine=name)
        _attach_capture(session)
        return session
    except Exception:
        try:
            if browser is not None:
                browser.close()
        finally:
            pw.stop()
        raise


def close_browser_session(session: BrowserSession | None) -> None:
    """Close the page, context, browser and Playwright driver; never raises."""
    if not session:
        return
    for closer in (
        lambda: session.context.close(),
        lambda: session.browser.close(),
        lambda: session.playwright.stop(),
    ):
        try:
            closer()
        except Exception as e:
            logger.debug(f"Ignored error while closing browser session: {e}")
