---
doc_type: past_bug
applies_to: https://www.saucedemo.com
---
# Bug Report: Cart Sort Dropdown & Checkout Total Precision Mismatch

**Bug ID:** BUG-005
**Severity:** Medium
**Status:** Open
**Module:** inventory / checkout / ui

## Summary
Selecting `lohi` (Price low to high) in `[data-test="product-sort-container"]` under `problem_user` ignores the sort selection, and checkout summary total (`[data-test="total-label"]`) has previously broken when floating-point tax rounding mismatched item prices.

## Root Cause
Inventory sort state callback returned early without re-ordering the product array, and currency arithmetic used unrounded floats instead of cents integers.

## Evidence
- AssertionError: Expected first item price `$7.99` after selecting `lohi`, got `$29.99`
- Element `[data-test="product-sort-container"]` remained on `az`

## Resolution
- Select sort option via `selenium.webdriver.support.ui.Select` and verify first/last `.inventory_item_price` values.
- Compute item subtotal, tax, and total using integer cent precision on `/checkout-step-two.html`.
