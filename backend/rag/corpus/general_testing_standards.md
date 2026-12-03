---
doc_type: coding_standards
applies_to: "*"
---
# General UI Test Standards (all applications)

## Selector priority
1. `data-test` / `data-testid` attributes
2. element `id`
3. `name` attribute
4. structural CSS (`form#login button[type=submit]`)
5. XPath with visible text — last resort. Never absolute XPaths.

## Assertions
- Every test asserts the observable outcome stated in the requirement: a message, a URL change,
  a value, or the presence/absence of an element.
- Negative tests assert the specific error message, not just "some error".
- Security tests assert that the attack had no effect (no access granted, payload not executed).

## Independence and data
- Each test starts from a fresh browser session and must not depend on other tests.
- Data that must be unique (new usernames, emails) must be generated per run.

## Waiting
- Explicit waits only; never fixed sleeps or implicit waits.
