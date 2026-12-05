from __future__ import annotations
"""
Test Generation Agent (PRD §3.1 — FR4, FR5, FR6, FR19)

Generates Playwright + PyTest automation for an approved scenario:

  1. FR5  — inspect the live DOM of the target page (headless browser)
  2. FR19 — retrieve knowledge-base context scoped to the target origin
  3. LLM  — produce a structured step plan grounded in the DOM + knowledge
  4. compile the plan deterministically (execution.codegen) with self-healing
     locators (FR6), no absolute URLs, and origin checks (FR8)
  5. validate with the AST gate; on failure, give the LLM one repair round
     with the exact compile/validation errors

No site-specific templates and no "generic" fallback test: when no valid plan
can be produced the agent raises TestGenerationError (or LLMRouterError when no
provider is reachable) and the scenario is reported as not automated.
"""

import json
import logging

from execution.codegen import (
    PlanCompileError,
    build_module,
    class_name_for,
    compile_plan,
    plan_selectors,
    safe_identifier,
    validate_generated_code,
    write_test_file,
)
from llm.router import get_llm_router
from llm.schemas import GeneratedTestPlanLLM
from rag.retrieval import format_for_prompt, retrieve

logger = logging.getLogger(__name__)


class TestGenerationError(Exception):
    """The agent could not produce a valid, safe test for the scenario."""

    __test__ = False


def inspect_dom(target_url: str, max_elements: int = 80) -> dict:
    """
    FR5: Fetch the real DOM of the target page and extract interactive elements.
    Waits for the page load event (no fixed sleeps), captures
    rich locator attributes (id, name, data-test, data-testid, data-cy, aria-label,
    labels, select options), and prioritizes form controls within `max_elements`.
    """
    from execution.browser import close_browser_session, create_browser_session
    from execution.runtime import goto

    session = None
    try:
        session = create_browser_session(page_load_timeout=15)
        # Network failures (DNS/connection) raise ConnectionError(ERR_*) — never treat an error page as the app's DOM
        try:
            goto(session, target_url)
        except ConnectionError as exc:
            raise RuntimeError(f"Target page could not be loaded ({str(exc).split(':', 1)[0]}): {target_url}") from None
        page = session.page
        try:
            page.wait_for_load_state("load", timeout=10000)
        except Exception:
            # Proceed with whatever interactive DOM is available
            pass

        js_script = """
        (maxElementsArg) => {
        const maxElements = maxElementsArg || 80;
        const primarySel = 'input, select, textarea, button, [role="button"], [type="submit"]';
        const secondarySel = 'a[href], [data-test], [data-testid], [data-cy]';
        const seen = new Set();
        const collected = [];

        function getLabelText(el) {
            if (el.id) {
                const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                if (lbl && lbl.textContent.trim()) return lbl.textContent.trim().substring(0, 60);
            }
            const parentLabel = el.closest('label');
            if (parentLabel && parentLabel.textContent.trim()) {
                return parentLabel.textContent.trim().substring(0, 60);
            }
            return null;
        }

        function pushEl(el) {
            if (seen.has(el) || collected.length >= maxElements) return;
            seen.add(el);
            const rect = el.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0) return;

            const tag = el.tagName.toLowerCase();
            let options = null;
            if (tag === 'select') {
                options = Array.from(el.options).slice(0, 15).map(o => ({
                    value: o.value,
                    text: (o.textContent || '').trim().substring(0, 60),
                }));
            }
            collected.push({
                tag: tag,
                id: el.id || null,
                name: el.getAttribute('name') || null,
                type: el.getAttribute('type') || null,
                role: el.getAttribute('role') || null,
                className: typeof el.className === 'string' ? el.className : null,
                text: (el.textContent || '').trim().substring(0, 100) || null,
                label: getLabelText(el),
                placeholder: el.getAttribute('placeholder') || null,
                ariaLabel: el.getAttribute('aria-label') || null,
                dataTest: el.getAttribute('data-test') || null,
                dataTestId: el.getAttribute('data-testid') || null,
                dataCy: el.getAttribute('data-cy') || null,
                href: el.getAttribute('href') || null,
                value: el.getAttribute('value') || null,
                options: options,
                // HTML rules the BROWSER enforces before submitting (native tooltip, no server round trip)
                required: el.required ? true : null,
                minlength: el.getAttribute('minlength') || null,
                maxlength: el.getAttribute('maxlength') || null,
                min: el.getAttribute('min') || null,
                max: el.getAttribute('max') || null,
                pattern: el.getAttribute('pattern') || null,
                formNoValidate: (el.form && el.form.noValidate) ? true : null,
            });
        }

        document.querySelectorAll(primarySel).forEach(pushEl);
        document.querySelectorAll(secondarySel).forEach(pushEl);

        const headings = Array.from(document.querySelectorAll('h1, h2, h3'))
            .map(h => (h.textContent || '').trim())
            .filter(Boolean)
            .slice(0, 10);

        return { elements: collected, headings: headings };
        }
        """
        payload = page.evaluate(js_script, max_elements) or {}
        dom_elements = payload.get("elements", [])
        headings = payload.get("headings", [])
        page_title = page.title()
        page_url = page.url

        logger.info(
            f"DOM inspection found {len(dom_elements)} interactive elements on {page_url}"
        )
        return {
            "url": page_url,
            "title": page_title,
            "headings": headings,
            "elements": dom_elements,
            "status": "ok",
        }
    except Exception as e:
        logger.error(f"DOM inspection failed: {e}")
        return {
            "url": target_url,
            "title": "",
            "headings": [],
            "elements": [],
            "status": "unreachable",
            "error": str(e),
        }
    finally:
        close_browser_session(session)




_PLAN_PROMPT = """You are a senior QA automation engineer. Produce a deterministic browser (Playwright) test plan as JSON.

TARGET PAGE (where the test starts): {target_url}
PAGE TITLE: {title}
PAGE HEADINGS: {headings}

LIVE INTERACTIVE DOM ELEMENTS (inspected just now — use these for locators):
{elements}

PROJECT KNOWLEDGE BASE (for this application only):
{knowledge}

APPROVED SCENARIO:
- Title: {s_title}
- Category: {s_category}
- Description: {s_description}
- Preconditions: {s_preconditions}
- Steps: {s_steps}

RULES:
1. Output {{"steps": [...], "final_assertion_note": "..."}}. Each step: action, description, strategies, value, timeout.
2. Allowed actions: navigate, type, click, select_by_value, select_by_text, wait_url_contains, wait_visible,
   assert_text_contains, assert_text_not_contains, assert_url_contains, assert_element_present, assert_value_equals,
   assert_field_invalid.
3. navigate.value must be a PATH on the same site (e.g. "/login"), never a full URL and never another domain.
4. Every element step needs 1-3 strategies {{"by": "id|name|css|xpath|link_text|tag", "value": "..."}},
   taken from the live DOM elements or the knowledge base. Prefer id, name, data-test attributes.
5. Use only test data stated in the scenario or knowledge base (accounts, messages, limits), written out
   literally — never template placeholders such as {{{{username}}}} or <password>. Do not invent
   credentials or expected messages. For security scenarios use benign payloads like "' OR '1'='1" or
   "<script>alert(1)</script>" — never destructive SQL.
6. The plan MUST verify the scenario's expected outcome with at least one assert_* step. Assertions on
   messages should target the element that shows the message.
7. Elements on pages reached after navigation/clicks are not in the DOM list; use selectors from the
   knowledge base for them, or robust text-based xpath.
8. When the test must create data that has to be new on every run (e.g. a username to register),
   put the literal token {{{{unique}}}} in the value (e.g. "newuser_{{{{unique}}}}"); it is replaced by a random
   suffix at runtime, identically in later steps/assertions that use the same token.
9. Browser-side validation: a DOM element with type "email"/"url"/"number", required, minlength, maxlength,
   min, max or pattern (and no formNoValidate on its form) is checked by the BROWSER when the form is
   submitted. If the scenario's invalid input breaks such a rule (e.g. "invalid-email" in a type="email"
   field, an empty required field, a number above max), the form is NOT sent and no app error message
   appears. After the submit click, verify with assert_field_invalid on that field (strategies of the field,
   no value) and optionally assert_url_contains for the same page. Do not wait for an app error message.
   Note: maxlength stops typing past the limit instead, so check that case with assert_value_equals.
{repair}
Return ONLY the JSON object."""


def _compact_dom(dom_info: dict, limit: int = 45) -> str:
    elements = [
        {k: v for k, v in el.items() if v not in (None, "", [])}
        for el in (dom_info.get("elements") or [])[:limit]
    ]
    return json.dumps(elements, indent=1)


class TestGenerationAgent:
    """Generates executable Playwright + PyTest automation from approved scenarios."""

    __test__ = False

    def inspect_dom(self, target_url: str) -> dict:
        logger.info(f"Inspecting DOM at {target_url} for selector grounding")
        return inspect_dom(target_url)

    def _plan(self, scenario: dict, dom_info: dict, target_url: str, knowledge: str, repair: str = ""):
        prompt = _PLAN_PROMPT.format(
            target_url=target_url,
            title=dom_info.get("title", ""),
            headings=json.dumps(dom_info.get("headings", [])),
            elements=_compact_dom(dom_info),
            knowledge=knowledge or "(none)",
            s_title=scenario.get("title", ""),
            s_category=scenario.get("category", "functional"),
            s_description=scenario.get("description", ""),
            s_preconditions=json.dumps(scenario.get("preconditions", [])),
            s_steps=json.dumps(scenario.get("steps", []), indent=1),
            repair=repair,
        )
        return get_llm_router().complete_json(
            role="test_generation",
            prompt=prompt,
            response_model=GeneratedTestPlanLLM,
            temperature=0.1,
            max_tokens=2500,
        )

    def run(
        self,
        scenario: dict,
        target_url: str,
        rag_context: dict | None = None,
        dom_info: dict | None = None,
    ) -> dict:
        """
        Generate, validate and persist test code for one approved scenario.

        Returns {test_code, file_path, selectors, framework, generation_source, plan, llm_meta, dom_status}.
        Raises TestGenerationError / LLMRouterError when no valid test can be produced.
        """
        if dom_info is None:
            dom_info = self.inspect_dom(target_url)
        if dom_info.get("status") != "ok":
            raise TestGenerationError(
                f"Could not inspect the target page for DOM-grounded selectors (FR5): {dom_info.get('error', 'unreachable')}"
            )

        if rag_context is None:
            steps_text = " ".join(
                f"{s.get('action', '')} {s.get('expected', '')}" if isinstance(s, dict) else str(s)
                for s in scenario.get("steps") or []
            )
            query = " ".join(filter(None, [
                scenario.get("title"), scenario.get("description"),
                " ".join(scenario.get("preconditions") or []), steps_text, "test accounts test data",
            ]))
            rag_context = retrieve(query, target_url=target_url, top_k=8)
        knowledge = format_for_prompt(rag_context.get("chunks", []))

        title = scenario.get("title") or "Untitled scenario"
        test_name = safe_identifier(title)
        errors: list[str] = []
        repair = ""
        for attempt in range(2):
            plan, meta = self._plan(scenario, dom_info, target_url, knowledge, repair)
            try:
                body = compile_plan(plan, target_url, test_name)
                code = build_module(
                    class_name=class_name_for(title),
                    docstring_lines=[
                        f"Auto-generated Playwright + PyTest test: {title}",
                        f"Category: {scenario.get('category', 'functional')}",
                        "Generated by the Test Generation Agent from a DOM-grounded LLM plan (FR4-FR6).",
                        "Runs against TARGET_ORIGIN supplied by the Execution Engine (FR8).",
                    ],
                    test_body_lines=body,
                )
                ok, gate_errors = validate_generated_code(code)
                if not ok:
                    raise PlanCompileError("; ".join(gate_errors))
            except PlanCompileError as exc:
                errors.append(str(exc))
                logger.warning(f"Plan for '{title}' rejected (attempt {attempt + 1}): {exc}")
                repair = (
                    "\nYOUR PREVIOUS PLAN WAS REJECTED: " + str(exc)[:800] +
                    "\nFix these problems and return a corrected plan.\n"
                )
                continue

            rel_path, _ = write_test_file(code, f"test_{test_name}")
            return {
                "test_code": code,
                "file_path": rel_path,
                "selectors": plan_selectors(plan),
                "framework": "playwright",
                "generation_source": "llm",
                "plan": plan.model_dump(),
                "llm_meta": meta,
                "dom_status": dom_info.get("status"),
            }

        raise TestGenerationError(f"No valid test plan after repair: {errors[-1] if errors else 'unknown error'}")
