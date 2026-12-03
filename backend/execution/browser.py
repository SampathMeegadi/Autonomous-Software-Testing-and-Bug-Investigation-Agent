from __future__ import annotations
"""
Headless Browser Lifecycle Helper (FR5, FR7, EXE-18).

Uses Selenium Manager with an isolated temporary user-data-dir and
--remote-debugging-port=0 so headless Chrome does not hang when another
Chrome session is already open on the host. Falls back to headless Edge
if Chrome fails to initialize. Cleans up temporary profile directories
on quit.
"""

import logging
import shutil
import tempfile
from selenium import webdriver

logger = logging.getLogger(__name__)


_LOGGING_PREFS = {"browser": "ALL", "performance": "ALL"}


def _enable_logging(options, vendor_prefix: str) -> None:
    """Capture console + network (performance) logs so failures carry real evidence (FR11)."""
    options.set_capability(f"{vendor_prefix}:loggingPrefs", _LOGGING_PREFS)


def _common_chromium_args(options, profile_dir: str) -> None:
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--remote-debugging-port=0")
    options.add_argument(f"--user-data-dir={profile_dir}")


def create_headless_driver(page_load_timeout: int = 20):
    """Create a headless Chrome (or fallback Edge) WebDriver with an isolated temp profile."""
    profile_dir = tempfile.mkdtemp(prefix="test_agent_browser_")
    try:
        options = webdriver.ChromeOptions()
        _common_chromium_args(options, profile_dir)
        _enable_logging(options, "goog")
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(page_load_timeout)
        setattr(driver, "_temp_profile_dir", profile_dir)
        return driver
    except Exception as chrome_err:
        logger.warning(f"Chrome startup failed ({chrome_err}); trying headless Edge fallback")
        shutil.rmtree(profile_dir, ignore_errors=True)
        edge_profile = tempfile.mkdtemp(prefix="test_agent_edge_")
        try:
            edge_options = webdriver.EdgeOptions()
            _common_chromium_args(edge_options, edge_profile)
            _enable_logging(edge_options, "ms")
            driver = webdriver.Edge(options=edge_options)
            driver.set_page_load_timeout(page_load_timeout)
            setattr(driver, "_temp_profile_dir", edge_profile)
            return driver
        except Exception:
            shutil.rmtree(edge_profile, ignore_errors=True)
            raise chrome_err


def quit_driver(driver) -> None:
    """Quit WebDriver and clean up its temporary browser profile directory."""
    if not driver:
        return
    profile_dir = getattr(driver, "_temp_profile_dir", None)
    try:
        driver.quit()
    except Exception as e:
        logger.debug(f"Ignored error during driver.quit(): {e}")
    finally:
        if profile_dir:
            shutil.rmtree(profile_dir, ignore_errors=True)
