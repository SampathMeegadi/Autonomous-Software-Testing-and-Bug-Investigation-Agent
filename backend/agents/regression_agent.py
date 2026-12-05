from __future__ import annotations
"""
Regression Agent (PRD §3.1 — FR18)

When a bug is marked fixed, generate a regression test that replays the exact
scenario that originally failed: the stored, validated step plan of the
failing test case is recompiled into a regression module tagged with the bug.

  - same navigation, inputs and assertions as the test that caught the bug,
    so the regression test fails again if the bug returns
  - bug metadata is emitted via repr() (no code injection via titles)
  - the module passes the same AST validation gate as all generated tests
  - the result starts as "pending_approval": it joins the regression suite
    only after a human approves it (PRD §6 human-in-the-loop)
"""

import logging
import re

from execution.codegen import (
    PlanCompileError,
    build_module,
    class_name_for,
    compile_plan,
    plan_selectors,
    safe_identifier,
    write_test_file,
)
from llm.schemas import GeneratedTestPlanLLM

logger = logging.getLogger(__name__)


def _scrub(text: str) -> str:
    """Metadata is informational: drop URL schemes and secrets so it passes the code gate."""
    from llm.redactor import redact_sensitive

    return re.sub(r"\b[a-z][a-z0-9+.-]*://", "", redact_sensitive(text or ""), flags=re.IGNORECASE)


class RegressionGenerationError(Exception):
    """A faithful regression test cannot be produced for this bug."""


class RegressionAgent:
    """Generates regression tests from confirmed bug fixes (FR18)."""

    def run(
        self,
        bug_report: dict,
        investigation: dict,
        execution: dict,
        original_plan: dict | None,
        generation_url: str | None,
        scenario_title: str | None = None,
    ) -> dict:
        bug_id = bug_report.get("id", "unknown")
        bug_title = bug_report.get("title", "Untitled bug")

        if not original_plan:
            raise RegressionGenerationError(
                "The failing test case has no stored step plan, so its scenario cannot be replayed. "
                "Regenerate the test case for this scenario, then mark the bug fixed again."
            )
        if not generation_url:
            raise RegressionGenerationError("The original target URL of the failing test is unknown.")

        try:
            plan = GeneratedTestPlanLLM.model_validate(original_plan)
            body = compile_plan(plan, generation_url, f"regression_{safe_identifier(bug_title, max_len=40)}")
        except (PlanCompileError, ValueError) as exc:
            raise RegressionGenerationError(f"Original plan could not be recompiled: {exc}") from exc

        title = f"Regression: {bug_title}"
        code = build_module(
            class_name=class_name_for(bug_title, prefix="TestRegression"),
            docstring_lines=[
                "Regression test auto-generated from a fixed bug (FR18).",
                f"Bug: {bug_title}",
                f"Original scenario: {scenario_title or 'n/a'}",
                f"Failure category: {investigation.get('failure_category') or 'n/a'}",
                "Replays the exact steps and assertions of the test that caught the bug.",
                "If this test fails, the bug has likely regressed.",
            ],
            test_body_lines=body,
            metadata={
                "bug_id": str(bug_id),
                "bug_title": _scrub(bug_title),
                "bug_severity": str(bug_report.get("severity", "medium")),
                "original_error": _scrub((execution.get("error_message") or "")[:300]),
            },
            markers=["regression"],
        )
        rel_path, _ = write_test_file(code, f"regression_{safe_identifier(bug_title, max_len=40)}")
        logger.info(f"Regression test generated for bug {bug_id}: {rel_path}")

        return {
            "title": title[:480],
            "test_code": code,
            "file_path": rel_path,
            "framework": "playwright",
            "selectors": plan_selectors(plan),
            "bug_report_id": bug_id,
            "suggested_owner": bug_report.get("suggested_owner"),
            "owner_source": bug_report.get("owner_source") or "bug_report",
        }
