from __future__ import annotations
"""
Deterministic code generation + validation for Selenium/PyTest tests (FR4–FR6, FR8, FR18).

The LLM never writes Python directly. It produces a structured step plan
(`GeneratedTestPlanLLM`), which this module compiles into code with every
user/LLM-provided value emitted via `repr()` — so plan content cannot inject code.

Generated tests:
  - contain no absolute URLs; they navigate with `open_path()` relative to the
    TARGET_ORIGIN that the Execution Engine validated against the allow-list
  - locate every element through the self-healing locator chain (FR6)
  - verify the browser stayed on the approved origin after navigation/clicks

`validate_generated_code` is an AST-based gate (imports, calls, literals,
assertions) applied to every file before it is written to disk.
"""

import ast
import os
import re
import uuid
from urllib.parse import urlparse

from config.settings import settings

# ── Plan → code ──────────────────────────────────────────────────

ASSERTION_ACTIONS = {
    "assert_text_contains",
    "assert_text_not_contains",
    "assert_url_contains",
    "assert_element_present",
    "assert_value_equals",
}

_ALLOWED_IMPORT_ROOTS = {"os", "sys", "pytest", "selenium", "execution"}
_ALLOWED_EXECUTION_MODULES = {"execution.locators", "execution.runtime"}
_FORBIDDEN_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "input", "breakpoint", "memoryview",
}
_FORBIDDEN_ATTRS = {"implicitly_wait", "execute_cdp_cmd", "system", "popen", "remove", "unlink", "rmtree", "kill"}
_ABSOLUTE_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_DESTRUCTIVE_SQL_RE = re.compile(r"\b(DROP|TRUNCATE|ALTER)\s+TABLE\b|\bDELETE\s+FROM\b", re.IGNORECASE)
_SECRET_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\bBearer\s+[A-Za-z0-9._-]{16,}|\bAKIA[0-9A-Z]{16}\b")


class PlanCompileError(ValueError):
    """The step plan cannot be compiled into a safe test."""


def safe_identifier(text: str, fallback: str = "generated_test", max_len: int = 60) -> str:
    ident = re.sub(r"[^a-z0-9_]+", "_", (text or "").lower()).strip("_")[:max_len].strip("_")
    if not ident or ident[0].isdigit():
        ident = f"{fallback}_{ident}" if ident else fallback
    return ident


def to_relative_path(raw: str | None, generation_url: str) -> str:
    """Convert a plan navigation value into a path on the generation target's origin."""
    gen = urlparse(generation_url)
    default_path = (gen.path or "/") + (f"?{gen.query}" if gen.query else "")
    if not raw or not raw.strip():
        return default_path
    value = raw.strip()
    parsed = urlparse(value)
    if parsed.scheme or value.startswith("//"):
        if parsed.scheme not in ("http", "https") or parsed.netloc != gen.netloc:
            raise PlanCompileError(f"Plan navigates off the target origin: {value!r}")
        return (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    return value if value.startswith("/") else "/" + value


def _clean(value: str | None) -> str:
    # Test inputs (emails, test passwords) must survive verbatim — they are emitted via
    # repr() so they cannot inject code. Real secrets are rejected by the validator.
    return str(value) if value is not None else ""


_PLACEHOLDER_RE = re.compile(r"\{\{\s*([^}]*?)\s*\}\}|<\s*(username|password|email|value)\s*>", re.IGNORECASE)


def _value_expr(value: str | None) -> str:
    """Python expression for a test value; {{unique}} is resolved at runtime."""
    text = _clean(value)
    for m in _PLACEHOLDER_RE.finditer(text):
        if (m.group(1) or "").lower() != "unique":
            raise PlanCompileError(
                f"Unresolved placeholder {m.group(0)!r}: use the concrete test data given in the scenario "
                "or knowledge base (only {{unique}} is allowed)"
            )
    return f"unique_value({text!r})" if "{{unique}}" in text else repr(text)


def _locator(step) -> dict:
    strategies = [{"by": s.by, "value": _clean(s.value)} for s in step.strategies if s.value]
    return {"strategies": strategies, "description": _clean(step.description or "element")[:80]}


def plan_selectors(plan) -> list[dict]:
    """Human-readable selector summary for the dashboard (FR5/FR6)."""
    out = []
    for step in plan.steps:
        strats = [f"{s.by}:{s.value}" for s in step.strategies]
        if strats:
            out.append({"name": step.description or step.action, "primary": strats[0], "fallbacks": strats[1:]})
    return out


def compile_plan(plan, generation_url: str, test_name: str) -> list[str]:
    """Compile a validated GeneratedTestPlanLLM into the body of one test method."""
    if not plan.steps:
        raise PlanCompileError("Plan has no steps")
    if not any(s.action in ASSERTION_ACTIONS for s in plan.steps):
        raise PlanCompileError("Plan has no assertion step")

    lines = [f"    def test_{test_name}(self):"]
    navigated = False

    for idx, step in enumerate(plan.steps, start=1):
        action = step.action
        desc = _clean(step.description or action)
        timeout = max(1, min(int(step.timeout or 10), 30))
        needs_element = action not in ("navigate", "wait_url_contains", "assert_url_contains")
        if needs_element and action not in ("assert_text_contains", "assert_text_not_contains") and not step.strategies:
            raise PlanCompileError(f"Step {idx} ({action}) has no locator strategies")
        loc = _locator(step)

        if action == "navigate":
            lines.append(f"        # Step {idx}: open {desc}")
            lines.append(f"        open_path(self.driver, {to_relative_path(step.value, generation_url)!r})")
            navigated = True
            continue

        if not navigated:
            lines.append(f"        open_path(self.driver, {to_relative_path(None, generation_url)!r})")
            navigated = True

        lines.append(f"        # Step {idx}: {action} — {desc}")
        if action == "type":
            lines += [
                f"        ok_{idx} = find_and_type(self.driver, {loc!r}, {_value_expr(step.value)}, clear_first=True, timeout={timeout})",
                f"        assert ok_{idx}, {('Could not type into ' + desc)!r}",
            ]
        elif action == "click":
            lines += [
                f"        ok_{idx} = find_and_click(self.driver, {loc!r}, timeout={timeout})",
                f"        assert ok_{idx}, {('Could not click ' + desc)!r}",
                "        assert_on_target(self.driver)",
            ]
        elif action in ("select_by_value", "select_by_text"):
            method = "select_by_value" if action == "select_by_value" else "select_by_visible_text"
            lines += [
                f"        el_{idx} = find_element(self.driver, {loc!r}, timeout={timeout}, condition='visible')",
                f"        assert el_{idx} is not None, {('Select not found: ' + desc)!r}",
                f"        Select(el_{idx}).{method}({_clean(step.value)!r})",
            ]
        elif action in ("wait_url_contains", "assert_url_contains"):
            frag = _clean(step.value or "/")
            if _ABSOLUTE_URL_RE.search(frag):
                frag = to_relative_path(frag, generation_url)
            lines += [
                f"        WebDriverWait(self.driver, {timeout}).until(EC.url_contains({frag!r}))",
                f"        assert {frag!r} in self.driver.current_url, "
                f"{('Expected URL containing ' + repr(frag) + ', got ')!r} + repr(self.driver.current_url)",
            ]
        elif action in ("wait_visible", "assert_element_present"):
            lines += [
                f"        el_{idx} = find_element(self.driver, {loc!r}, timeout={timeout}, condition='visible')",
                f"        assert el_{idx} is not None, {('Expected element not visible: ' + desc)!r}",
            ]
        elif action in ("assert_text_contains", "assert_text_not_contains"):
            expected = _clean(step.value)
            if not expected:
                raise PlanCompileError(f"Step {idx} ({action}) has no expected text")
            if step.strategies:
                lines += [
                    f"        el_{idx} = find_element(self.driver, {loc!r}, timeout={timeout}, condition='presence')",
                    f"        text_{idx} = (el_{idx}.text if el_{idx} is not None else '') or ''",
                ]
                if action == "assert_text_contains":
                    lines.append(f"        assert el_{idx} is not None, {('Assertion target not found: ' + desc)!r}")
            else:
                lines.append(
                    f"        text_{idx} = WebDriverWait(self.driver, {timeout}).until("
                    "EC.presence_of_element_located((By.TAG_NAME, 'body'))).text or ''"
                )
            op = "in" if action == "assert_text_contains" else "not in"
            msg = f"Expected {expected!r} {'' if op == 'in' else 'NOT '}in text, got "
            lines.append(
                f"        assert {_value_expr(expected)}.lower() {op} text_{idx}.lower(), {msg!r} + repr(text_{idx}[:300])"
            )
        elif action == "assert_value_equals":
            want = _clean(step.value)
            lines += [
                f"        el_{idx} = find_element(self.driver, {loc!r}, timeout={timeout}, condition='visible')",
                f"        assert el_{idx} is not None, {('Input not found: ' + desc)!r}",
                f"        assert (el_{idx}.get_attribute('value') or '') == {_value_expr(want)}, "
                f"{('Expected value ' + repr(want) + ', got ')!r} + repr(el_{idx}.get_attribute('value'))",
            ]
        else:  # pragma: no cover - schema restricts actions
            raise PlanCompileError(f"Unsupported action {action!r}")

    lines.append("        assert_on_target(self.driver)")
    return lines


def build_module(
    *,
    class_name: str,
    docstring_lines: list[str],
    test_body_lines: list[str],
    metadata: dict | None = None,
    markers: list[str] | None = None,
) -> str:
    """Assemble a complete test module around one compiled test method."""
    doc = "\n".join(
        _clean(l).replace("\\", "/").replace('"""', "'''") for l in docstring_lines
    )
    lines = [
        '"""',
        doc,
        '"""',
        "",
        "import os",
        "import sys",
        "",
        "import pytest",
        "from selenium.webdriver.common.by import By",
        "from selenium.webdriver.support import expected_conditions as EC",
        "from selenium.webdriver.support.ui import Select, WebDriverWait",
        "",
        'sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))',
        "from execution.locators import find_element, find_and_click, find_and_type  # noqa: E402",
        "from execution.runtime import open_path, assert_on_target, new_driver, close_driver, unique_value  # noqa: E402",
        "",
    ]
    for key, value in (metadata or {}).items():
        lines.append(f"{safe_identifier(key).upper()} = {value!r}")
    if metadata:
        lines.append("")
    lines.append("")
    for marker in markers or []:
        lines.append(f"@pytest.mark.{safe_identifier(marker)}")
    lines += [
        f"class {class_name}:",
        "    driver = None",
        "",
        "    def setup_method(self):",
        "        self.driver = new_driver(page_load_timeout=20)",
        "",
        "    def teardown_method(self):",
        "        close_driver(self.driver)",
        "",
        *test_body_lines,
        "",
    ]
    return "\n".join(lines)


def class_name_for(title: str, prefix: str = "Test") -> str:
    words = [w for w in re.split(r"[^A-Za-z0-9]+", title or "") if w]
    name = "".join(w[:1].upper() + w[1:].lower() for w in words)[:60] or "Generated"
    if name[0].isdigit():
        name = "T" + name
    return f"{prefix}{name}"


# ── Validation gate ──────────────────────────────────────────────

def _module_root(name: str) -> str:
    return (name or "").split(".")[0]


def validate_generated_code(code: str) -> tuple[bool, list[str]]:
    """
    AST-based safety/quality gate for generated PyTest modules.

    Rejects: syntax errors, imports outside the allow-list, dangerous builtins,
    filesystem/process attributes, implicit waits/sleeps, absolute URLs,
    destructive SQL or secret-looking literals, tests without real assertions,
    and element lookups that bypass the self-healing locator helpers.
    """
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

    module_doc = ast.get_docstring(tree, clean=False)
    test_funcs: list[ast.FunctionDef] = []
    uses_helpers = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _module_root(alias.name) not in _ALLOWED_IMPORT_ROOTS:
                    errors.append(f"Import of '{alias.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if _module_root(mod) not in _ALLOWED_IMPORT_ROOTS:
                errors.append(f"Import from '{mod}' is not allowed")
            elif _module_root(mod) == "execution" and mod not in _ALLOWED_EXECUTION_MODULES:
                errors.append(f"Import from '{mod}' is not allowed")
        elif isinstance(node, ast.Name) and node.id in _FORBIDDEN_NAMES:
            errors.append(f"Use of '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_ATTRS or node.attr.startswith("__"):
                errors.append(f"Attribute '{node.attr}' is not allowed")
            if isinstance(node.value, ast.Name) and node.value.id in ("os", "sys") and node.attr != "path":
                errors.append(f"'{node.value.id}.{node.attr}' is not allowed")
            if node.attr == "sleep":
                errors.append("Sleeps are not allowed; use explicit waits")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value == module_doc:
                continue
            if _ABSOLUTE_URL_RE.search(node.value):
                errors.append(f"Absolute URL literal is not allowed: {node.value[:80]!r}")
            if _DESTRUCTIVE_SQL_RE.search(node.value):
                errors.append("Destructive SQL payload literal is not allowed")
            if _SECRET_RE.search(node.value):
                errors.append("Secret-looking literal is not allowed")
        elif isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            test_funcs.append(node)
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in ("find_element", "find_and_click", "find_and_type", "open_path"):
                uses_helpers = True
            if isinstance(fn, ast.Attribute) and fn.attr in ("find_element", "find_elements") and isinstance(fn.value, ast.Attribute):
                errors.append("Direct driver.find_element bypasses the self-healing locator chain (FR6)")

    if not test_funcs:
        errors.append("No test_* function found")
    for fn in test_funcs:
        asserts = [n for n in ast.walk(fn) if isinstance(n, ast.Assert)]
        if not asserts:
            errors.append(f"{fn.name} has no assertions")
        for a in asserts:
            if isinstance(a.test, ast.Constant):
                errors.append(f"{fn.name} contains a constant assertion (assert {a.test.value!r})")
    if not uses_helpers:
        errors.append("Test does not use the self-healing locator / open_path helpers")

    # de-duplicate while preserving order
    seen: set[str] = set()
    unique = [e for e in errors if not (e in seen or seen.add(e))]
    return (not unique, unique)


def write_test_file(code: str, stem: str) -> tuple[str, str]:
    """Validate and persist a generated module. Returns (relative_path, absolute_path)."""
    ok, errs = validate_generated_code(code)
    if not ok:
        raise PlanCompileError(f"Generated code failed validation: {errs}")
    os.makedirs(settings.GENERATED_TESTS_DIR, exist_ok=True)
    file_name = f"{safe_identifier(stem)}_{uuid.uuid4().hex[:8]}.py"
    abs_path = os.path.join(settings.GENERATED_TESTS_DIR, file_name)
    with open(abs_path, "w", encoding="utf-8") as f:
        f.write(code)
    return f"generated_tests/{file_name}", abs_path
