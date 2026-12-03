---
doc_type: past_bug
applies_to: https://www.saucedemo.com
---
# Bug Report: Checkout Form Last Name Input Overwritten for problem_user

**Bug ID:** BUG-002
**Severity:** High
**Status:** Open
**Module:** checkout / form

## Summary
On `/checkout-step-one.html` under `problem_user`, typing into `#last-name` (`[data-test="lastName"]`) fails to retain the value and overwrites `#first-name`, causing form submission via `#continue` to fail with `Error: Last Name is required`.

## Root Cause
The checkout form `onChange` handler for the last-name input binds to the `firstName` state setter instead of `lastName`, leaving the `lastName` field empty when clicking `#continue`.

## Evidence
- Error: `[data-test="error"]` text `Error: Last Name is required` on `/checkout-step-one.html`
- DOM value check after `send_keys`: `lastName` input attribute `value` remains empty string `""`

## Resolution
- Fix input change handler binding on `#last-name` / `[data-test="lastName"]`.
- Verify input `value` attributes after `send_keys` before clicking `#continue`.
