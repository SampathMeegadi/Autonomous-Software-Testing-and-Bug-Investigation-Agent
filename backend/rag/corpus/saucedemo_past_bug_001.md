---
doc_type: past_bug
applies_to: https://www.saucedemo.com
---
# Bug Report: Locked-Out User Login Failure on Auth Submission

**Bug ID:** BUG-001
**Severity:** High
**Status:** Fixed
**Module:** authentication / login

## Summary
When authenticating with `locked_out_user` and `secret_sauce` on `/`, the application rejects login and displays `[data-test="error"]` (`Epic sadface: Sorry, this user has been locked out.`). Tests expecting redirect to `/inventory.html` fail with `TimeoutException` or `AssertionError`.

## Root Cause
Authentication validation denies locked accounts prior to session creation, preventing navigation to `/inventory.html` and rendering the lock-out error banner instead of product cards.

## Evidence
- Error: `TimeoutException` waiting for URL `/inventory.html` or `[data-test="title"]`
- UI Banner: `[data-test="error"]` contains `Epic sadface: Sorry, this user has been locked out.`

## Resolution
- Separate happy-path login scenarios (`standard_user`) from negative lock-out scenarios (`locked_out_user`).
- Assert `[data-test="error"]` visibility and message text for locked-out login tests.
