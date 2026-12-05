from __future__ import annotations
"""
Self-Healing Locator Utility (PRD §3.1 — FR6)

Provides a fallback locator chain for finding web elements:
    ID → name → data-testid → CSS → relative XPath/text match

If the primary locator fails, each fallback is tried in order.
Stale element references are also handled with automatic re-location.

Usage in generated tests:

    from execution.locators import find_element, find_and_click

    element = find_element(session, {
        "strategies": [
            {"by": "id", "value": "username"},
            {"by": "name", "value": "username"},
            {"by": "css", "value": "input[type='text']"},
            {"by": "xpath", "value": "//input[@placeholder='Username']"},
        ],
        "description": "Username input field"
    })
"""

import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Strategy names accepted from plans / DOM inspection (FR6)
SUPPORTED_STRATEGIES = (
    "id", "name", "css", "css_selector", "xpath", "tag", "class", "link_text", "partial_link_text",
)


def _q(value: str) -> str:
    """CSS attribute-value literal (JSON string quoting is valid CSS string syntax)."""
    return json.dumps(value)


def _page(session_or_page):
    return getattr(session_or_page, "page", session_or_page)


def to_playwright_locator(page, by: str, value: str):
    """Translate one {by, value} strategy into a Playwright Locator (first match)."""
    by = (by or "css").lower()
    if by == "id":
        loc = page.locator(f"[id={_q(value)}]")
    elif by == "name":
        loc = page.locator(f"[name={_q(value)}]")
    elif by == "xpath":
        loc = page.locator(f"xpath={value}")
    elif by == "class":
        loc = page.locator(f"[class~={_q(value)}]")
    elif by == "link_text":
        loc = page.get_by_role("link", name=value, exact=True)
    elif by == "partial_link_text":
        loc = page.get_by_role("link", name=value)
    else:  # css, css_selector, tag and unknown → CSS
        loc = page.locator(value)
    return loc.first


class LocatorChain:
    """
    A chain of locator strategies tried in priority order.

    Attributes:
        strategies: ordered list of {"by": str, "value": str} dicts
        description: human-readable label for logging
    """

    def __init__(
        self,
        strategies: list[dict],
        description: str = "element",
    ):
        self.strategies = strategies
        self.description = description

    @classmethod
    def from_element_info(cls, element_info: dict) -> "LocatorChain":
        """
        Build a LocatorChain from a DOM element info dict (as returned by
        the Test Generation Agent's inspect_dom).

        Priority: ID → name → data-testid → CSS class → type → text/XPath
        """
        strategies = []
        desc_parts = []

        if element_info.get("id"):
            strategies.append({"by": "id", "value": element_info["id"]})
            desc_parts.append(f"id={element_info['id']}")

        if element_info.get("name"):
            strategies.append({"by": "name", "value": element_info["name"]})

        if element_info.get("dataTest"):
            strategies.append({
                "by": "css",
                "value": f"[data-test='{element_info['dataTest']}']",
            })

        if element_info.get("dataTestId"):
            strategies.append({
                "by": "css",
                "value": f"[data-testid='{element_info['dataTestId']}']",
            })

        if element_info.get("dataCy"):
            strategies.append({
                "by": "css",
                "value": f"[data-cy='{element_info['dataCy']}']",
            })

        if element_info.get("className") and element_info["className"].strip():
            tag = element_info.get("tag", "")
            first_class = element_info["className"].strip().split()[0]
            strategies.append({"by": "css", "value": f"{tag}.{first_class}"})

        if element_info.get("type") and element_info.get("tag") == "input":
            strategies.append({
                "by": "css",
                "value": f"input[type='{element_info['type']}']",
            })

        if element_info.get("text") and element_info["text"].strip():
            text = element_info["text"].strip()[:50]
            strategies.append({
                "by": "xpath",
                "value": f"//*[contains(text(), '{text}')]",
            })

        if element_info.get("ariaLabel"):
            strategies.append({
                "by": "css",
                "value": f"[aria-label='{element_info['ariaLabel']}']",
            })

        description = " | ".join(desc_parts) if desc_parts else (
            element_info.get("tag", "element")
        )

        return cls(strategies=strategies, description=description)


def _strategies(locator) -> tuple[list[dict], str]:
    if isinstance(locator, dict):
        return locator.get("strategies", []), locator.get("description", "element")
    return locator.strategies, locator.description


def find_element(
    session,
    locator: dict | LocatorChain,
    timeout: int = 10,
    condition: str = "presence",
):
    """
    Find an element using a self-healing locator chain (FR6).

    Args:
        session: BrowserSession (or a Playwright Page)
        locator: either a LocatorChain or a dict with "strategies" and "description"
        timeout: max seconds to wait per strategy
        condition: "presence" | "visible" | "clickable"

    Returns:
        A Playwright Locator resolved to the first match, or None if all strategies fail.
    """
    from playwright.sync_api import Error as PlaywrightError

    page = _page(session)
    strategies, description = _strategies(locator)
    if not strategies:
        logger.warning(f"No locator strategies provided for '{description}'")
        return None

    state = "attached" if condition == "presence" else "visible"
    last_error = None
    for i, strategy in enumerate(strategies):
        by_str = strategy.get("by", "css")
        value = strategy.get("value", "")
        if not value:
            continue
        try:
            loc = to_playwright_locator(page, by_str, value)
            loc.wait_for(state=state, timeout=timeout * 1000)
            if condition == "clickable" and not loc.is_enabled():
                raise PlaywrightError(f"Element is disabled: {by_str}={value}")
            if i > 0:
                logger.info(
                    f"Self-healed '{description}': primary locator failed, "
                    f"succeeded with fallback #{i+1} ({by_str}={value})"
                )
            else:
                logger.debug(f"Located '{description}' via primary ({by_str}={value})")
            return loc
        except PlaywrightError as e:
            last_error = e
            logger.debug(f"Strategy {i+1}/{len(strategies)} failed for '{description}': {by_str}={value}")
            continue

    logger.warning(
        f"All {len(strategies)} locator strategies failed for '{description}'. "
        f"Last error: {str(last_error).splitlines()[0] if last_error else None}"
    )
    return None


def find_and_click(
    session,
    locator: dict | LocatorChain,
    timeout: int = 10,
) -> bool:
    """
    Find an element using the fallback chain and click it.

    Returns True on success, False if element not found or not clickable.
    """
    from playwright.sync_api import Error as PlaywrightError

    element = find_element(session, locator, timeout=timeout, condition="clickable")
    if element is None:
        return False
    try:
        element.click(timeout=timeout * 1000)
        return True
    except PlaywrightError as first_err:
        # Covered/animated element: fall back to a DOM click, as the Selenium version did
        try:
            element.evaluate("el => el.click()")
            logger.info(f"Used JS click fallback for '{_strategies(locator)[1]}'")
            return True
        except PlaywrightError as e:
            logger.warning(f"Click failed ({str(first_err).splitlines()[0]}); JS click also failed: {e}")
            return False


def find_and_type(
    session,
    locator: dict | LocatorChain,
    text: str,
    clear_first: bool = True,
    timeout: int = 10,
) -> bool:
    """
    Find an element using the fallback chain, optionally clear it, and type text.

    Returns True on success, False if element not found or not editable.
    """
    from playwright.sync_api import Error as PlaywrightError

    element = find_element(session, locator, timeout=timeout, condition="presence")
    if element is None:
        return False
    try:
        if clear_first:
            element.fill(text, timeout=timeout * 1000)
        else:
            element.press_sequentially(text, timeout=timeout * 1000)
        return True
    except PlaywrightError as e:
        logger.warning(f"Typing into '{_strategies(locator)[1]}' failed: {str(e).splitlines()[0]}")
        return False


def select_option(session, locator: dict | LocatorChain, value: str, by: str = "value", timeout: int = 10) -> bool:
    """Choose an <option> by value or visible text. Returns False if not found/selectable."""
    from playwright.sync_api import Error as PlaywrightError

    element = find_element(session, locator, timeout=timeout, condition="visible")
    if element is None:
        return False
    try:
        if by == "text":
            element.select_option(label=value, timeout=timeout * 1000)
        else:
            element.select_option(value=value, timeout=timeout * 1000)
        return True
    except PlaywrightError as e:
        logger.warning(f"Select on '{_strategies(locator)[1]}' failed: {str(e).splitlines()[0]}")
        return False


def element_text(element) -> str:
    """Rendered text of a located element ('' if None)."""
    if element is None:
        return ""
    try:
        return element.inner_text() or ""
    except Exception:
        return ""


def element_value(element) -> str:
    """Current value of an input/select/textarea ('' if None)."""
    if element is None:
        return ""
    try:
        return element.input_value() or ""
    except Exception:
        return element.get_attribute("value") or ""


def field_validation_message(element) -> str:
    """The browser's own validation message for a form field ('' when the field is valid).

    Fields with HTML rules (type="email", required, min/max, minlength/maxlength, pattern) are
    checked by the browser before the form is sent; an invalid one shows a native tooltip and
    the form never reaches the server.
    """
    if element is None:
        return ""
    try:
        return element.evaluate("e => (e.validity && !e.validity.valid) ? (e.validationMessage || 'invalid') : ''") or ""
    except Exception:
        return ""


def build_locator_chain(
    element_id: Optional[str] = None,
    element_name: Optional[str] = None,
    css_selector: Optional[str] = None,
    xpath: Optional[str] = None,
    text: Optional[str] = None,
    description: str = "element",
) -> dict:
    """
    Convenience function to build a locator dict from individual selectors.
    Used in generated test code.
    """
    strategies = []
    if element_id:
        strategies.append({"by": "id", "value": element_id})
    if element_name:
        strategies.append({"by": "name", "value": element_name})
    if css_selector:
        strategies.append({"by": "css", "value": css_selector})
    if xpath:
        strategies.append({"by": "xpath", "value": xpath})
    if text:
        strategies.append({
            "by": "xpath",
            "value": f"//*[contains(text(), '{text}')]",
        })

    return {"strategies": strategies, "description": description}
