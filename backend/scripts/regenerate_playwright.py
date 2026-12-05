"""
One-off migration: rebuild every Selenium-generated test as a Playwright test.

Generated tests are compiled from a stored step plan (`TestCase.plan`), so each
test is recompiled from that plan with the Playwright code generator. The new
module keeps the old file's class name, test name, docstring, metadata
constants and markers. Regression tests take their plan from the test case
whose failure produced the bug (RegressionTest → BugReport → Investigation →
Execution → TestCase).

Also deletes orphan .py files in generated_tests/ that no row points to
(left behind by test-suite runs and earlier generations).

Usage (from backend/):
    venv\\Scripts\\python.exe scripts\\regenerate_playwright.py            # dry run: report only
    venv\\Scripts\\python.exe scripts\\regenerate_playwright.py --apply    # back up DB, rewrite, delete

Idempotent: rows already on framework "playwright" are skipped.
"""

from __future__ import annotations

import argparse
import ast
import os
import shutil
import sys
from datetime import datetime

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)
os.chdir(BACKEND_DIR)  # DATABASE_URL may be relative to backend/

from config.settings import settings  # noqa: E402
from db.models import BugReport, Execution, Investigation, RegressionTest, TestCase  # noqa: E402
from db.session import SessionLocal  # noqa: E402
from execution.codegen import (  # noqa: E402
    PlanCompileError, build_module, compile_plan, plan_selectors, validate_generated_code, write_test_file,
)
from llm.schemas import GeneratedTestPlanLLM  # noqa: E402

TARGET = "playwright"


class Skip(Exception):
    """This row cannot be recompiled automatically."""


def _abs(rel_path: str) -> str:
    return os.path.join(BACKEND_DIR, rel_path) if not os.path.isabs(rel_path) else rel_path


def _old_module_shape(code: str) -> dict:
    """Class name, test name, docstring lines, metadata constants and markers of the old module."""
    tree = ast.parse(code)
    doc = ast.get_docstring(tree, clean=False) or ""
    metadata: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.isupper() and isinstance(node.value, ast.Constant):
                metadata[name.lower()] = node.value.value
    cls = next((n for n in tree.body if isinstance(n, ast.ClassDef)), None)
    if cls is None:
        raise Skip("old module has no test class")
    markers = []
    for dec in cls.decorator_list:
        # @pytest.mark.<name>
        if isinstance(dec, ast.Attribute) and isinstance(dec.value, ast.Attribute) and dec.value.attr == "mark":
            markers.append(dec.attr)
    test_fn = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")), None)
    if test_fn is None:
        raise Skip("old module has no test_* method")
    return {
        "class_name": cls.name,
        "test_name": test_fn.name[len("test_"):],
        "docstring_lines": [l.replace("Selenium", "Playwright") for l in doc.strip("\n").split("\n")],
        "metadata": metadata,
        "markers": markers,
    }


def _recompile(old_code: str, plan_data: dict, generation_url: str, stem: str, apply: bool) -> dict:
    if not plan_data:
        raise Skip("no stored step plan")
    if not generation_url:
        raise Skip("no generation URL")
    shape = _old_module_shape(old_code)
    try:
        plan = GeneratedTestPlanLLM.model_validate(plan_data)
        body = compile_plan(plan, generation_url, shape["test_name"])
    except (PlanCompileError, ValueError) as exc:
        raise Skip(f"plan no longer compiles: {exc}") from exc
    code = build_module(
        class_name=shape["class_name"],
        docstring_lines=shape["docstring_lines"],
        test_body_lines=body,
        metadata=shape["metadata"] or None,
        markers=shape["markers"] or None,
    )
    ok, errors = validate_generated_code(code)
    if not ok:
        raise Skip(f"recompiled code failed the safety gate: {errors}")
    rel_path = None
    if apply:
        rel_path, _ = write_test_file(code, stem)
    return {"code": code, "file_path": rel_path, "selectors": plan_selectors(plan)}


def _old_code(row) -> str:
    if row.file_path and os.path.exists(_abs(row.file_path)):
        with open(_abs(row.file_path), "r", encoding="utf-8") as f:
            return f.read()
    return row.test_code or ""


def _regression_source(db, rt: RegressionTest) -> TestCase | None:
    bug = db.query(BugReport).filter(BugReport.id == rt.bug_report_id).first()
    inv = db.query(Investigation).filter(Investigation.id == bug.investigation_id).first() if bug else None
    ex = db.query(Execution).filter(Execution.id == inv.execution_id).first() if inv else None
    return db.query(TestCase).filter(TestCase.id == ex.test_case_id).first() if ex else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write changes (default is a dry run)")
    args = parser.parse_args()
    apply = args.apply

    db = SessionLocal()
    done, skipped, old_files = [], [], []

    if apply and settings.DATABASE_URL.startswith("sqlite:///"):
        db_path = settings.DATABASE_URL[len("sqlite:///"):]
        db_path = db_path if os.path.isabs(db_path) else os.path.join(BACKEND_DIR, db_path)
        backup = f"{db_path}.bak-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        shutil.copyfile(db_path, backup)
        print(f"Database backed up to {backup}")

    def handle(row, kind: str, plan, url, stem):
        try:
            out = _recompile(_old_code(row), plan, url, stem, apply)
        except Skip as exc:
            skipped.append((kind, row.id, row.title, str(exc)))
            if apply and kind == "test_case":
                row.status = "needs_regeneration"
            return
        if apply:
            if row.file_path:
                old_files.append(_abs(row.file_path))
            row.test_code, row.file_path, row.selectors, row.framework = out["code"], out["file_path"], out["selectors"], TARGET
        done.append((kind, row.id, row.title))

    for tc in db.query(TestCase).filter(TestCase.framework != TARGET).all():
        stem = os.path.splitext(os.path.basename(tc.file_path or ""))[0].rsplit("_", 1)[0] or "test_generated"
        handle(tc, "test_case", tc.plan, tc.generation_url, stem)

    for rt in db.query(RegressionTest).filter(RegressionTest.framework != TARGET).all():
        src = _regression_source(db, rt)
        stem = os.path.splitext(os.path.basename(rt.file_path or ""))[0].rsplit("_", 1)[0] or "regression"
        handle(rt, "regression", src.plan if src else None, src.generation_url if src else None, stem)

    if apply:
        db.commit()
        for path in old_files:
            if os.path.exists(path):
                os.remove(path)

    # Orphans: files no row points to (computed after the rewrite)
    referenced = {
        os.path.basename(r.file_path)
        for r in db.query(TestCase).all() + db.query(RegressionTest).all()
        if r.file_path
    }
    gen_dir = settings.GENERATED_TESTS_DIR
    orphans = sorted(
        f for f in os.listdir(gen_dir)
        if f.endswith(".py") and f not in referenced and f not in {os.path.basename(p) for p in old_files}
    ) if os.path.isdir(gen_dir) else []
    if apply:
        for f in orphans:
            os.remove(os.path.join(gen_dir, f))
    db.close()

    mode = "APPLIED" if apply else "DRY RUN (nothing changed; pass --apply)"
    print(f"\n{mode}")
    print(f"  recompiled to Playwright : {len(done)}")
    print(f"  need LLM regeneration    : {len(skipped)}")
    for kind, rid, title, reason in skipped:
        print(f"    - [{kind}] {title} ({rid}): {reason}")
    print(f"  old Selenium files removed: {len(old_files)}" if apply else f"  old Selenium files to remove: {len(done)}")
    print(f"  orphan files {'removed' if apply else 'to remove'}: {len(orphans)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
