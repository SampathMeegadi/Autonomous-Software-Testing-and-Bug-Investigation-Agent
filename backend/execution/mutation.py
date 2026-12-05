from __future__ import annotations
"""
Automated mutation testing (PRD §8.2 — "Mutation testing score").

Measures whether the generated test suite is meaningful: real bugs are injected
into the bundled target application (target_app/app.py) and the suite must catch
them.

  1. Mutants are generated automatically from the app's AST with classic
     operators — no hand-written bug list:
       ROR  relational operator replacement   (==↔!=, <↔<=, >↔>=, in↔not in)
       LCR  logical connector replacement     (and↔or)
       CRP  constant replacement in comparisons (n → n+1, n → n-1)
       UOD  unary operator deletion           (not x → x)
     Functions whose `def` line carries `# no-mutate` (HTML/session plumbing)
     are excluded.
  2. Baseline: the unmutated app is started and every generated test that
     targets it is run; only tests that pass on the baseline are used.
  3. For each mutant a fresh app process is started from a mutated copy, and the
     suite is run until one test fails (killed) or all pass (survived).

The app is launched by this module on 127.0.0.1, so the allow-list check is not
involved: tests receive TARGET_ORIGIN for that private instance.
"""

import ast
import copy
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from config.settings import settings

logger = logging.getLogger(__name__)

APP_FILE = "app.py"
_ROR = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE, ast.LtE: ast.Lt,
    ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
}
_OP_SYMBOL = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
              ast.In: "in", ast.NotIn: "not in", ast.And: "and", ast.Or: "or"}


@dataclass
class Mutant:
    id: str
    operator: str
    line: int
    description: str
    source: str


def _excluded_lines(tree: ast.Module, lines: list[str]) -> set[int]:
    excluded: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            def_line = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
            if "# no-mutate" in def_line:
                excluded.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return excluded


def _function_nodes(tree: ast.Module, excluded: set[int]):
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.lineno not in excluded:
            for node in ast.walk(fn):
                if getattr(node, "lineno", None) and node.lineno not in excluded:
                    yield node


def _candidates(tree: ast.Module, excluded: set[int]) -> list[tuple]:
    """List of (operator, path-key, line, description) mutation sites, in source order."""
    sites = []
    seen = set()
    for node in _function_nodes(tree, excluded):
        key = (type(node).__name__, node.lineno, node.col_offset)
        if key in seen:
            continue
        seen.add(key)
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in _ROR:
                    sites.append(("ROR", key, i, node.lineno,
                                  f"'{_OP_SYMBOL[type(op)]}' → '{_OP_SYMBOL[_ROR[type(op)]]}'"))
            for i, comp in enumerate([node.left, *node.comparators]):
                if isinstance(comp, ast.Constant) and isinstance(comp.value, int) and not isinstance(comp.value, bool):
                    sites.append(("CRP", key, ("+", i), node.lineno, f"{comp.value} → {comp.value + 1}"))
                    sites.append(("CRP", key, ("-", i), node.lineno, f"{comp.value} → {comp.value - 1}"))
        elif isinstance(node, ast.BoolOp):
            other = ast.Or if isinstance(node.op, ast.And) else ast.And
            sites.append(("LCR", key, None, node.lineno, f"'{_OP_SYMBOL[type(node.op)]}' → '{_OP_SYMBOL[other]}'"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            sites.append(("UOD", key, None, node.lineno, "'not' removed"))
    return sites


class _Apply(ast.NodeTransformer):
    def __init__(self, site):
        self.op, self.key, self.arg = site[0], site[1], site[2]

    def _match(self, node) -> bool:
        return (type(node).__name__, getattr(node, "lineno", None), getattr(node, "col_offset", None)) == self.key

    def visit_Compare(self, node):
        self.generic_visit(node)
        if not self._match(node):
            return node
        if self.op == "ROR":
            node.ops[self.arg] = _ROR[type(node.ops[self.arg])]()
        elif self.op == "CRP":
            sign, idx = self.arg
            target = node.left if idx == 0 else node.comparators[idx - 1]
            target.value = target.value + (1 if sign == "+" else -1)
        return node

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        if self._match(node) and self.op == "LCR":
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if self._match(node) and self.op == "UOD":
            return node.operand
        return node


def generate_mutants(source: str, max_mutants: int | None = None) -> list[Mutant]:
    tree = ast.parse(source)
    lines = source.splitlines()
    sites = _candidates(tree, _excluded_lines(tree, lines))
    max_mutants = max_mutants or len(sites)
    if len(sites) > max_mutants:
        step = len(sites) / max_mutants
        sites = [sites[int(i * step)] for i in range(max_mutants)]
    mutants = []
    for n, site in enumerate(sites, start=1):
        mutated = _Apply(site).visit(copy.deepcopy(tree))
        ast.fix_missing_locations(mutated)
        code = ast.unparse(mutated)
        line_text = lines[site[3] - 1].strip() if site[3] - 1 < len(lines) else ""
        mutants.append(Mutant(
            id=f"M{n:03d}-{site[0]}-L{site[3]}",
            operator=site[0],
            line=site[3],
            description=f"{site[0]} line {site[3]}: {site[4]} in `{line_text[:120]}`",
            source=code,
        ))
    return mutants


# ── App process management ─────────────────────────────────────

def _wait_port_free(port: int, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return
        time.sleep(0.2)


class AppInstance:
    """Runs a copy of the target app (optionally with mutated app.py) on 127.0.0.1:port."""

    def __init__(self, app_dir: str, port: int, app_source: str | None = None):
        self.port = port
        self.tmp = tempfile.mkdtemp(prefix="mutant_app_")
        for name in os.listdir(app_dir):
            src = os.path.join(app_dir, name)
            if os.path.isfile(src) and name.endswith(".py"):
                shutil.copy(src, self.tmp)
        if app_source is not None:
            with open(os.path.join(self.tmp, APP_FILE), "w", encoding="utf-8") as f:
                f.write(app_source)
        self.proc: subprocess.Popen | None = None

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        _wait_port_free(self.port)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(self.port),
             "--log-level", "warning"],
            cwd=self.tmp, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            # keep a reloading backend's console Ctrl+C from killing it (Windows)
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        deadline = time.time() + 20
        while time.time() < deadline:
            if self.proc.poll() is not None:
                err = (self.proc.stderr.read() or b"").decode(errors="replace")[-500:]
                raise RuntimeError(f"Target app exited during startup: {err}")
            try:
                with urllib.request.urlopen(f"{self.origin}/healthz", timeout=1) as r:
                    if r.status == 200:
                        return self
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("Target app did not become healthy within 20s")

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── Campaign ───────────────────────────────────────────────────

def target_app_test_cases(db) -> list:
    """Approved, plan-backed test cases generated against the bundled target app."""
    from db.models import Scenario, TestCase

    app_origin = urlparse(settings.TARGET_APP_ORIGIN)
    ports = {app_origin.port or 80}
    hosts = {"localhost", "127.0.0.1"}
    selected = []
    for tc in db.query(TestCase).all():
        if not tc.plan or not tc.generation_url or not tc.file_path:
            continue
        gen = urlparse(tc.generation_url)
        if gen.hostname not in hosts or (gen.port or 80) not in ports:
            continue
        sc = db.query(Scenario).filter(Scenario.id == tc.scenario_id).first()
        if sc is not None and not sc.is_approved:
            continue
        selected.append(tc)
    return selected


def run_campaign(session_factory, campaign_id: str) -> None:
    """Background worker: run a full mutation campaign and persist results."""
    from db.models import MutationCampaign, MutationResult
    from execution.runner import resolve_test_file_path, run_pytest_attempt

    db = session_factory()
    campaign = db.query(MutationCampaign).filter(MutationCampaign.id == campaign_id).first()
    try:
        app_dir = settings.TARGET_APP_DIR
        with open(os.path.join(app_dir, APP_FILE), "r", encoding="utf-8") as f:
            source = f.read()

        tests = [(tc.id, resolve_test_file_path(tc.file_path)) for tc in target_app_test_cases(db)]
        tests = [(tid, path) for tid, path in tests if os.path.exists(path)]
        if not tests:
            raise RuntimeError(
                f"No approved generated tests target the bundled app ({settings.TARGET_APP_ORIGIN}). "
                "Generate and approve tests against it first."
            )

        port = int(settings.MUTATION_APP_PORT)
        with AppInstance(app_dir, port) as app:
            effective = [(tid, path) for tid, path in tests
                         if run_pytest_attempt(path, app.origin)["status"] == "passed"]
        campaign.test_case_count = len(effective)
        campaign.baseline_passed = bool(effective)
        db.commit()
        if not effective:
            raise RuntimeError("No generated test passes against the unmutated app; mutation score would be meaningless.")

        mutants = generate_mutants(source, settings.MUTATION_MAX_MUTANTS)
        campaign.total_mutants = len(mutants)
        db.commit()

        for m in mutants:
            killer = None
            try:
                with AppInstance(app_dir, port, app_source=m.source) as app:
                    for tid, path in effective:
                        if run_pytest_attempt(path, app.origin)["status"] != "passed":
                            killer = tid
                            break
                caught = killer is not None
                note = ""
            except RuntimeError as exc:
                # A mutant that crashes the app at startup is trivially detectable.
                caught, note = True, f" (app failed to start: {str(exc)[:120]})"
            db.add(MutationResult(
                campaign_id=campaign.id, mutant_id=m.id, test_case_id=killer, operator=m.operator,
                file=f"target_app/{APP_FILE}", line=m.line, description=m.description + note, caught=caught,
            ))
            if caught:
                campaign.killed += 1
            else:
                campaign.survived += 1
            db.commit()
            logger.info(f"Mutant {m.id}: {'killed' if caught else 'SURVIVED'}")

        campaign.status = "completed"
    except Exception as exc:
        logger.error(f"Mutation campaign {campaign_id} failed: {exc}")
        db.rollback()
        campaign = db.query(MutationCampaign).filter(MutationCampaign.id == campaign_id).first()
        campaign.status = "failed"
        campaign.error = str(exc)[:2000]
    finally:
        campaign.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.close()
