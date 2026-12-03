---
doc_type: past_bug
applies_to: http://localhost:8080
---
# Past bug DS-102: registration accepted age 17

**Severity:** Medium · **Status:** Fixed · **Area:** registration

## Summary
The registration form accepted `17` in `[data-test="age"]` and showed `Registration complete`.
The minimum age is 18.

## Root cause
Off-by-one in the age range check (`>` instead of `>=`).

## How it was caught
A boundary test submitting 17 expected `[data-test="error-age"]` with
`Age must be a whole number from 18 to 120.` but found no such element:
`AssertionError: Assertion target not found: age error message`.

## Lesson for tests
Boundary tests must cover both sides of every limit: 17/18 and 120/121 for age,
2/3 and 20/21 characters for username, 7/8 characters for password.
