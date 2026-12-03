---
doc_type: past_bug
applies_to: http://localhost:8080
---
# Past bug DS-101: cart total wrong for multiple quantities

**Severity:** High · **Status:** Fixed · **Area:** cart

## Summary
Adding the same product twice showed the correct quantity in `[data-test="cart-qty-p-100"]` (2) but
`[data-test="cart-total"]` still showed the single-item price ($49.99 instead of $99.98).

## Root cause
The total multiplied price by 1 instead of the line quantity.

## How it was caught
An assertion on `[data-test="cart-total"]` after adding the same product twice:
`AssertionError: Expected '$99.98' in text, got '$49.99'`.

## Lesson for tests
Cart tests should assert the total for quantities greater than one, and for mixed products.
