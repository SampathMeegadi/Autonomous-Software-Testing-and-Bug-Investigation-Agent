"""
Deterministic fake LLM for the default (offline) test suite.

Installed on the LLM router via `set_test_responder`, it answers every role with
schema-valid JSON derived from the actual prompt — it reads the requirement,
the retrieved knowledge-base source names, the live DOM element list and the
failure evidence — so agents are exercised end to end without network calls.

Tests can script exact responses per role:

    fake.script("test_generation", {...plan...})          # one-shot
    fake.script("requirement", lambda prompt: {...})       # computed
    fake.fail("investigation")                             # simulate outage

Real-provider behaviour is covered by the `live` suite (pytest -m live).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from typing import Any, Callable


class FakeLLM:
    def __init__(self):
        self.calls: list[dict] = []
        self._scripted: dict[str, deque] = defaultdict(deque)
        self._failing: set[str] = set()

    # ── test controls ────────────────────────────────────────────
    def script(self, role: str, response: dict | Callable[[str], Any]) -> None:
        self._scripted[role].append(response)

    def fail(self, role: str) -> None:
        self._failing.add(role)

    def reset(self) -> None:
        self.calls.clear()
        self._scripted.clear()
        self._failing.clear()

    def calls_for(self, role: str) -> list[dict]:
        return [c for c in self.calls if c["role"] == role]

    # ── responder protocol ───────────────────────────────────────
    def __call__(self, role: str, messages: list[dict], schema_name: str):
        prompt = messages[-1]["content"]
        self.calls.append({"role": role, "schema": schema_name, "prompt": prompt})
        if role in self._failing:
            raise RuntimeError(f"fake LLM outage for role '{role}'")
        if self._scripted[role]:
            item = self._scripted[role].popleft()
            return item(prompt) if callable(item) else item
        return getattr(self, f"_default_{role}")(prompt)

    # ── default behaviours ───────────────────────────────────────
    @staticmethod
    def _sources(prompt: str) -> list[str]:
        return sorted(set(re.findall(r"--- source: ([^\s(]+)", prompt)))

    def _default_requirement(self, prompt: str) -> dict:
        m = re.search(r"REQUIREMENT:\n(.*?)\n\nPROJECT KNOWLEDGE", prompt, re.DOTALL)
        requirement = (m.group(1).strip() if m else "the feature").splitlines()[0][:80]
        if "[[AMBIGUOUS]]" in prompt and "already answered" not in prompt:
            return {"ambiguities": [{"question": "What exact limit applies?", "context": "No limit is specified."}],
                    "scenarios": []}
        sources = self._sources(prompt)[:2]
        scenarios = []
        for category, priority, verb in (
            ("functional", "critical", "succeeds with valid input"),
            ("negative", "high", "rejects invalid input"),
            ("boundary", "medium", "handles limit values"),
            ("security", "high", "resists injection payloads"),
        ):
            scenarios.append({
                "title": f"{requirement} — {verb}",
                "category": category,
                "description": f"{category} coverage for: {requirement}",
                "preconditions": ["Application is reachable"],
                "steps": [
                    {"order": 1, "action": "Open the page under test", "expected": "Page is displayed"},
                    {"order": 2, "action": f"Exercise the behaviour ({category})", "expected": f"Behaviour {verb}"},
                ],
                "priority": priority,
                "sources": sources + ["not_a_retrieved_doc.md"],
            })
        return {"ambiguities": [], "scenarios": scenarios}

    @staticmethod
    def _dom_elements(prompt: str) -> list[dict]:
        m = re.search(r"LIVE INTERACTIVE DOM ELEMENTS.*?:\n(\[.*?\])\n\nPROJECT KNOWLEDGE", prompt, re.DOTALL)
        try:
            return json.loads(m.group(1)) if m else []
        except ValueError:
            return []

    @staticmethod
    def _strategies(el: dict) -> list[dict]:
        out = []
        if el.get("id"):
            out.append({"by": "id", "value": el["id"]})
        if el.get("name"):
            out.append({"by": "name", "value": el["name"]})
        if el.get("dataTest"):
            out.append({"by": "css", "value": f"[data-test='{el['dataTest']}']"})
        return out or [{"by": "tag", "value": el.get("tag", "body")}]

    def _default_test_generation(self, prompt: str) -> dict:
        m = re.search(r"TARGET PAGE \(where the test starts\): (\S+)", prompt)
        from urllib.parse import urlparse
        path = urlparse(m.group(1)).path if m else "/"
        elements = self._dom_elements(prompt)
        steps: list[dict] = [{"action": "navigate", "description": "start page", "value": path or "/", "strategies": []}]
        inputs = [e for e in elements if e.get("tag") in ("input", "textarea")
                  and (e.get("type") or "text") not in ("hidden", "submit", "button", "checkbox")]
        for el in inputs[:2]:
            steps.append({"action": "assert_element_present", "description": f"field {el.get('id') or el.get('name')}",
                          "strategies": self._strategies(el)})
        steps.append({"action": "assert_element_present", "description": "page body",
                      "strategies": [{"by": "tag", "value": "body"}]})
        return {"steps": steps, "final_assertion_note": "page structure present"}

    def _default_investigation(self, prompt: str) -> dict:
        m = re.search(r"## Error\n(.*?)\n\n", prompt, re.DOTALL)
        first = (m.group(1).strip().splitlines() or ["unknown"])[0] if m else "unknown"
        return {
            "root_cause": f"Unclassified failure: {first[:120]}",
            "confidence_score": 60,
            "evidence_citations": [first, "this line was never in the evidence"],
            "failure_category": "unclassified",
            "suggested_action": "Review manually.",
        }
