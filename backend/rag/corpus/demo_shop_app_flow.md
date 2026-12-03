---
doc_type: app_flow
applies_to: http://localhost:8080
---
# Demo Shop — Application Flows

Demo Shop is the bundled application under test (`target_app/`). Every page has a heading
`[data-test="page-title"]`. Navigation links: `[data-test="home-link"]`, `[data-test="products-link"]`,
`[data-test="cart-link"]`, `[data-test="register-link"]`, and either `[data-test="login-link"]` or,
when signed in, `[data-test="nav-user"]` ("Signed in as <username>") plus `[data-test="logout-link"]`.

## Login flow

### Test accounts (use these exact values in tests)

| username | secret       | state                               |
|----------|--------------|-------------------------------------|
| alice    | Wonderland#1 | active                              |
| bob      | Builder#22   | active                              |
| mallory  | Locked#333   | permanently locked                  |
| dave     | Dungeon#44   | active — reserved for lockout tests |

### Behaviour
- **Path:** `/login`
- **Fields:** username `#username` / `[data-test="username"]`, password `#password` / `[data-test="password"]`,
  submit `#login-button` / `[data-test="login-button"]`.
- **Success:** redirects to `/account`, which shows `[data-test="welcome-message"]` with
  `Welcome back, <username>!`. If the login page was opened as `/login?next=/checkout`, success redirects to `/checkout`.
- **Errors** are shown in `#flash` / `[data-test="login-error"]`:
  - empty username or password → `Username and password are required.`
  - unknown user or wrong secret → `Invalid username or password.`
  - locked account → `This account is locked. Contact support.`
- **Lockout:** after 3 failed attempts for the same username within one browser session, that
  account is locked for the session; even the correct secret then shows the locked message.
  Use the `dave` account for lockout tests so other tests are unaffected.
- **Logout:** `[data-test="logout-link"]` goes to `/login`.
- `/account` requires login; anonymous visitors are redirected to `/login?next=/account`.

## Registration flow
- **Path:** `/register`
- **Fields:** `[data-test="username"]`, `[data-test="email"]`, `[data-test="age"]`, `[data-test="password"]`,
  `[data-test="confirm"]`; submit `#register-button` / `[data-test="register-button"]`.
- **Validation** (errors shown per field in `[data-test="error-<field>"]`, plus summary `[data-test="form-errors"]`
  with `Please fix the errors below.`):
  - username: 3–20 letters, digits or underscores → `Username must be 3-20 letters, digits or underscores.`
  - username already registered (alice, bob, mallory, dave or one registered earlier) → `That username is already taken.`
  - email must look like `name@domain.tld` → `Enter a valid email address.`
  - age: whole number from 18 to 120 inclusive → `Age must be a whole number from 18 to 120.`
  - password: at least 8 characters and at least one digit → `Password must be at least 8 characters and include a digit.`
  - confirm must equal password → `Passwords do not match.`
- **Success:** heading `Registration complete` and `[data-test="register-success"]` with `Account created for <username>.`
- Usernames are remembered until the app restarts, so a registration test must use a new username each run.

## Products, cart and checkout
- **Products:** `/products` lists three products: `p-100` Trail Backpack $49.99, `p-200` Water Bottle $12.50,
  `p-300` Head Lamp $25.99. Name `[data-test="product-name-<id>"]`, price `[data-test="product-price-<id>"]`,
  add button `[data-test="add-to-cart-<id>"]` (also `#add-<id>`).
- **Adding** a product redirects to `/cart`.
- **Cart:** `/cart` shows item count `[data-test="cart-count"]`, rows `[data-test="cart-item-<id>"]` with quantity
  `[data-test="cart-qty-<id>"]`, and total `[data-test="cart-total"]` (e.g. `$62.49` for one backpack + one bottle).
  An empty cart shows `[data-test="cart-empty"]` with `Your cart is empty.`
- **Quantity limit:** at most 5 of one product. Adding a 6th shows `[data-test="cart-error"]` with
  `Maximum quantity is 5 per item.` and the quantity stays 5.
- **Checkout:** `[data-test="checkout-link"]` → `/checkout`. Anonymous users are redirected to
  `/login?next=/checkout`. A signed-in user sees heading `Thank you for your order!` and
  `[data-test="order-total"]` with `Order total: $<amount>`; the cart is then emptied.
- The cart belongs to the browser session, so every test starts with an empty cart.

## Security expectations
- All user input is HTML-escaped: submitting `<script>alert(1)</script>` as a username must be rejected by
  validation (registration) or shown as plain text, never executed.
- SQL-injection style input such as `' OR '1'='1` must not log anyone in; it yields `Invalid username or password.`
