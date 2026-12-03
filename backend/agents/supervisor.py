from __future__ import annotations
"""
Supervisor (PRD §3 architecture, §6 Reliability)

Coordinates every agent hand-off in the pipeline:

  requirement_analysis → test_generation → execution → investigation
  → bug_report_draft → (human approval) → regression_generation

For each step it enforces:
  - an explicit timeout (SUPERVISOR_STEP_TIMEOUT_SECONDS or per-step override)
  - a bounded retry limit (SUPERVISOR_STEP_RETRIES) for transient failures
  - an audit record (PipelineEvent) of every attempt
  - human escalation: when a step finally fails, the test run is moved to
    status "needs_human" with the reason, instead of silently stalling.

Step functions must not use the caller's DB session (they run in a worker
thread); they receive plain data and return plain data.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timezone
from typing import Any, Callable

from config.settings import settings

logger = logging.getLogger(__name__)

_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="supervisor")


class StepFailed(Exception):
    """A pipeline step failed after all retries and was escalated to a human."""

    def __init__(self, step: str, message: str, cause: BaseException | None = None, timed_out: bool = False):
        super().__init__(message)
        self.step = step
        self.cause = cause
        self.timed_out = timed_out


class Supervisor:
    """Runs agent steps with timeouts, retries, audit events and escalation."""

    def run_step(
        self,
        db,
        *,
        test_run_id: str | None,
        step: str,
        fn: Callable[[], Any],
        subject_id: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
        permanent: tuple[type[BaseException], ...] = (),
        escalate: bool = True,
    ) -> Any:
        timeout = float(timeout or settings.SUPERVISOR_STEP_TIMEOUT_SECONDS)
        retries = settings.SUPERVISOR_STEP_RETRIES if retries is None else max(0, retries)
        last_exc: BaseException | None = None
        timed_out = False

        for attempt in range(1, retries + 2):
            start = time.monotonic()
            future = _EXECUTOR.submit(fn)
            try:
                result = future.result(timeout=timeout)
                self._record(db, test_run_id, step, subject_id, "succeeded", attempt, start, None)
                return result
            except FutureTimeout:
                timed_out = True
                last_exc = TimeoutError(f"Step '{step}' exceeded its {timeout:.0f}s timeout")
                self._record(db, test_run_id, step, subject_id, "timed_out", attempt, start, str(last_exc))
                # The worker cannot be force-killed; it is abandoned and its result ignored.
            except permanent as exc:  # type: ignore[misc]
                last_exc = exc
                self._record(db, test_run_id, step, subject_id, "failed", attempt, start, str(exc))
                break
            except Exception as exc:
                last_exc = exc
                self._record(db, test_run_id, step, subject_id, "failed", attempt, start, str(exc))
            if attempt <= retries:
                logger.warning(f"Supervisor: step '{step}' attempt {attempt} failed ({last_exc}); retrying")

        message = f"Step '{step}' failed: {last_exc}"
        if escalate and test_run_id:
            self._escalate(db, test_run_id, step, message)
        raise StepFailed(step, message, cause=last_exc, timed_out=timed_out)

    @staticmethod
    def _record(db, test_run_id, step, subject_id, status, attempt, start, error) -> None:
        if db is None:
            return
        from db.models import PipelineEvent

        try:
            db.add(PipelineEvent(
                test_run_id=test_run_id,
                step=step,
                subject_id=subject_id,
                status=status,
                attempt=attempt,
                duration_ms=int((time.monotonic() - start) * 1000),
                error=(error or "")[:2000] or None,
            ))
            db.commit()
        except Exception as e:  # audit must never break the pipeline
            logger.error(f"Supervisor could not record event: {e}")
            db.rollback()

    @staticmethod
    def _escalate(db, test_run_id: str, step: str, message: str) -> None:
        from db.models import PipelineEvent, TestRun

        try:
            run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
            if run:
                run.status = "needs_human"
                run.escalation_reason = message[:2000]
                run.updated_at = datetime.now(timezone.utc)
            db.add(PipelineEvent(test_run_id=test_run_id, step=step, status="escalated",
                                 attempt=0, duration_ms=0, error=message[:2000]))
            db.commit()
            logger.error(f"Supervisor escalated run {test_run_id} to a human: {message}")
        except Exception as e:
            logger.error(f"Supervisor could not escalate run {test_run_id}: {e}")
            db.rollback()


supervisor = Supervisor()
