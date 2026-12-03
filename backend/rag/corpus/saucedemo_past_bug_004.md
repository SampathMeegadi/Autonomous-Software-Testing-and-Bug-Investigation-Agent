---
doc_type: past_bug
applies_to: https://www.saucedemo.com
---
# Bug Report: Inventory Page Render Timeout for performance_glitch_user

**Bug ID:** BUG-004
**Severity:** Medium
**Status:** Fixed
**Module:** timeout / network / inventory

## Summary
Logging in as `performance_glitch_user` introduces a ~5-second delay before transitioning to `/inventory.html`. Automated tests using short 2–3 second timeouts or naive `time.sleep(1)` fail with `TimeoutException` when waiting for `.inventory_list`.

## Root Cause
Slow synchronous inventory data initialization blocks rendering on `/inventory.html` beyond aggressive client-side Selenium wait thresholds.

## Evidence
- Error: `selenium.common.exceptions.TimeoutException` waiting for visibility of `.inventory_list`
- Browser network/performance trace shows 5000ms render stall after `/login` submit

## Resolution
- Configure `WebDriverWait(driver, 15)` on post-login inventory verification.
- Wait explicitly for `EC.url_contains("/inventory.html")` and `EC.visibility_of_element_located((By.CSS_SELECTOR, "[data-test='inventory-list']"))`.
