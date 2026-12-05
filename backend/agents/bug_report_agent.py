from __future__ import annotations
"""
Bug Report Agent (PRD §3.1 — FR15, FR16, FR17)

Drafts a structured bug report from an investigation and its execution.

FR15: title, severity, environment, steps to reproduce (from the approved
      scenario), expected/actual behaviour, root cause, evidence, owner.
FR16: the suggested owner comes ONLY from OWNERS.yaml rules, matched against
      the failing page's URL path, the failure category, and whole-word
      keywords in the evidence. No match → "Unassigned"; never a guess.
FR17: reports are always created as drafts; filing requires human approval.
"""

import fnmatch
import logging
import os
import re
from urllib.parse import urlparse

import yaml

from config.settings import settings
from rag.retrieval import origin_of

logger = logging.getLogger(__name__)

CATEGORY_LABELS = {
    "backend_error": "Server error",
    "connection_error": "Environment unreachable",
    "ssl_error": "TLS/certificate error",
    "auth_failure": "Authorization rejected",
    "page_not_found": "Page not found",
    "javascript_error": "Frontend JavaScript error",
    "navigation_left_target": "Unexpected redirect off-site",
    "timeout": "Timeout",
    "selector_flaky": "Flaky element interaction",
    "selector_failure": "UI element missing",
    "assertion_failure": "Unexpected behaviour",
}
_CATEGORY_SEVERITY = {
    "backend_error": "critical",
    "connection_error": "critical",
    "ssl_error": "high",
    "auth_failure": "high",
    "page_not_found": "high",
    "javascript_error": "high",
    "navigation_left_target": "high",
    "selector_failure": "medium",
    "timeout": "medium",
    "selector_flaky": "low",
}
_SEVERITY_ORDER = ["low", "medium", "high", "critical"]


class BugReportAgent:
    """Drafts structured bug reports from investigation findings."""

    def __init__(self):
        self._owners_cache: dict | None = None
        self._owners_mtime: float | None = None

    def run(
        self,
        investigation: dict,
        execution: dict,
        requirement_text: str | None = None,
        scenario: dict | None = None,
    ) -> dict:
        scenario = scenario or {}
        category = investigation.get("failure_category") or "unclassified"
        severity = self._infer_severity(category, scenario.get("priority"))
        owner = self.resolve_owner(
            failure_category=category,
            page_url=execution.get("page_url") or execution.get("target_url"),
            text=" ".join(filter(None, [
                investigation.get("root_cause"), execution.get("error_message"), scenario.get("title"),
            ])),
        )

        evidence = [{"type": "log_line", "content": c} for c in investigation.get("evidence_citations", [])]
        for n in (execution.get("network_log") or [])[:5]:
            evidence.append({"type": "network", "content": n})
        for c in (execution.get("console_logs") or [])[:5]:
            evidence.append({"type": "console", "content": c})
        if execution.get("screenshot_path"):
            evidence.append({"type": "screenshot", "path": execution["screenshot_path"]})

        expected, actual = self._expected_actual(scenario, investigation, execution)
        label = CATEGORY_LABELS.get(category, "Test failure")
        title = f"[{label}] {scenario.get('title') or self._path(execution.get('target_url')) or 'automated test'}"

        return {
            "title": title[:480],
            "severity": severity,
            "environment": self._environment(execution),
            "steps_to_reproduce": self._steps(scenario, execution),
            "expected_behavior": expected,
            "actual_behavior": actual,
            "root_cause": investigation.get("root_cause"),
            "evidence": evidence,
            "suggested_owner": owner["display"],
            "owner_source": owner["source"],
            "status": "draft",  # FR17
        }

    # ── Fields ───────────────────────────────────────────────────

    @staticmethod
    def _infer_severity(category: str, scenario_priority: str | None) -> str:
        """Category sets a floor; the scenario's business priority can raise it."""
        sev = _CATEGORY_SEVERITY.get(category, "medium")
        if category in ("assertion_failure", "unclassified", "llm_classified") and scenario_priority in _SEVERITY_ORDER:
            sev = scenario_priority
        elif scenario_priority in _SEVERITY_ORDER and category not in ("selector_flaky", "selector_failure", "timeout"):
            sev = max(sev, scenario_priority, key=_SEVERITY_ORDER.index)
        return sev

    @staticmethod
    def _path(url: str | None) -> str:
        return (urlparse(url).path or "/") if url else ""

    @staticmethod
    def _environment(execution: dict) -> str:
        parts = [f"Target: {origin_of(execution.get('target_url')) or execution.get('target_url') or 'unknown'}"]
        if execution.get("page_url"):
            parts.append(f"Page at failure: {execution['page_url']}")
        parts.append("Browser: headless " + (getattr(settings, "BROWSER_ENGINE", "chromium") or "chromium").title() + " via Playwright")
        return " | ".join(parts)

    @staticmethod
    def _steps(scenario: dict, execution: dict) -> list[dict]:
        steps = []
        for i, s in enumerate(scenario.get("steps") or [], start=1):
            if isinstance(s, dict):
                steps.append({"order": s.get("order", i), "action": s.get("action", ""), "expected": s.get("expected", "")})
            else:
                steps.append({"order": i, "action": str(s), "expected": ""})
        if not steps:
            steps.append({"order": 1, "action": f"Run the automated test against {execution.get('target_url', 'the target')}",
                          "expected": "Test passes"})
        return steps

    @staticmethod
    def _expected_actual(scenario: dict, investigation: dict, execution: dict) -> tuple[str, str]:
        step_expectations = [s.get("expected") for s in (scenario.get("steps") or []) if isinstance(s, dict) and s.get("expected")]
        expected = step_expectations[-1] if step_expectations else (scenario.get("description") or "The scenario passes.")
        error = (execution.get("error_message") or "").strip()
        first_error = next((l.strip() for l in error.splitlines() if l.strip().startswith("E ")), "") or error[:300]
        actual = first_error.lstrip("E").strip() or investigation.get("root_cause") or "The test failed."
        return expected, actual

    # ── Ownership (FR16) ─────────────────────────────────────────

    def resolve_owner(self, failure_category: str, page_url: str | None, text: str) -> dict:
        """
        Match OWNERS.yaml `teams` rules in order of specificity:
          1. URL path globs (`paths`) against the failing page path, for matching `origins`
          2. failure `categories`
          3. whole-word `keywords` in root cause / error / scenario title
        """
        owners = self._load_owners()
        teams = owners.get("teams") or []
        if not teams:
            return {"display": "Unassigned (OWNERS.yaml has no team rules)", "source": "none"}

        origin = origin_of(page_url)
        path = self._path(page_url)
        text_l = (text or "").lower()

        def origin_ok(team: dict) -> bool:
            allowed = team.get("origins") or ["*"]
            return "*" in allowed or (origin is not None and origin in [origin_of(o) for o in allowed])

        def display(team: dict, why: str) -> dict:
            contact = team.get("contact")
            return {"display": f"{team.get('team', 'Unnamed team')}" + (f" ({contact})" if contact else ""),
                    "source": f"OWNERS.yaml:{why}"}

        candidates = [t for t in teams if origin_ok(t)]
        if path:
            best, best_len = None, -1
            for t in candidates:
                for pattern in t.get("paths") or []:
                    if fnmatch.fnmatch(path, pattern) or path == pattern.rstrip("*") or path.startswith(pattern.rstrip("*") + "/"):
                        if len(pattern) > best_len:
                            best, best_len = t, len(pattern)
            if best:
                return display(best, "path")
        for t in candidates:
            if failure_category in (t.get("categories") or []):
                return display(t, "category")
        for t in candidates:
            for kw in t.get("keywords") or []:
                if re.search(r"(?<!\w)" + re.escape(kw.lower()) + r"(?!\w)", text_l):
                    return display(t, "keyword")
        return {"display": "Unassigned (no OWNERS.yaml rule matched)", "source": "none"}

    def _load_owners(self) -> dict:
        path = settings.OWNERS_FILE
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            logger.warning(f"OWNERS.yaml not found at {path}")
            return {}
        if self._owners_cache is not None and self._owners_mtime == mtime:
            return self._owners_cache
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if not isinstance(data, dict):
                raise ValueError("top level must be a mapping with a 'teams' list")
            teams = data.get("teams") or []
            if not isinstance(teams, list):
                raise ValueError("'teams' must be a list")
            data["teams"] = [t for t in teams if isinstance(t, dict)]
            self._owners_cache = data
        except Exception as e:
            logger.error(f"Invalid OWNERS.yaml ignored: {e}")
            self._owners_cache = {}
        self._owners_mtime = mtime
        return self._owners_cache
