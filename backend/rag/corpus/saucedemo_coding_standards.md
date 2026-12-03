---
doc_type: coding_standards
applies_to: https://www.saucedemo.com
---
# Coding Standards for SauceDemo Test Automation

## Selector Priority (FR6 — Self-Healing Locators)
1. **data-test attribute** — highest priority for SauceDemo: `By.CSS_SELECTOR, "[data-test='username']"`
2. **ID attribute** — stable element IDs: `By.ID, "user-name"`, `By.ID, "login-button"`
3. **Name attribute** — fallback input attribute: `By.NAME, "user-name"`
4. **Structural CSS selector** — `.inventory_item .inventory_item_name`
5. **XPath with visible text** — last resort: `By.XPATH, "//button[contains(., 'Checkout')]"`

Never rely on brittle absolute XPaths (`/html/body/div[1]/div/...`).

## Waiting Strategy
- Always use explicit waits (`WebDriverWait(driver, 10)` with `expected_conditions`).
- Increase explicit wait timeout to 15–20 seconds when testing slow paths such as `performance_glitch_user`.
- Never use `time.sleep()` or `implicitly_wait()`.

## Test Structure & Independence
- One test class per SauceDemo feature area (authentication, inventory, cart, checkout).
- Keep every test independent: log in cleanly in `setup_method` or at the start of the test case.
- Name tests descriptively (e.g., `test_login_standard_user_success`, `test_checkout_missing_postal_code`).

## Assertion Best Practices
- Assert both route transition (`"/inventory.html" in driver.current_url`) and confirmation UI text (`"Products"` or `"Thank you for your order!"`).
- On negative auth/validation tests, assert the exact `[data-test="error"]` banner message.
- On failure, capture a screenshot and browser logs for root-cause investigation.

## Security Testing Guidelines
- Only target allow-listed test environments (`FR8`).
- Use SauceDemo sandbox test accounts (`standard_user`, `locked_out_user`) via test config rather than hardcoding production secrets.
