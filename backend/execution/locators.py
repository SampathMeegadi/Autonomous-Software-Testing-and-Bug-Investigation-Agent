from __future__ import annotations
"""
Self-Healing Locator Utility (PRD §3.1 — FR6)

Provides a fallback locator chain for finding web elements:
    ID → name → data-testid → CSS → relative XPath/text match

If the primary locator fails, each fallback is tried in order.
Stale element references are also handled with automatic re-location.

Usage in generated tests:

    from execution.locators import find_element, find_and_click

    element = find_element(driver, {
        "strategies": [
            {"by": "id", "value": "username"},
            {"by": "name", "value": "username"},
            {"by": "css", "value": "input[type='text']"},
            {"by": "xpath", "value": "//input[@placeholder='Username']"},
        ],
        "description": "Username input field"
    })
"""

import logging
from typing import Optional

from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    StaleElementReferenceException,
    ElementNotInteractableException,
)

logger = logging.getLogger(__name__)

# ── Strategy → Selenium By mapping ──────────────────────────────
STRATEGY_MAP = {
    "id": By.ID,
    "name": By.NAME,
    "css": By.CSS_SELECTOR,
    "css_selector": By.CSS_SELECTOR,
    "xpath": By.XPATH,
    "tag": By.TAG_NAME,
    "class": By.CLASS_NAME,
    "link_text": By.LINK_TEXT,
    "partial_link_text": By.PARTIAL_LINK_TEXT,
}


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


def find_element(
    driver: WebDriver,
    locator: dict | LocatorChain,
    timeout: int = 10,
    condition: str = "presence",
) -> Optional[WebElement]:
    """
    Find an element using a self-healing locator chain (FR6).

    Args:
        driver: Selenium WebDriver instance
        locator: either a LocatorChain or a dict with "strategies" and "description"
        timeout: max seconds to wait per strategy
        condition: "presence" | "visible" | "clickable"

    Returns:
        The found WebElement, or None if all strategies fail.
    """
    if isinstance(locator, dict):
        strategies = locator.get("strategies", [])
        description = locator.get("description", "element")
    else:
        strategies = locator.strategies
        description = locator.description

    if not strategies:
        logger.warning(f"No locator strategies provided for '{description}'")
        return None

    last_error = None

    for i, strategy in enumerate(strategies):
        by_str = strategy.get("by", "css")
        value = strategy.get("value", "")
        by = STRATEGY_MAP.get(by_str, By.CSS_SELECTOR)

        try:
            wait = WebDriverWait(
                driver, timeout,
                ignored_exceptions=[StaleElementReferenceException],
            )

            if condition == "clickable":
                element = wait.until(
                    EC.element_to_be_clickable((by, value))
                )
            elif condition == "visible":
                element = wait.until(
                    EC.visibility_of_element_located((by, value))
                )
            else:
                element = wait.until(
                    EC.presence_of_element_located((by, value))
                )

            if i > 0:
                logger.info(
                    f"Self-healed '{description}': primary locator failed, "
                    f"succeeded with fallback #{i+1} ({by_str}={value})"
                )
            else:
                logger.debug(
                    f"Located '{description}' via primary ({by_str}={value})"
                )

            return element

        except StaleElementReferenceException:
            # Element was found but went stale — retry this strategy once
            logger.debug(
                f"Stale element for '{description}', retrying: {by_str}={value}"
            )
            try:
                element = WebDriverWait(driver, timeout // 2 + 1).until(
                    EC.presence_of_element_located((by, value))
                )
                return element
            except Exception:
                continue
        except Exception as e:
            last_error = e
            logger.debug(
                f"Strategy {i+1}/{len(strategies)} failed for "
                f"'{description}': {by_str}={value}"
            )
            continue

    logger.warning(
        f"All {len(strategies)} locator strategies failed for '{description}'. "
        f"Last error: {last_error}"
    )
    return None


def find_and_click(
    driver: WebDriver,
    locator: dict | LocatorChain,
    timeout: int = 10,
) -> bool:
    """
    Find an element using the fallback chain and click it.

    Returns True on success, False if element not found or not clickable.
    """
    element = find_element(driver, locator, timeout=timeout, condition="clickable")
    if element is None:
        return False

    try:
        element.click()
        return True
    except ElementNotInteractableException:
        # Try JavaScript click as last resort
        try:
            driver.execute_script("arguments[0].click();", element)
            logger.info(
                f"Used JS click fallback for '{getattr(locator, 'description', 'element')}'"
            )
            return True
        except Exception as e:
            logger.warning(f"JS click also failed: {e}")
            return False
    except StaleElementReferenceException:
        # Re-find and click
        element = find_element(driver, locator, timeout=timeout, condition="clickable")
        if element:
            try:
                element.click()
                return True
            except Exception:
                return False
        return False


def find_and_type(
    driver: WebDriver,
    locator: dict | LocatorChain,
    text: str,
    clear_first: bool = True,
    timeout: int = 10,
) -> bool:
    """
    Find an element using the fallback chain, optionally clear it, and type text.

    Returns True on success, False if element not found.
    """
    element = find_element(driver, locator, timeout=timeout, condition="presence")
    if element is None:
        return False

    try:
        if clear_first:
            element.clear()
        element.send_keys(text)
        return True
    except StaleElementReferenceException:
        element = find_element(driver, locator, timeout=timeout)
        if element:
            if clear_first:
                element.clear()
            element.send_keys(text)
            return True
        return False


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
