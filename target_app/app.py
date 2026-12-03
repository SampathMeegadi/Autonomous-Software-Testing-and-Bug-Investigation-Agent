"""
Demo Shop — a small web application under test, bundled with the project.

Purpose:
  - a reliable local target for end-to-end runs of the agent (no internet needed)
  - real source code for automated mutation testing (PRD §8.2): the mutation
    runner injects bugs into this file and checks whether the generated suite
    catches them.

Run:  python -m uvicorn app:app --port 8080     (from this directory)

All behaviour is documented for the agent in backend/rag/corpus/demo_shop_*.md.
Lines marked `# no-mutate` are infrastructure and excluded from mutation.
"""

import html
import re
import secrets
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

app = FastAPI(title="Demo Shop", docs_url=None, redoc_url=None, openapi_url=None)  # no-mutate

USERS = {
    "alice": {"password": "Wonderland#1", "locked": False},
    "bob": {"password": "Builder#22", "locked": False},
    "mallory": {"password": "Locked#333", "locked": True},
    "dave": {"password": "Dungeon#44", "locked": False},
}
MAX_FAILED_LOGINS = 3
MAX_QTY_PER_ITEM = 5
PRODUCTS = {
    "p-100": {"name": "Trail Backpack", "price_cents": 4999},
    "p-200": {"name": "Water Bottle", "price_cents": 1250},
    "p-300": {"name": "Head Lamp", "price_cents": 2599},
}

_sessions: dict[str, dict] = {}       # no-mutate
_registered: dict[str, dict] = {}     # no-mutate


# ── helpers ───────────────────────────────────────────────────────

def _page(title: str, body: str, user: str | None = None) -> HTMLResponse:  # no-mutate
    nav_user = (
        f'<span id="nav-user" data-test="nav-user">Signed in as {html.escape(user)}</span> '
        f'<a href="/logout" id="logout-link" data-test="logout-link">Log out</a>'
        if user else '<a href="/login" id="login-link" data-test="login-link">Log in</a>'
    )
    return HTMLResponse(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)} · Demo Shop</title>
<style>body{{font-family:sans-serif;max-width:720px;margin:24px auto}} .error{{color:#b00020}}
.success{{color:#0a7a2f}} label{{display:block;margin-top:8px}} nav a{{margin-right:12px}}</style></head>
<body><nav><a href="/" data-test="home-link">Home</a><a href="/products" data-test="products-link">Products</a>
<a href="/cart" id="cart-link" data-test="cart-link">Cart</a><a href="/register" data-test="register-link">Register</a>
{nav_user}</nav><main>{body}</main></body></html>""")


def _session(request: Request) -> dict:  # no-mutate
    sid = request.cookies.get("sid")
    if sid and sid in _sessions:
        return _sessions[sid]
    return {}


def _with_session(response, request: Request, data: dict):  # no-mutate
    sid = request.cookies.get("sid") or secrets.token_hex(16)
    _sessions[sid] = data
    response.set_cookie("sid", sid, httponly=True, samesite="lax")
    return response


async def _form(request: Request) -> dict:  # no-mutate
    """Parse an urlencoded form body with the standard library (no python-multipart needed)."""
    body = (await request.body()).decode("utf-8", errors="replace")
    return {k: v[0] for k, v in parse_qs(body, keep_blank_values=True).items()}


def _money(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


# ── health ────────────────────────────────────────────────────────

@app.get("/healthz")
def healthz():  # no-mutate
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _session(request).get("user")
    return _page("Home", '<h1 data-test="page-title">Welcome to Demo Shop</h1>'
                 '<p>Browse <a href="/products">products</a> or <a href="/register">create an account</a>.</p>', user)


# ── login / logout ────────────────────────────────────────────────

def _login_form(message: str = "", username: str = "", next_path: str = "") -> str:  # no-mutate
    msg = f'<div id="flash" class="error" data-test="login-error" role="alert">{html.escape(message)}</div>' if message else ""
    return f"""<h1 data-test="page-title">Log in</h1>{msg}
<form method="post" action="/login" id="login-form">
<input type="hidden" name="next" value="{html.escape(next_path)}">
<label for="username">Username</label><input id="username" name="username" data-test="username" value="{html.escape(username)}">
<label for="password">Password</label><input id="password" name="password" type="password" data-test="password">
<button id="login-button" type="submit" data-test="login-button">Log in</button></form>"""


def check_credentials(username: str, password: str, failed: dict) -> str | None:
    """Return an error message, or None when the credentials are valid.

    `failed` counts failed attempts per username within one browser session;
    after MAX_FAILED_LOGINS failures that account is locked for the session.
    """
    if not username or not password:
        return "Username and password are required."
    user = USERS.get(username)
    if user is None:
        return "Invalid username or password."
    if user["locked"] or failed.get(username, 0) >= MAX_FAILED_LOGINS:
        return "This account is locked. Contact support."
    if user["password"] != password:
        failed[username] = failed.get(username, 0) + 1
        return "Invalid username or password."
    failed[username] = 0
    return None


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = ""):
    session = _session(request)
    return _with_session(_page("Log in", _login_form(next_path=next), session.get("user")), request, session)


@app.post("/login")
async def login_submit(request: Request):
    form = await _form(request)
    username, password, next = form.get("username", "").strip(), form.get("password", ""), form.get("next", "")
    session = _session(request)
    error = check_credentials(username, password, session.setdefault("failed", {}))
    if error:
        return _with_session(_page("Log in", _login_form(error, username, next)), request, session)
    target = next if next.startswith("/") and not next.startswith("//") else "/account"
    session["user"] = username
    return _with_session(RedirectResponse(target, status_code=303), request, session)


@app.get("/account", response_class=HTMLResponse)
def account(request: Request):
    user = _session(request).get("user")
    if not user:
        return RedirectResponse("/login?next=/account", status_code=303)
    return _page("Account", f'<h1 data-test="page-title">My account</h1>'
                 f'<p id="welcome" class="success" data-test="welcome-message">Welcome back, {html.escape(user)}!</p>', user)


@app.get("/logout")
def logout(request: Request):
    session = _session(request)
    session.pop("user", None)
    resp = RedirectResponse("/login", status_code=303)
    return _with_session(resp, request, session)


# ── registration ──────────────────────────────────────────────────

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]+$")


def validate_registration(username: str, email: str, age: str, password: str, confirm: str) -> dict:
    errors = {}
    if not (3 <= len(username) <= 20) or not _USERNAME_RE.match(username):
        errors["username"] = "Username must be 3-20 letters, digits or underscores."
    elif username.lower() in USERS or username.lower() in _registered:
        errors["username"] = "That username is already taken."
    if not _EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address."
    if not age.isdigit() or not (18 <= int(age) <= 120):
        errors["age"] = "Age must be a whole number from 18 to 120."
    if len(password) < 8 or not any(c.isdigit() for c in password):
        errors["password"] = "Password must be at least 8 characters and include a digit."
    elif password != confirm:
        errors["confirm"] = "Passwords do not match."
    return errors


def _register_form(values: dict | None = None, errors: dict | None = None) -> str:  # no-mutate
    values, errors = values or {}, errors or {}

    def field(name, label, ftype="text"):
        err = errors.get(name)
        err_html = f'<div class="error field-error" data-test="error-{name}">{html.escape(err)}</div>' if err else ""
        val = "" if ftype == "password" else html.escape(values.get(name, ""))
        return (f'<label for="{name}">{label}</label><input id="{name}" name="{name}" type="{ftype}" '
                f'data-test="{name}" value="{val}">{err_html}')

    summary = ('<div id="form-errors" class="error" data-test="form-errors" role="alert">'
               'Please fix the errors below.</div>') if errors else ""
    return (f'<h1 data-test="page-title">Create account</h1>{summary}<form method="post" action="/register" id="register-form">'
            + field("username", "Username") + field("email", "Email", "email") + field("age", "Age")
            + field("password", "Password", "password") + field("confirm", "Confirm password", "password")
            + '<button id="register-button" type="submit" data-test="register-button">Create account</button></form>')


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return _page("Register", _register_form(), _session(request).get("user"))


@app.post("/register", response_class=HTMLResponse)
async def register_submit(request: Request):
    form = await _form(request)
    username, email, age = form.get("username", "").strip(), form.get("email", "").strip(), form.get("age", "").strip()
    password, confirm = form.get("password", ""), form.get("confirm", "")
    errors = validate_registration(username, email, age, password, confirm)
    if errors:
        return _page("Register", _register_form({"username": username, "email": email, "age": age}, errors))
    _registered[username.lower()] = {"email": email}
    return _page("Registered", f'<h1 data-test="page-title">Registration complete</h1>'
                 f'<p id="register-success" class="success" data-test="register-success">'
                 f'Account created for {html.escape(username)}.</p>')


# ── products / cart / checkout ───────────────────────────────────

@app.get("/products", response_class=HTMLResponse)
def products(request: Request):
    rows = "".join(
        f'<li class="product" data-test="product-{pid}"><span class="product-name" data-test="product-name-{pid}">'
        f'{html.escape(p["name"])}</span> — <span class="product-price" data-test="product-price-{pid}">{_money(p["price_cents"])}</span>'
        f'<form method="post" action="/cart/add" style="display:inline"><input type="hidden" name="product_id" value="{pid}">'
        f'<button type="submit" id="add-{pid}" data-test="add-to-cart-{pid}">Add to cart</button></form></li>'
        for pid, p in PRODUCTS.items()
    )
    return _page("Products", f'<h1 data-test="page-title">Products</h1><ul id="product-list">{rows}</ul>',
                 _session(request).get("user"))


def add_to_cart(cart: dict, product_id: str) -> str | None:
    if product_id not in PRODUCTS:
        return "Unknown product."
    if cart.get(product_id, 0) >= MAX_QTY_PER_ITEM:
        return f"Maximum quantity is {MAX_QTY_PER_ITEM} per item."
    cart[product_id] = cart.get(product_id, 0) + 1
    return None


def cart_total_cents(cart: dict) -> int:
    return sum(PRODUCTS[pid]["price_cents"] * qty for pid, qty in cart.items() if qty > 0)


@app.post("/cart/add")
async def cart_add(request: Request):
    product_id = (await _form(request)).get("product_id", "")
    session = _session(request)
    cart = session.setdefault("cart", {})
    error = add_to_cart(cart, product_id)
    session["cart_error"] = error
    return _with_session(RedirectResponse("/cart", status_code=303), request, session)


@app.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request):
    session = _session(request)
    cart = session.get("cart", {})
    error = session.pop("cart_error", None)
    count = sum(cart.values())
    items = "".join(
        f'<tr data-test="cart-item-{pid}"><td>{html.escape(PRODUCTS[pid]["name"])}</td>'
        f'<td data-test="cart-qty-{pid}">{qty}</td><td>{_money(PRODUCTS[pid]["price_cents"] * qty)}</td></tr>'
        for pid, qty in cart.items() if qty > 0
    )
    err_html = f'<div id="cart-error" class="error" data-test="cart-error" role="alert">{html.escape(error)}</div>' if error else ""
    body = (f'<h1 data-test="page-title">Your cart</h1>{err_html}'
            f'<p>Items: <span id="cart-count" data-test="cart-count">{count}</span></p>'
            + (f'<table id="cart-table"><tr><th>Item</th><th>Qty</th><th>Subtotal</th></tr>{items}</table>'
               if count else '<p id="cart-empty" data-test="cart-empty">Your cart is empty.</p>')
            + f'<p>Total: <strong id="cart-total" data-test="cart-total">{_money(cart_total_cents(cart))}</strong></p>'
            + ('<a href="/checkout" id="checkout-link" data-test="checkout-link">Checkout</a>' if count else ""))
    return _page("Cart", body, session.get("user"))


@app.get("/checkout", response_class=HTMLResponse)
def checkout(request: Request):
    session = _session(request)
    if not session.get("user"):
        return RedirectResponse("/login?next=/checkout", status_code=303)
    cart = session.get("cart", {})
    if not sum(cart.values()):
        return RedirectResponse("/cart", status_code=303)
    total = cart_total_cents(cart)
    session["cart"] = {}
    return _page("Order placed", f'<h1 data-test="page-title">Thank you for your order!</h1>'
                 f'<p id="order-total" class="success" data-test="order-total">Order total: {_money(total)}</p>',
                 session.get("user"))
