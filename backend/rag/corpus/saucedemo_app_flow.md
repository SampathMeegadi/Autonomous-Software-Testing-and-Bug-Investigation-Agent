---
doc_type: app_flow
applies_to: https://www.saucedemo.com
---
# Application Flow Documentation — SauceDemo E-Commerce

## Overview
SauceDemo (`https://www.saucedemo.com`) is an e-commerce reference web application providing authentication, product inventory sorting, shopping cart management, and a two-step checkout flow.

## Login Flow
- **URL:** `/`
- **Elements:** Username input (`#user-name`, `[data-test="username"]`), Password input (`#password`, `[data-test="password"]`), Login submit button (`#login-button`, `[data-test="login-button"]`)
- **Test Credentials:**
  - `standard_user` / `secret_sauce` — normal working account
  - `locked_out_user` / `secret_sauce` — blocked account; shows `[data-test="error"]` with `Epic sadface: Sorry, this user has been locked out.`
  - `problem_user` / `secret_sauce` — triggers UI image, cart, and checkout form bugs
  - `performance_glitch_user` / `secret_sauce` — introduces artificial delay before rendering `/inventory.html`
- **Success:** Redirects to `/inventory.html` with `[data-test="title"]` displaying `Products`
- **Failure:** Displays `[data-test="error"]` banner (`Username and password do not match any user in this service` or locked-out message)
- **Logout:** Open burger menu `#react-burger-menu-btn`, click `#logout_sidebar_link` to return to `/`

## Product Inventory & Sorting Flow
- **URL:** `/inventory.html`
- **Product List:** `.inventory_item` cards with `[data-test="inventory-item-name"]` and `[data-test="inventory-item-price"]`
- **Sort Dropdown:** `<select data-test="product-sort-container">` with values `az` (Name A-Z), `za` (Name Z-A), `lohi` (Price low-high), `hilo` (Price high-low)
- **Add / Remove Cart Action:** Clicking `[data-test="add-to-cart-sauce-labs-backpack"]` updates button to `[data-test="remove-sauce-labs-backpack"]` and increments `[data-test="shopping-cart-badge"]`

## Shopping Cart & Checkout Flow
- **Cart URL:** `/cart.html` via `[data-test="shopping-cart-link"]`; proceed via `[data-test="checkout"]`
- **Checkout Step 1 (`/checkout-step-one.html`):** Required fields `#first-name` (`[data-test="firstName"]`), `#last-name` (`[data-test="lastName"]`), `#postal-code` (`[data-test="postalCode"]`), submit `#continue` (`[data-test="continue"]`)
- **Validation Errors:** Missing field shows `[data-test="error"]` (e.g. `Error: First Name is required`, `Error: Last Name is required`, `Error: Postal Code is required`)
- **Checkout Step 2 (`/checkout-step-two.html`):** Displays item summary, subtotal, tax, total, and `#finish` (`[data-test="finish"]`)
- **Order Completion (`/checkout-complete.html`):** `[data-test="complete-header"]` renders `Thank you for your order!`
