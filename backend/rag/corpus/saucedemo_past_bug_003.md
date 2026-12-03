---
doc_type: past_bug
applies_to: https://www.saucedemo.com
---
# Bug Report: Inventory Add-to-Cart and Remove Button State Drift

**Bug ID:** BUG-003
**Severity:** Medium
**Status:** Fixed
**Module:** cart / inventory / selector

## Summary
On `/inventory.html`, clicking `[data-test="remove-sauce-labs-backpack"]` under `problem_user` does not decrement `[data-test="shopping-cart-badge"]` or reset the button selector back to `[data-test="add-to-cart-sauce-labs-backpack"]`, causing `NoSuchElementException` on subsequent assertions.

## Root Cause
Button click handler failed to dispatch cart removal when item state was already cached, and selector migration renamed old CSS classes to `data-test` attributes (`add-to-cart-*` / `remove-*`).

## Evidence
- Error: `NoSuchElementException: Unable to locate element: [data-test='add-to-cart-sauce-labs-backpack']`
- Cart badge text remained `1` after clicking Remove

## Resolution
- Use consistent `data-test` locators (`[data-test="add-to-cart-..."]` / `[data-test="remove-..."]`).
- Assert both button state flip and `[data-test="shopping-cart-badge"]` count update.
