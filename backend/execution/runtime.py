from __future__ import annotations
"""
Runtime helpers imported by every generated test (FR7, FR8).

Generated tests never contain absolute URLs. The Execution Engine validates
the target against the allow-list and passes the approved origin to the pytest
subprocess via the TARGET_ORIGIN environment variable. Tests navigate with
relative paths through `open_path`, and every navigation / click is followed by
an origin check so a test can never silently drift onto another host.
"""

import os
import re
from urllib.parse import urlparse

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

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


def assert_on_target(driver) -> None:
    """Fail if the browser is no longer on the approved origin."""
    current = driver.current_url or ""
    if current.startswith(("about:", "data:", "chrome-error:")):
        return
    if _origin_of(current) != target_origin():
        raise TargetOriginError(
            f"Browser left the allow-listed origin: expected {target_origin()}, got {_origin_of(current)}"
        )


def browser_error_code(driver) -> str | None:
    """
    Return the network error code (e.g. ERR_CONNECTION_REFUSED) when the browser is
    showing its own error page instead of the application, else None.
    WebDriver's current_url hides this; the page's own location reveals it.
    """
    try:
        href = driver.execute_script("return location.href") or ""
    except Exception:
        return None
    if not href.startswith(("chrome-error://", "edge-error://", "about:neterror")):
        return None
    try:
        text = driver.execute_script("return document.body ? document.body.innerText : ''") or ""
    except Exception:
        text = ""
    match = re.search(r"\b(ERR_[A-Z_]+)\b", text)
    return match.group(1) if match else "ERR_PAGE_LOAD_FAILED"


def open_path(driver, path: str, timeout: int = 15) -> None:
    """Navigate to `path` (relative to TARGET_ORIGIN) and wait for the document body."""
    rel = path or "/"
    if urlparse(rel).scheme or rel.startswith("//"):
        raise TargetOriginError(f"Absolute URLs are not allowed in generated tests: {rel!r}")
    if not rel.startswith("/"):
        rel = "/" + rel
    url = target_origin() + rel
    driver.get(url)
    code = browser_error_code(driver)
    if code:
        raise ConnectionError(f"{code}: the target could not be loaded ({url})")
    WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    assert_on_target(driver)


UNIQUE_TOKEN = "{{unique}}"
_RUN_SUFFIX = os.urandom(3).hex()


def unique_value(template: str) -> str:
    """
    Replace {{unique}} with a per-test-run random suffix so test data that must be
    new (e.g. a username to register) does not collide across re-runs. Within one
    test the same suffix is used everywhere, so assertions can reference it.
    """
    return (template or "").replace(UNIQUE_TOKEN, _RUN_SUFFIX)


def new_driver(page_load_timeout: int = 20):
    """Create the headless browser used by generated tests (with console/network logging)."""
    from execution.browser import create_headless_driver

    return create_headless_driver(page_load_timeout=page_load_timeout)


def close_driver(driver) -> None:
    from execution.browser import quit_driver

    quit_driver(driver)
