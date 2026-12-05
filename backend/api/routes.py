from __future__ import annotations
"""
API routes — every pipeline step runs under the Supervisor (timeouts, retries,
audit events, human escalation). No step has a template/offline fallback: when
no LLM provider is reachable, LLM-dependent endpoints return 503 llm_unavailable.

Requirements & scenarios (FR1–FR3)
  POST  /api/v1/requirements                 create run → scenarios or clarifying questions
  POST  /api/v1/requirements/{id}/clarify    answer questions, resume analysis
  POST  /api/v1/requirements/{id}/retry      re-run analysis after an escalation
  GET   /api/v1/requirements[/{id}]          list / detail
  GET   /api/v1/requirements/{id}/scenarios  scenarios
  PATCH /api/v1/requirements/{rid}/scenarios/{sid}   edit / approve
  POST  /api/v1/requirements/{id}/scenarios/approve  batch approve

Automation & execution (FR4–FR10)
  POST  /api/v1/test-cases/generate          DOM-grounded LLM plan → validated PyTest (background)
  GET   /api/v1/test-cases                   list
  POST  /api/v1/executions                   run one test case (retries, evidence, auto-investigate)
  POST  /api/v1/test-runs/{id}/execute       run all test cases of a run (background)
  GET   /api/v1/executions[/{id}]            list / detail
  GET   /api/v1/test-cases/{id}/flake-rate   attempt-level flakiness

Investigation & bugs (FR11–FR17)
  POST  /api/v1/investigations               diagnose a failed execution
  PATCH /api/v1/investigations/{id}          human verdict (calibrates confidence, ends time-to-diagnosis)
  POST  /api/v1/bug-reports                  draft (blocked until low-confidence diagnoses are confirmed)
  PATCH /api/v1/bug-reports/{id}             approve / reject / fixed (→ regression test)

Regression (FR18)
  GET   /api/v1/regression-tests[/{id}]
  POST  /api/v1/regression-tests/{id}/approve   human approval adds it to the suite
  POST  /api/v1/regression-tests/{id}/execute   run an approved regression test

Knowledge (FR19–FR20)
  POST  /api/v1/rag/ingest | /rag/query | /rag/compare ;  GET /api/v1/rag/status
  POST  /api/v1/rag/reset                    admin only

Environments (FR8)
  GET   /api/v1/environments ;  POST/DELETE  admin only (X-Admin-Key)

Metrics (PRD §8) — all measured from real runs
  GET   /api/v1/metrics[/coverage|/accuracy|/false-positive-rate|/time-to-diagnosis|/mutation-score]
  POST  /api/v1/mutations/run                automated mutation campaign on the bundled target app
  GET   /api/v1/mutations, /api/v1/mutations/campaigns

Supervisor
  GET   /api/v1/pipeline/events
"""

import hmac
from concurrent.futures import ThreadPoolExecutor
import os
import logging
import statistics
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from db.session import get_db
from db.models import (
    TestRun, Scenario, TestCase, Execution, Investigation, BugReport,
    RegressionTest, MutationResult, MutationCampaign, LLMCallLog, AllowedEnvironment,
    PipelineEvent,
)
from api.schemas import (
    RequirementCreate,
    ClarifyRequest,
    ScenarioUpdate,
    ScenarioApproveBatch,
    RunExecuteRequest,
    TestCaseGenerateRequest,
    ExecutionCreate,
    ScenarioOut,
    TestCaseOut,
    InvestigationCreate,
    InvestigationOut,
    BugReportCreate,
    BugReportUpdate,
    BugReportOut,
    FlakeRateOut,
    RAGQueryRequest,
    RAGChunkOut,
    RAGQueryResponse,
    RAGIngestResponse,
    RAGStatusResponse,
    RAGDocumentStatus,
    RAGCompareRequest,
    RAGCompareResponse,
    RAGCompareSet,
    RAGCompareDifference,
    # Phase 4
    RegressionExecuteRequest,
    RegressionTestOut,
    AllowedEnvironmentCreate,
    AllowedEnvironmentOut,
    InvestigationUpdate,
    InvestigationOutV2,
    MutationResultOut,
    MutationCampaignOut,
    RegressionApproveRequest,
    CoverageMetrics,
    AccuracyMetrics,
    AccuracyVsConfidence,
    FalsePositiveMetrics,
    TimeToDiagnosisMetrics,
    MutationScoreMetrics,
    AllMetrics,
)
from agents.requirement_agent import RequirementAgent
from agents.test_generation_agent import TestGenerationAgent, TestGenerationError
from agents.investigation_agent import InvestigationAgent
from agents.bug_report_agent import BugReportAgent
from agents.regression_agent import RegressionAgent, RegressionGenerationError
from agents.supervisor import StepFailed, supervisor
from execution.runner import (
    run_test_file,
    validate_target_url,
    extract_safe_origin,
    EnvironmentNotAllowedError,
)
from llm.router import LLMRouterError, get_llm_router
from config.settings import settings

logger = logging.getLogger(__name__)

router = APIRouter()

_LOCALHOST_HOSTS = {"127.0.0.1", "::1", "localhost"}
_FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")


def require_auth_outside_localhost(request: Request) -> None:
    """
    Require a valid API key (X-API-Key or Authorization: Bearer <key>)
    for destructive/execution endpoints outside direct localhost.
    """
    client_host = request.client.host if request.client else ""
    has_forwarding = any(
        request.headers.get(h) is not None for h in _FORWARDING_HEADERS
    )
    is_direct_localhost = (client_host in _LOCALHOST_HOSTS) and not has_forwarding

    if settings.AUTH_ALLOW_LOCALHOST and is_direct_localhost:
        return

    configured_key = (settings.API_KEY or "").strip()
    if not configured_key:
        raise HTTPException(
            status_code=403,
            detail={
                "error": {
                    "code": "auth_not_configured",
                    "message": "Authentication required outside localhost, but API_KEY is not configured.",
                }
            },
        )

    provided_key = (request.headers.get("x-api-key") or "").strip()
    if not provided_key:
        auth_header = (request.headers.get("authorization") or "").strip()
        if auth_header[:7].lower() == "bearer ":
            provided_key = auth_header[7:].strip()

    if not provided_key:
        raise HTTPException(
            status_code=401,
            detail={
                "error": {
                    "code": "unauthorized",
                    "message": "Missing API key for non-localhost request.",
                }
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not hmac.compare_digest(
        provided_key.encode("utf-8"), configured_key.encode("utf-8")
    ):
        raise HTTPException(
            status_code=401,
            detail={
                "error": {
                    "code": "unauthorized",
                    "message": "Invalid API key.",
                }
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

def require_admin(request: Request) -> None:
    """
    FR8: allow-list changes require ADMIN_API_KEY (X-Admin-Key header) — even on
    localhost. With no ADMIN_API_KEY configured, environments can only be
    changed in backend/.env (ALLOWED_TEST_ENVIRONMENTS).
    """
    configured = (settings.ADMIN_API_KEY or "").strip()
    if not configured:
        raise HTTPException(
            status_code=403,
            detail={"error": {
                "code": "admin_not_configured",
                "message": "Changing the test-environment allow-list requires ADMIN_API_KEY in backend/.env. "
                           "Alternatively edit ALLOWED_TEST_ENVIRONMENTS there and restart.",
            }},
        )
    provided = (request.headers.get("x-admin-key") or "").strip()
    if not provided or not hmac.compare_digest(provided.encode("utf-8"), configured.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail={"error": {"code": "admin_unauthorized", "message": "A valid X-Admin-Key header is required."}},
        )


def _err(status: int, code: str, message: str, **details) -> HTTPException:
    body = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return HTTPException(status_code=status, detail=body)


def _step_error(exc: StepFailed, **details) -> HTTPException:
    """Map a supervisor-escalated failure to an API error (LLM outage → 503)."""
    cause = exc.cause
    if isinstance(cause, LLMRouterError):
        return _err(503, "llm_unavailable",
                    "No LLM provider could serve this request. Configure a provider key or Ollama in backend/.env, "
                    "or retry later.", reason=str(cause)[:500], **details)
    if exc.timed_out:
        return _err(504, "step_timeout", str(exc), **details)
    return _err(502, "agent_failed", str(exc)[:1000], **details)


# ── Agent singletons ───────────────────────────────────────────
requirement_agent = RequirementAgent()
test_gen_agent = TestGenerationAgent()
investigation_agent = InvestigationAgent()
bug_report_agent = BugReportAgent()
regression_agent = RegressionAgent()


# ── Health ─────────────────────────────────────────────────────

@router.get("/health")
def health():
    llm = get_llm_router()
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "llm_available": {role: llm.is_available(role) for role in ("requirement", "test_generation", "investigation")},
    }


@router.get("/api/v1/pipeline/events")
def list_pipeline_events(test_run_id: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    """Supervisor audit trail: step attempts, timeouts, escalations (PRD §6)."""
    q = db.query(PipelineEvent)
    if test_run_id:
        q = q.filter(PipelineEvent.test_run_id == test_run_id)
    rows = q.order_by(PipelineEvent.created_at.desc()).limit(max(1, min(limit, 1000))).all()
    return [
        {
            "id": r.id, "test_run_id": r.test_run_id, "step": r.step, "subject_id": r.subject_id,
            "status": r.status, "attempt": r.attempt, "duration_ms": r.duration_ms, "error": r.error,
            "created_at": _iso(r.created_at),
        }
        for r in rows
    ]


@router.get("/api/v1/llm/status")
def llm_status():
    """GET /api/v1/llm/status — configured LLM providers, cooldowns, and routing chains."""
    from llm.router import get_llm_router
    return get_llm_router().get_status()


@router.get("/api/v1/llm/logs")
def llm_logs(limit: int = 50, db: Session = Depends(get_db)):
    """GET /api/v1/llm/logs — recent LLM call telemetry (NFR-05/06/07)."""
    rows = db.query(LLMCallLog).order_by(LLMCallLog.created_at.desc()).limit(min(max(limit, 1), 200)).all()
    return [
        {
            "id": r.id,
            "agent_role": r.agent_role,
            "provider": r.provider,
            "model": r.model,
            "prompt_hash": r.prompt_hash,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "total_tokens": r.total_tokens,
            "latency_ms": r.latency_ms,
            "status": r.status,
            "is_cached": r.is_cached,
            "error_message": r.error_message,
            "created_at": _iso(r.created_at),
        }
        for r in rows
    ]


def _raise_disallowed_url(target_url: str | None, db: Session) -> None:
    """Raise 422 environment_not_allowed, surfacing safe origin if eligible for UI authorization."""
    safe_origin = extract_safe_origin(target_url) if target_url else None
    all_allowed = list(settings.ALLOWED_TEST_ENVIRONMENTS) + [
        row.origin for row in db.query(AllowedEnvironment).all()
    ]
    raise HTTPException(
        status_code=422,
        detail={
            "error": {
                "code": "environment_not_allowed",
                "message": (
                    f"URL '{target_url}' is blocked by security/production rules."
                    if (target_url and not safe_origin)
                    else f"URL '{target_url}' is not in ALLOWED_TEST_ENVIRONMENTS."
                ),
                "details": {
                    "allowed": all_allowed,
                    "origin": safe_origin,
                    "can_authorize": bool(safe_origin),
                },
            }
        },
    )


@router.get("/api/v1/environments")
def list_environments(db: Session = Depends(get_db)):
    """GET /api/v1/environments — list static .env and UI-authorized test origins (FR8)."""
    items: list[dict] = []
    seen_origins: set[str] = set()

    for idx, env_url in enumerate(settings.ALLOWED_TEST_ENVIRONMENTS):
        origin = extract_safe_origin(env_url) or env_url.rstrip("/")
        if origin in seen_origins:
            continue
        seen_origins.add(origin)
        items.append({
            "id": f"env-{idx}",
            "origin": origin,
            "label": "Configured via .env",
            "added_by": "system",
            "source": "env",
            "created_at": None,
        })

    db_rows = db.query(AllowedEnvironment).order_by(AllowedEnvironment.created_at.desc()).all()
    for row in db_rows:
        if row.origin in seen_origins:
            continue
        seen_origins.add(row.origin)
        out = AllowedEnvironmentOut.model_validate(row).model_dump()
        out["source"] = "ui"
        items.append(out)

    return {
        "environments": items,
        "blocked_production_domains": list(settings.BLOCKED_PRODUCTION_DOMAINS),
    }


@router.post(
    "/api/v1/environments",
    status_code=201,
    dependencies=[Depends(require_admin)],
)
def add_environment(body: AllowedEnvironmentCreate, db: Session = Depends(get_db)):
    """POST /api/v1/environments — authorize a non-production test origin in SQLite."""
    origin = extract_safe_origin(body.url)
    if not origin:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "code": "unsafe_or_blocked_url",
                    "message": (
                        "URL rejected: only lowercase http/https origins without credentials, "
                        "metadata IPs, or blocked production domains are permitted."
                    ),
                }
            },
        )

    for idx, env_url in enumerate(settings.ALLOWED_TEST_ENVIRONMENTS):
        if (extract_safe_origin(env_url) or env_url.rstrip("/")) == origin:
            return {
                "id": f"env-{idx}",
                "origin": origin,
                "label": body.label or "Configured via .env",
                "added_by": "system",
                "source": "env",
                "created_at": None,
            }

    existing = db.query(AllowedEnvironment).filter(AllowedEnvironment.origin == origin).first()
    if existing:
        out = AllowedEnvironmentOut.model_validate(existing).model_dump()
        out["source"] = "ui"
        return out

    row = AllowedEnvironment(
        origin=origin,
        label=(body.label or "").strip() or "UI Authorized Staging",
        added_by=(body.added_by or "").strip() or "dashboard-user",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    out = AllowedEnvironmentOut.model_validate(row).model_dump()
    out["source"] = "ui"
    return out


@router.delete(
    "/api/v1/environments/{env_id}",
    dependencies=[Depends(require_admin)],
)
def delete_environment(env_id: str, db: Session = Depends(get_db)):
    """DELETE /api/v1/environments/{id} — revoke a UI-authorized test origin."""
    row = db.query(AllowedEnvironment).filter(AllowedEnvironment.id == env_id).first()
    if not row:
        raise HTTPException(
            status_code=404,
            detail={"error": {"code": "not_found", "message": "Environment not found or managed via .env"}},
        )
    db.delete(row)
    db.commit()
    return {"deleted": True, "id": env_id}


# ── Requirements / Test Runs ──────────────────────────────────

def _analyze_requirement(db: Session, run: TestRun, text: str, rag_enabled: bool, skip_ambiguity: bool) -> None:
    """Run the Requirement Agent under the supervisor and persist its outcome on `run`."""
    try:
        result = supervisor.run_step(
            db, test_run_id=run.id, step="requirement_analysis",
            fn=lambda: requirement_agent.run(text, rag_enabled=rag_enabled,
                                             skip_ambiguity=skip_ambiguity, target_url=run.target_url),
        )
    except StepFailed as exc:
        raise _step_error(exc, test_run_id=run.id)

    meta = result.get("llm_meta") or {}
    rag = result.get("rag_context") or {}
    run.analysis_meta = {
        "llm": f"{meta.get('provider')}/{meta.get('model')}" if meta else None,
        "rag_enabled": rag.get("rag_enabled", False),
        "rag_sources": rag.get("chunk_sources", []),
        "rag_has_stale": rag.get("has_stale", False),
    }
    run.escalation_reason = None
    questions = result["clarifying_questions"]
    if questions:  # FR2: no scenarios until the user clarifies
        run.status = "needs_clarification"
        run.clarifying_questions = questions
    else:
        run.status = "scenarios_ready"
        run.clarifying_questions = []
        for s in result["scenarios"]:
            db.add(Scenario(
                test_run_id=run.id,
                title=s.get("title", "Untitled")[:500],
                category=s.get("category", "functional"),
                description=s.get("description", ""),
                preconditions=s.get("preconditions", []),
                steps=s.get("steps", []),
                priority=s.get("priority", "medium"),
                source_citations=s.get("source_citations", []),
                rag_grounded=bool(s.get("rag_grounded")),
            ))
    run.updated_at = datetime.now(timezone.utc)
    db.commit()


@router.post("/api/v1/requirements", status_code=201)
@router.post("/api/v1/test-runs", status_code=201)
def create_requirement(body: RequirementCreate, db: Session = Depends(get_db)):
    """POST /api/v1/requirements — submit a requirement, generate scenarios (FR1, FR2, FR19)."""
    if body.target_url and not validate_target_url(body.target_url, db=db):
        _raise_disallowed_url(body.target_url, db)

    test_run = TestRun(requirement_text=body.requirement, target_url=body.target_url, status="analyzing")
    db.add(test_run)
    db.commit()
    db.refresh(test_run)

    _analyze_requirement(db, test_run, body.requirement, body.rag_enabled, skip_ambiguity=False)
    db.refresh(test_run)
    return _test_run_response(test_run, db)


@router.post("/api/v1/requirements/{rid}/retry")
@router.post("/api/v1/test-runs/{rid}/retry")
def retry_requirement(rid: str, db: Session = Depends(get_db)):
    """Re-run requirement analysis for a run that was escalated (e.g. LLM outage)."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise _err(404, "not_found", "Test run not found")
    if db.query(Scenario).filter(Scenario.test_run_id == rid).count():
        raise _err(409, "conflict", "This run already has scenarios.")
    _analyze_requirement(db, run, run.requirement_text, True, skip_ambiguity=False)
    db.refresh(run)
    return _test_run_response(run, db)


@router.get("/api/v1/requirements")
@router.get("/api/v1/test-runs")
def list_requirements(db: Session = Depends(get_db)):
    """GET /api/v1/requirements — list all test runs."""
    runs = db.query(TestRun).order_by(TestRun.created_at.desc()).all()
    return [_test_run_response(r, db) for r in runs]


@router.get("/api/v1/requirements/{rid}")
@router.get("/api/v1/test-runs/{rid}")
def get_requirement(rid: str, db: Session = Depends(get_db)):
    """GET /api/v1/requirements/{id} — test run detail."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})
    return _test_run_response(run, db)


@router.post("/api/v1/requirements/{rid}/clarify")
@router.post("/api/v1/test-runs/{rid}/clarify")
def clarify_requirement(rid: str, body: ClarifyRequest, db: Session = Depends(get_db)):
    """POST /api/v1/requirements/{id}/clarify — answer clarifying questions and resume generation (FR2)."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})

    parts = []
    if body.answers:
        questions = run.clarifying_questions or []
        for idx, ans in enumerate(body.answers):
            ans_clean = (ans or "").strip()
            if not ans_clean:
                continue
            q_text = questions[idx].get("question", f"Question {idx + 1}") if idx < len(questions) else f"Question {idx + 1}"
            parts.append(f"{q_text} -> {ans_clean}")
    if body.clarification and body.clarification.strip():
        parts.append(body.clarification.strip())

    if not parts:
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "bad_request", "message": "Provide at least one clarification answer."}},
        )

    clarified_text = f"{run.requirement_text}\n\nClarifications:\n" + "\n".join(f"- {p}" for p in parts)

    # Replace scenarios that were never approved; approved ones are kept
    for sc in db.query(Scenario).filter(Scenario.test_run_id == run.id, Scenario.is_approved == False).all():  # noqa: E712
        if not db.query(TestCase).filter(TestCase.scenario_id == sc.id).first():
            db.delete(sc)
    run.requirement_text = clarified_text
    db.commit()

    _analyze_requirement(db, run, clarified_text, body.rag_enabled, skip_ambiguity=True)
    db.refresh(run)
    return _test_run_response(run, db)


# ── Scenarios ─────────────────────────────────────────────────

@router.get("/api/v1/requirements/{rid}/scenarios")
@router.get("/api/v1/test-runs/{rid}/scenarios")
def list_scenarios(rid: str, db: Session = Depends(get_db)):
    """GET /api/v1/requirements/{id}/scenarios — list scenarios for a test run."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})
    scenarios = db.query(Scenario).filter(Scenario.test_run_id == rid).all()
    return [ScenarioOut.model_validate(s) for s in scenarios]


@router.patch("/api/v1/requirements/{rid}/scenarios/{sid}")
@router.patch("/api/v1/test-runs/{rid}/scenarios/{sid}")
def update_scenario(rid: str, sid: str, body: ScenarioUpdate, db: Session = Depends(get_db)):
    """PATCH — edit or approve a scenario (FR3)."""
    scenario = (
        db.query(Scenario)
        .filter(Scenario.id == sid, Scenario.test_run_id == rid)
        .first()
    )
    if not scenario:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Scenario not found"}})

    # Don't allow editing already-approved scenarios (except to un-approve)
    if scenario.is_approved and body.is_approved is not False:
        # Allow other edits only if we're not changing approval status
        if body.is_approved is None:
            raise HTTPException(
                status_code=409,
                detail={"error": {"code": "conflict", "message": "Scenario is already approved. Cannot edit."}},
            )

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(scenario, key, value)

    # If we approved, update parent test run
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if run and body.is_approved is True:
        all_scenarios = db.query(Scenario).filter(Scenario.test_run_id == rid).all()
        any_approved = any(s.is_approved for s in all_scenarios)
        if any_approved:
            run.status = "scenarios_ready"
            run.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(scenario)
    return ScenarioOut.model_validate(scenario)


@router.post("/api/v1/requirements/{rid}/scenarios/approve")
@router.post("/api/v1/test-runs/{rid}/scenarios/approve")
def approve_scenarios_batch(
    rid: str,
    body: ScenarioApproveBatch,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """POST — approve one or more scenarios (CONTRACT.md §6)."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})

    if not body.scenario_ids:
        raise HTTPException(status_code=400, detail={"error": {"code": "bad_request", "message": "No scenario IDs provided"}})

    if body.live_scenario_id and body.live_scenario_id not in body.scenario_ids:
        raise _err(400, "bad_request", "live_scenario_id must be one of the approved scenario_ids.")

    target_url = None
    if body.auto_run:
        target_url = body.target_url or run.target_url
        if not target_url or not validate_target_url(target_url, db=db):
            _raise_disallowed_url(target_url, db)
        if not get_llm_router().is_available("test_generation"):
            raise _err(503, "llm_unavailable",
                       "No LLM provider is configured/available for test generation. "
                       "Configure a provider key or Ollama in backend/.env.")

    approved_count = 0
    approved_ids: list[str] = []
    for sid in body.scenario_ids:
        sc = db.query(Scenario).filter(Scenario.id == sid, Scenario.test_run_id == rid).first()
        if sc:
            sc.is_approved = True
            approved_count += 1
            approved_ids.append(sc.id)

    # Live view: exactly one scenario per run (explicit choice, else the first approved one when auto-running)
    live_id = body.live_scenario_id or (approved_ids[0] if body.auto_run and approved_ids else None)
    if live_id and settings.LIVE_VIEW_ENABLED:
        for sc in db.query(Scenario).filter(Scenario.test_run_id == rid).all():
            sc.watch_live = sc.id == live_id
        existing = db.query(TestCase).filter(TestCase.scenario_id == live_id).first()
        run.live_test_case_id = existing.id if existing else None
    else:
        live_id = None

    run.status = "generating" if body.auto_run else "scenarios_ready"
    if body.auto_run:
        run.live_execution_id = None  # a new start: the live page must not show a previous run's result
    run.updated_at = datetime.now(timezone.utc)
    db.commit()

    if body.auto_run:
        session_factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
        background_tasks.add_task(_run_generate_and_execute_task, session_factory, rid, target_url, body.max_retries)

    return {
        "approved_count": approved_count,
        "test_run_status": run.status,
        "live_scenario_id": live_id,
        "auto_run": body.auto_run,
        "message": f"Approved {approved_count} scenarios." + (" Generating and running tests." if body.auto_run else ""),
    }


# ── Test Cases ─────────────────────────────────────────────────

def _run_generation_task(session_factory, test_run_id: str, target_url: str) -> None:
    """Background worker: generate automation for each approved scenario (FR4–FR6) under the supervisor."""
    db = session_factory()
    try:
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        if not run:
            return

        approved = (
            db.query(Scenario)
            .filter(Scenario.test_run_id == test_run_id, Scenario.is_approved == True)  # noqa: E712
            .all()
        )
        pending = [s for s in approved if not db.query(TestCase).filter(TestCase.scenario_id == s.id).first()]
        errors: list[dict] = []
        generated = 0

        dom_info = None
        if pending:
            try:
                dom_info = supervisor.run_step(
                    db, test_run_id=test_run_id, step="dom_inspection",
                    fn=lambda: test_gen_agent.inspect_dom(target_url), escalate=False,
                )
            except StepFailed as exc:
                errors.append({"scenario_id": None, "title": "DOM inspection", "error": str(exc)[:1000]})

        for scenario in pending if dom_info is not None else []:
            scenario_dict = {
                "title": scenario.title,
                "category": scenario.category,
                "description": scenario.description,
                "preconditions": scenario.preconditions or [],
                "steps": scenario.steps or [],
            }
            try:
                result = supervisor.run_step(
                    db, test_run_id=test_run_id, step="test_generation", subject_id=scenario.id,
                    fn=lambda sd=scenario_dict: test_gen_agent.run(sd, target_url, dom_info=dom_info),
                    escalate=False,
                )
            except StepFailed as exc:
                errors.append({"scenario_id": scenario.id, "title": scenario.title, "error": str(exc)[:1000]})
                continue

            meta = result.get("llm_meta") or {}
            new_tc = TestCase(
                test_run_id=test_run_id,
                scenario_id=scenario.id,
                title=scenario.title,
                framework=result["framework"],
                test_code=result["test_code"],
                selectors=result["selectors"],
                file_path=result["file_path"],
                plan=result.get("plan"),
                generation_url=target_url,
                generation_context={
                    "llm": f"{meta.get('provider')}/{meta.get('model')}" if meta else None,
                    "dom_url": dom_info.get("url"),
                    "dom_title": dom_info.get("title"),
                    "dom_element_count": len(dom_info.get("elements") or []),
                    "source": result.get("generation_source"),
                },
                status="generated",
            )
            db.add(new_tc)
            db.flush()
            if scenario.watch_live:
                db.query(TestRun).filter(TestRun.id == test_run_id).update({"live_test_case_id": new_tc.id})
            db.commit()
            generated += 1

        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        run.generation_errors = errors
        has_cases = db.query(TestCase).filter(TestCase.test_run_id == test_run_id).count() > 0
        if has_cases:
            run.status = "ready_to_execute"
            run.escalation_reason = (
                f"{len(errors)} scenario(s) could not be automated; see generation_errors." if errors else None
            )
        else:
            run.status = "needs_human"
            run.escalation_reason = "No scenario could be automated: " + "; ".join(e["error"][:200] for e in errors[:3])
        run.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        logger.exception("Background test generation crashed for run %s", test_run_id)
        db.rollback()
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        if run:
            run.status = "needs_human"
            run.escalation_reason = f"Test generation crashed: {type(exc).__name__}: {str(exc)[:500]}"
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


@router.post(
    "/api/v1/test-cases/generate",
    status_code=202,
    dependencies=[Depends(require_auth_outside_localhost)],
)
def generate_test_cases(
    body: TestCaseGenerateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """POST — enqueue automation code generation for approved scenarios (FR4, FR5)."""
    run = db.query(TestRun).filter(TestRun.id == body.test_run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})

    # Validate target URL
    if not validate_target_url(body.target_url, db=db):
        _raise_disallowed_url(body.target_url, db)

    # Verify at least one approved scenario exists
    approved = (
        db.query(Scenario)
        .filter(Scenario.test_run_id == body.test_run_id, Scenario.is_approved == True)
        .all()
    )
    if not approved:
        raise HTTPException(
            status_code=400,
            detail={"error": {"code": "bad_request", "message": "No approved scenarios found."}},
        )
    if not get_llm_router().is_available("test_generation"):
        raise _err(503, "llm_unavailable",
                   "No LLM provider is configured/available for test generation. "
                   "Configure a provider key or Ollama in backend/.env.")

    run.status = "generating"
    run.updated_at = datetime.now(timezone.utc)
    db.commit()

    session_factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
    background_tasks.add_task(
        _run_generation_task,
        session_factory,
        body.test_run_id,
        body.target_url,
    )

    return {
        "test_run_id": body.test_run_id,
        "status": "generating",
        "scenario_count": len(approved),
        "generated_count": 0,
        "test_cases": [],
        "message": f"Test case generation started for {len(approved)} approved scenario(s).",
    }


@router.get("/api/v1/test-cases")
@router.get("/api/v1/test-runs/{test_run_id}/test-cases")
@router.get("/api/v1/requirements/{test_run_id}/test-cases")
def list_test_cases(test_run_id: str | None = None, db: Session = Depends(get_db)):
    """GET /api/v1/test-cases — list test cases, optionally filtered by test_run_id."""
    query = db.query(TestCase)
    if test_run_id:
        query = query.filter(TestCase.test_run_id == test_run_id)
    cases = query.order_by(TestCase.created_at.desc()).all()
    return [TestCaseOut.model_validate(tc) for tc in cases]


# ── Executions ─────────────────────────────────────────────────

def _execution_step_timeout(max_retries: int | None) -> float:
    retries = settings.RETRY_LIMIT if max_retries is None else max_retries
    return (retries + 1) * settings.TEST_EXECUTION_TIMEOUT_SECONDS + 60


def _record_live_event(db: Session, tc: TestCase, execution_id: str, status: str, error: str | None = None) -> None:
    try:
        db.add(PipelineEvent(test_run_id=tc.test_run_id, step="live_view", subject_id=execution_id,
                             status=status, attempt=1, duration_ms=0, error=error))
        db.commit()
    except Exception:  # audit must never break execution
        db.rollback()


def _execute_one(db: Session, tc: TestCase, target_url: str, max_retries: int | None, live: bool = False) -> Execution:
    """Run one test case under the supervisor and persist the result + evidence (FR7–FR11).

    live=True streams the first attempt into the dashboard (live view); retries stay headless.
    """
    live = bool(live and settings.LIVE_VIEW_ENABLED)
    execution = Execution(test_run_id=tc.test_run_id, test_case_id=tc.id, target_url=target_url, status="running",
                          mode="live" if live else "headless")
    db.add(execution)
    db.commit()
    db.refresh(execution)
    if live:
        db.query(TestRun).filter(TestRun.id == tc.test_run_id).update({"live_execution_id": execution.id})
        db.commit()

    live_cfg = None
    timeout = _execution_step_timeout(max_retries)
    if live:
        from execution.runner import live_steps_from_plan
        from live.hub import hub
        token = hub.register(execution.id, tc.test_run_id, slowmo_ms=settings.LIVE_DEFAULT_SLOWMO_MS)
        from execution.live import secret_values_from_plan
        live_cfg = {"execution_id": execution.id, "token": token, "steps": live_steps_from_plan(tc.plan),
                    "title": tc.title, "slowmo_ms": settings.LIVE_DEFAULT_SLOWMO_MS,
                    "mask": secret_values_from_plan(tc.plan)}
        timeout += settings.LIVE_MAX_PAUSE_SECONDS + len(live_cfg["steps"]) * (settings.LIVE_MAX_SLOWMO_MS // 1000 + 2)
        _record_live_event(db, tc, execution.id, "started")

    file_path = tc.file_path
    try:
        result = supervisor.run_step(
            db, test_run_id=tc.test_run_id, step="execution", subject_id=execution.id,
            fn=lambda: run_test_file(test_file_path=file_path, target_url=target_url, max_retries=max_retries,
                                     live=live_cfg),
            timeout=timeout, retries=0,
            permanent=(EnvironmentNotAllowedError,), escalate=False,
        )
    except StepFailed as exc:
        execution.status = "error"
        execution.error_message = str(exc)[:4000]
        execution.finished_at = datetime.now(timezone.utc)
        db.commit()
        if live:
            from live.hub import hub
            hub.mark_finished(execution.id, "error", execution.error_message)
            _record_live_event(db, tc, execution.id, "failed", execution.error_message[:500])
        if isinstance(exc.cause, EnvironmentNotAllowedError):
            raise _err(422, "environment_not_allowed", str(exc.cause))
        return execution

    # Never store typed passwords in logs / error text (they can appear in pytest's failing-line output)
    from execution.live import mask_secrets, secret_values_from_plan
    hidden = secret_values_from_plan(tc.plan)
    result["logs"] = mask_secrets(result.get("logs"), hidden)
    result["error_message"] = mask_secrets(result.get("error_message"), hidden)
    for att in result.get("attempts") or []:
        att["error_message"] = mask_secrets(att.get("error_message"), hidden)

    execution.status = result["status"]
    execution.duration_ms = result["duration_ms"]
    execution.retry_count = result["retry_count"]
    execution.attempts = result.get("attempts", [])
    execution.error_message = result.get("error_message")
    execution.logs = result.get("logs")
    execution.screenshot_path = result.get("screenshot_path")
    execution.console_logs = result.get("console_logs", [])
    execution.network_log = result.get("network_log", [])
    execution.page_url = result.get("page_url")
    execution.page_title = (result.get("page_title") or "")[:500] or None
    execution.finished_at = datetime.now(timezone.utc)
    tc.status = "executed"
    db.commit()
    execution.flakiness_score = _flake_stats(db, tc.id)["flake_rate"]
    db.commit()
    db.refresh(execution)
    if live:
        from live.hub import hub
        hub.mark_final(execution.id, execution.status)
        _record_live_event(db, tc, execution.id, "succeeded" if execution.status == "passed" else "failed",
                           (execution.error_message or "")[:500] or None)

    if execution.status in ("failed", "error") and settings.AUTO_INVESTIGATE_FAILURES:
        _auto_investigate(db, execution)
    return execution


def _auto_investigate(db: Session, execution: Execution) -> None:
    """PRD primary flow: failure → investigation → bug draft (draft only; humans approve)."""
    try:
        inv = _investigate(db, execution)
    except HTTPException:
        return  # escalated by the supervisor; visible in pipeline events
    if not inv.needs_human_review:
        try:
            _draft_bug_report(db, inv)
        except HTTPException as exc:
            logger.warning(f"Auto bug draft skipped for investigation {inv.id}: {exc.detail}")


def _update_run_status_after_execution(db: Session, run: TestRun | None) -> None:
    if not run:
        return
    latest: dict[str, str] = {}
    for e in db.query(Execution).filter(Execution.test_run_id == run.id).order_by(Execution.created_at).all():
        latest[e.test_case_id] = e.status
    if latest and all(s == "passed" for s in latest.values()):
        run.status = "completed"
    elif latest:
        run.status = "completed_with_failures"
    run.updated_at = datetime.now(timezone.utc)
    db.commit()


@router.post(
    "/api/v1/executions",
    status_code=201,
    dependencies=[Depends(require_auth_outside_localhost)],
)
def execute_test(body: ExecutionCreate, db: Session = Depends(get_db)):
    """POST /api/v1/executions — run a test case (FR7, FR8, FR9)."""
    if not validate_target_url(body.target_url, db=db):
        _raise_disallowed_url(body.target_url, db)

    tc = db.query(TestCase).filter(TestCase.id == body.test_case_id).first()
    if not tc:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test case not found"}})

    if tc.scenario_id:
        scenario = db.query(Scenario).filter(Scenario.id == tc.scenario_id).first()
        if scenario and not scenario.is_approved:
            raise HTTPException(
                status_code=400,
                detail={"error": {"code": "scenario_not_approved", "message": "Cannot execute a test case whose scenario is not approved."}},
            )

    if not tc.file_path:
        raise HTTPException(
            status_code=400,
            detail={"error": {"code": "bad_request", "message": "Test case has no generated file."}},
        )

    run = db.query(TestRun).filter(TestRun.id == tc.test_run_id).first()
    if run:
        run.status = "running"
        db.commit()
    execution = _execute_one(db, tc, body.target_url, body.max_retries)
    _update_run_status_after_execution(db, run)
    return _execution_out(execution, db)


def _run_test_run_execution_task(session_factory, test_run_id: str, target_url: str, max_retries: int) -> None:
    """Background worker that executes all generated test cases for a test run."""
    db = session_factory()
    try:
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        if not run:
            return
        eligible: list[str] = []
        for tc in db.query(TestCase).filter(TestCase.test_run_id == test_run_id).all():
            if not tc.file_path:
                continue
            scenario = db.query(Scenario).filter(Scenario.id == tc.scenario_id).first() if tc.scenario_id else None
            if scenario and not scenario.is_approved:
                continue
            eligible.append(tc.id)
        live_id = run.live_test_case_id if settings.LIVE_VIEW_ENABLED else None
        # The live test starts first; the rest run headless alongside it (EXECUTION_CONCURRENCY at a time)
        eligible.sort(key=lambda tid: tid != live_id)

        def _worker(tc_id: str) -> None:
            wdb = session_factory()
            try:
                tc = wdb.query(TestCase).filter(TestCase.id == tc_id).first()
                if tc:
                    _execute_one(wdb, tc, target_url, max_retries, live=(tc_id == live_id))
            except HTTPException as exc:
                logger.error(f"Execution of {tc_id} rejected: {exc.detail}")
            except Exception:
                logger.exception(f"Execution of {tc_id} crashed")
            finally:
                wdb.close()

        workers = max(1, int(settings.EXECUTION_CONCURRENCY))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="exec") as pool:
            list(pool.map(_worker, eligible))
        db.expire_all()
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        _update_run_status_after_execution(db, run)
    except Exception as exc:
        logger.exception("Background execution crashed for test run %s", test_run_id)
        db.rollback()
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        if run:
            run.status = "needs_human"
            run.escalation_reason = f"Execution crashed: {type(exc).__name__}: {str(exc)[:500]}"
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


def _run_generate_and_execute_task(session_factory, test_run_id: str, target_url: str, max_retries: int) -> None:
    """auto_run approval: generate tests for approved scenarios, then execute them (live test first)."""
    _run_generation_task(session_factory, test_run_id, target_url)
    db = session_factory()
    try:
        run = db.query(TestRun).filter(TestRun.id == test_run_id).first()
        if not run or run.status != "ready_to_execute":
            return  # generation escalated (needs_human); the run page shows why
        run.status = "running"
        run.updated_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()
    _run_test_run_execution_task(session_factory, test_run_id, target_url, max_retries)


@router.post(
    "/api/v1/test-runs/{rid}/execute",
    status_code=202,
    dependencies=[Depends(require_auth_outside_localhost)],
)
@router.post(
    "/api/v1/requirements/{rid}/execute",
    status_code=202,
    dependencies=[Depends(require_auth_outside_localhost)],
)
def execute_test_run(
    rid: str,
    body: RunExecuteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """POST — enqueue execution of all generated test cases for a test run (CONTRACT.md §9)."""
    run = db.query(TestRun).filter(TestRun.id == rid).first()
    if not run:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Test run not found"}})

    target_url = body.target_url or run.target_url
    if not target_url or not validate_target_url(target_url, db=db):
        _raise_disallowed_url(target_url, db)

    test_cases = db.query(TestCase).filter(TestCase.test_run_id == rid).all()
    if not test_cases:
        raise HTTPException(
            status_code=400,
            detail={"error": {"code": "bad_request", "message": "No test cases to execute."}},
        )

    run.status = "running"
    run.live_execution_id = None  # a new start: the live page must not show a previous run's result
    run.updated_at = datetime.now(timezone.utc)
    db.commit()

    session_factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
    background_tasks.add_task(
        _run_test_run_execution_task,
        session_factory,
        rid,
        target_url,
        body.max_retries,
    )

    return {
        "test_run_id": rid,
        "test_case_count": len(test_cases),
        "status": "running",
        "target_url": target_url,
        "executions": [],
        "message": f"Execution started for {len(test_cases)} test case(s).",
    }


@router.get("/api/v1/executions")
@router.get("/api/v1/test-runs/{test_run_id}/executions")
@router.get("/api/v1/requirements/{test_run_id}/executions")
def list_executions(test_run_id: str | None = None, db: Session = Depends(get_db)):
    """GET /api/v1/executions — list executions."""
    query = db.query(Execution)
    if test_run_id:
        query = query.filter(Execution.test_run_id == test_run_id)
    execs = query.order_by(Execution.created_at.desc()).all()
    return [_execution_out(e, db) for e in execs]


@router.get("/api/v1/executions/{eid}")
def get_execution(eid: str, db: Session = Depends(get_db)):
    """GET /api/v1/executions/{id} — execution detail."""
    ex = db.query(Execution).filter(Execution.id == eid).first()
    if not ex:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Execution not found"}})
    return _execution_out(ex, db)


# ══════════════════════════════════════════════════════════════════
#  PHASE 2 — Investigation & Bug Report Endpoints
# ══════════════════════════════════════════════════════════════════

# ── Investigations (FR11–FR14) ─────────────────────────────────

def _investigation_history(db: Session) -> dict:
    """rule_id -> (correct, reviewed) from human verdicts; calibrates confidence (FR12/FR14)."""
    history: dict[str, list[int]] = {}
    for rule_id, was_correct in (
        db.query(Investigation.rule_id, Investigation.was_correct)
        .filter(Investigation.was_correct.isnot(None), Investigation.rule_id.isnot(None))
        .all()
    ):
        rec = history.setdefault(rule_id, [0, 0])
        rec[1] += 1
        if was_correct:
            rec[0] += 1
    return {k: (v[0], v[1]) for k, v in history.items()}


def _investigate(db: Session, execution: Execution) -> Investigation:
    run = db.query(TestRun).filter(TestRun.id == execution.test_run_id).first()
    kwargs = dict(
        execution_id=execution.id,
        error_message=execution.error_message,
        logs=execution.logs,
        screenshot_path=execution.screenshot_path,
        requirement_text=run.requirement_text if run else None,
        console_logs=execution.console_logs or [],
        network_log=execution.network_log or [],
        page_url=execution.page_url,
        page_title=execution.page_title,
        target_url=execution.target_url,
        history=_investigation_history(db),
    )
    try:
        result = supervisor.run_step(
            db, test_run_id=execution.test_run_id, step="investigation", subject_id=execution.id,
            fn=lambda: investigation_agent.run(**kwargs),
        )
    except StepFailed as exc:
        raise _step_error(exc, execution_id=execution.id)

    inv = Investigation(
        execution_id=execution.id,
        test_run_id=execution.test_run_id,
        root_cause=result["root_cause"],
        confidence_score=result["confidence_score"],
        evidence_citations=result["evidence_citations"],
        source=result["source"],
        rule_id=result.get("rule_id"),
        confidence_basis=result.get("confidence_basis"),
        failure_category=result.get("failure_category"),
        suggested_action=result.get("suggested_action"),
        needs_human_review=result.get("needs_human_review", True),
        human_review_reason=result.get("human_review_reason"),
        logs_analyzed=execution.logs,
        screenshot_analyzed=execution.screenshot_path,
        network_trace={"entries": execution.network_log or []},
        console_logs=execution.console_logs or [],
        status="completed",
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return inv


@router.post("/api/v1/investigations", status_code=201)
def create_investigation(body: InvestigationCreate, db: Session = Depends(get_db)):
    """POST /api/v1/investigations — investigate a failed execution."""
    execution = db.query(Execution).filter(Execution.id == body.execution_id).first()
    if not execution:
        raise _err(404, "not_found", "Execution not found")
    if execution.status not in ("failed", "error"):
        raise _err(400, "bad_request",
                   f"Execution status is '{execution.status}' — only failed/error executions can be investigated.")
    return InvestigationOut.model_validate(_investigate(db, execution))


@router.get("/api/v1/investigations")
def list_investigations(execution_id: str | None = None, db: Session = Depends(get_db)):
    """GET /api/v1/investigations — list investigations."""
    query = db.query(Investigation)
    if execution_id:
        query = query.filter(Investigation.execution_id == execution_id)
    return [InvestigationOut.model_validate(i) for i in query.order_by(Investigation.created_at.desc()).all()]


@router.get("/api/v1/investigations/{inv_id}")
def get_investigation(inv_id: str, db: Session = Depends(get_db)):
    """GET /api/v1/investigations/{id} — investigation detail."""
    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise _err(404, "not_found", "Investigation not found")
    return InvestigationOut.model_validate(inv)


@router.patch("/api/v1/investigations/{inv_id}")
def update_investigation(inv_id: str, body: InvestigationUpdate, db: Session = Depends(get_db)):
    """
    PATCH /api/v1/investigations/{id} — human verdict on the root cause (FR14, PRD §8.3/§8.5).
    The verdict calibrates future confidence for the same rule and timestamps the diagnosis.
    """
    inv = db.query(Investigation).filter(Investigation.id == inv_id).first()
    if not inv:
        raise _err(404, "not_found", "Investigation not found")
    if body.was_correct is not None:
        if not (body.reviewed_by or "").strip():
            raise _err(422, "bad_request", "'reviewed_by' is required when recording a verdict.")
        inv.was_correct = body.was_correct
        inv.reviewed_by = body.reviewed_by.strip()
        inv.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(inv)
    return InvestigationOutV2.model_validate(inv)


# ── Bug Reports (FR15–FR17) ────────────────────────────────────

def _draft_bug_report(db: Session, inv: Investigation) -> BugReport:
    # FR14: low-confidence diagnoses must be confirmed by a human first
    if inv.was_correct is False:
        raise _err(409, "root_cause_rejected", "A reviewer marked this root cause as incorrect; no bug report can be drafted from it.")
    if inv.needs_human_review and inv.was_correct is not True:
        raise _err(409, "review_required",
                   "This diagnosis is flagged for mandatory human review (FR14). Confirm the root cause first "
                   "(PATCH /api/v1/investigations/{id} with was_correct=true).")

    execution = db.query(Execution).filter(Execution.id == inv.execution_id).first()
    run = db.query(TestRun).filter(TestRun.id == inv.test_run_id).first()
    tc = db.query(TestCase).filter(TestCase.id == execution.test_case_id).first() if execution else None
    scenario = db.query(Scenario).filter(Scenario.id == tc.scenario_id).first() if tc else None

    report = bug_report_agent.run(
        investigation={
            "root_cause": inv.root_cause,
            "confidence_score": inv.confidence_score,
            "evidence_citations": inv.evidence_citations or [],
            "failure_category": inv.failure_category,
            "suggested_action": inv.suggested_action,
        },
        execution={
            "target_url": execution.target_url if execution else None,
            "error_message": execution.error_message if execution else "",
            "screenshot_path": execution.screenshot_path if execution else None,
            "console_logs": execution.console_logs if execution else [],
            "network_log": execution.network_log if execution else [],
            "page_url": execution.page_url if execution else None,
        },
        requirement_text=run.requirement_text if run else None,
        scenario={
            "title": scenario.title, "description": scenario.description, "steps": scenario.steps or [],
            "priority": scenario.priority,
        } if scenario else None,
    )
    bug = BugReport(
        investigation_id=inv.id,
        test_run_id=inv.test_run_id,
        title=report["title"],
        severity=report["severity"],
        environment=report.get("environment"),
        steps_to_reproduce=report.get("steps_to_reproduce", []),
        expected_behavior=report.get("expected_behavior"),
        actual_behavior=report.get("actual_behavior"),
        root_cause=report.get("root_cause"),
        evidence=report.get("evidence", []),
        suggested_owner=report.get("suggested_owner"),
        owner_source=report.get("owner_source", "none"),
        status="draft",  # FR17
    )
    db.add(bug)
    db.commit()
    db.refresh(bug)
    return bug


@router.post("/api/v1/bug-reports", status_code=201)
def create_bug_report(body: BugReportCreate, db: Session = Depends(get_db)):
    """POST /api/v1/bug-reports — draft a bug report from an investigation."""
    inv = db.query(Investigation).filter(Investigation.id == body.investigation_id).first()
    if not inv:
        raise _err(404, "not_found", "Investigation not found")
    return BugReportOut.model_validate(_draft_bug_report(db, inv))


@router.get("/api/v1/bug-reports")
def list_bug_reports(status: str | None = None, db: Session = Depends(get_db)):
    """GET /api/v1/bug-reports — list bug reports."""
    query = db.query(BugReport)
    if status:
        query = query.filter(BugReport.status == status)
    return [BugReportOut.model_validate(b) for b in query.order_by(BugReport.created_at.desc()).all()]


@router.get("/api/v1/bug-reports/{bug_id}")
def get_bug_report(bug_id: str, db: Session = Depends(get_db)):
    """GET /api/v1/bug-reports/{id} — bug report detail."""
    bug = db.query(BugReport).filter(BugReport.id == bug_id).first()
    if not bug:
        raise _err(404, "not_found", "Bug report not found")
    return BugReportOut.model_validate(bug)


@router.patch("/api/v1/bug-reports/{bug_id}")
def update_bug_report(bug_id: str, body: BugReportUpdate, db: Session = Depends(get_db)):
    """
    PATCH /api/v1/bug-reports/{id} — approve, reject, fix, or edit a draft (FR17, FR18).
    Marking an approved bug "fixed" generates a regression test that awaits approval.
    """
    bug = db.query(BugReport).filter(BugReport.id == bug_id).first()
    if not bug:
        raise _err(404, "not_found", "Bug report not found")

    new_status = body.status
    if new_status and new_status not in ("draft", "approved", "rejected", "fixed"):
        raise _err(422, "invalid_status", f"Invalid status '{new_status}'. Must be draft|approved|rejected|fixed.")
    if new_status == "fixed" and bug.status != "approved":
        raise _err(409, "conflict", f"Bug must be 'approved' before marking as 'fixed'. Current: '{bug.status}'.")
    if bug.status not in ("draft", "approved") and new_status not in ("draft", "fixed"):
        raise _err(409, "conflict", f"Bug report is already '{bug.status}'. Change status to 'draft' first to edit.")
    if new_status == "approved" and not (body.approved_by or "").strip():
        raise _err(422, "bad_request", "'approved_by' is required when approving a bug report.")

    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(bug, key, value)
    if new_status == "approved" and not bug.approved_at:
        bug.approved_at = datetime.now(timezone.utc)
    bug.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(bug)

    result = BugReportOut.model_validate(bug).model_dump()
    if new_status == "fixed":
        try:
            result["regression_test"] = _generate_regression_for_bug(bug, db)
        except HTTPException as exc:
            result["regression_error"] = exc.detail.get("error", {}).get("message") if isinstance(exc.detail, dict) else str(exc.detail)
    return result


# ── Flakiness (FR10) ───────────────────────────────────────────

def _flake_stats(db: Session, test_case_id: str) -> dict:
    """
    FR10: flakiness from every attempt (including retries), not just final results.
    flake_rate = 2 × min(passed_attempts, failed_attempts) / total_attempts
    A pass-after-fail inside one execution is also counted. The score is only
    `reliable` once FLAKE_MIN_SAMPLES attempts exist.
    """
    execs = (
        db.query(Execution)
        .filter(Execution.test_case_id == test_case_id, Execution.status.in_(["passed", "failed", "error"]))
        .all()
    )
    passed = failed = flaky_execs = 0
    for e in execs:
        attempts = e.attempts or [{"status": e.status}]
        statuses = [a.get("status") for a in attempts]
        passed += sum(1 for s in statuses if s == "passed")
        failed += sum(1 for s in statuses if s in ("failed", "error"))
        if "passed" in statuses and any(s in ("failed", "error") for s in statuses):
            flaky_execs += 1
    total = passed + failed
    rate = round(2 * min(passed, failed) / total, 4) if total else 0.0
    return {
        "flake_rate": rate,
        "total_attempts": total,
        "passed_attempts": passed,
        "failed_attempts": failed,
        "executions": len(execs),
        "passed_on_retry": flaky_execs,
        "reliable": total >= settings.FLAKE_MIN_SAMPLES,
    }


@router.get("/api/v1/test-cases/{tcid}/flake-rate")
def get_flake_rate(tcid: str, db: Session = Depends(get_db)):
    """GET /api/v1/test-cases/{tcid}/flake-rate — computed flakiness (FR10)."""
    tc = db.query(TestCase).filter(TestCase.id == tcid).first()
    if not tc:
        raise _err(404, "not_found", "Test case not found")
    stats = _flake_stats(db, tcid)
    execs = db.query(Execution).filter(Execution.test_case_id == tcid).all()
    return FlakeRateOut(
        test_case_id=tcid,
        test_case_title=tc.title,
        total_executions=len(execs),
        passed=sum(1 for e in execs if e.status == "passed"),
        failed=sum(1 for e in execs if e.status in ("failed", "error")),
        flake_rate=stats["flake_rate"],
        total_attempts=stats["total_attempts"],
        passed_on_retry=stats["passed_on_retry"],
        reliable=stats["reliable"],
        min_samples=settings.FLAKE_MIN_SAMPLES,
    )


# ── Helpers ────────────────────────────────────────────────────

def _execution_out(e: Execution, db: Session) -> dict:
    """Format execution output with screenshot URL, evidence and test case title."""
    tc = db.query(TestCase).filter(TestCase.id == e.test_case_id).first()
    inv = (
        db.query(Investigation).filter(Investigation.execution_id == e.id)
        .order_by(Investigation.created_at.desc()).first()
    )
    return {
        "id": e.id,
        "test_run_id": e.test_run_id,
        "test_case_id": e.test_case_id,
        "test_case_title": tc.title if tc else "Test Case",
        "target_url": e.target_url,
        "status": e.status,
        "mode": e.mode or "headless",
        "duration_ms": e.duration_ms,
        "retry_count": e.retry_count,
        "attempts": e.attempts or [],
        "flakiness_score": e.flakiness_score,
        "error_message": e.error_message,
        "logs": e.logs,
        "screenshot_path": e.screenshot_path,
        "screenshot_url": f"/screenshots/{os.path.basename(e.screenshot_path)}" if e.screenshot_path else None,
        "console_logs": e.console_logs or [],
        "network_log": e.network_log or [],
        "page_url": e.page_url,
        "page_title": e.page_title,
        "investigation_id": inv.id if inv else None,
        "created_at": _iso(e.created_at),
        "finished_at": _iso(e.finished_at),
    }


def _test_run_response(run: TestRun, db: Session) -> dict:
    """Build the test run response with computed counts (latest result per scenario)."""
    scenario_count = db.query(Scenario).filter(Scenario.test_run_id == run.id).count()
    latest: dict[str, str] = {}
    for e in db.query(Execution).filter(Execution.test_run_id == run.id).order_by(Execution.created_at).all():
        latest[e.test_case_id] = e.status
    sc_by_tc = {tc.id: tc.scenario_id for tc in db.query(TestCase).filter(TestCase.test_run_id == run.id).all()}
    passed_sc = {sc_by_tc.get(tc) for tc, s in latest.items() if s == "passed" and sc_by_tc.get(tc)}
    failed_sc = {sc_by_tc.get(tc) for tc, s in latest.items() if s in ("failed", "error") and sc_by_tc.get(tc)}

    return {
        "id": run.id,
        "requirement": run.requirement_text,
        "target_url": run.target_url,
        "status": run.status,
        "clarifying_questions": run.clarifying_questions or [],
        "scenario_count": scenario_count,
        "pass_count": len(passed_sc),
        "fail_count": len(failed_sc),
        "escalation_reason": run.escalation_reason,
        "generation_errors": run.generation_errors or [],
        "live_test_case_id": run.live_test_case_id,
        "analysis_meta": run.analysis_meta or {},
        "created_at": _iso(run.created_at),
        "updated_at": _iso(run.updated_at),
    }


# ══════════════════════════════════════════════════════════════════
#  PHASE 3 — RAG Endpoints (FR19, FR20)
# ══════════════════════════════════════════════════════════════════

@router.post(
    "/api/v1/rag/ingest",
    dependencies=[Depends(require_auth_outside_localhost)],
)
def rag_ingest():
    """POST /api/v1/rag/ingest — ingest corpus files into the vector store (FR19)."""
    from rag.ingest import ingest_corpus
    result = ingest_corpus()
    if "error" in result:
        raise HTTPException(status_code=500, detail={"error": {"code": "ingest_failed", "message": result["error"]}})
    return RAGIngestResponse(**result)


@router.post("/api/v1/rag/query")
def rag_query(body: RAGQueryRequest):
    """POST /api/v1/rag/query — query the vector store for relevant context."""
    from rag.vector_store import get_vector_store
    store = get_vector_store()

    filters = None
    if body.doc_type:
        filters = {"doc_type": body.doc_type}

    results = store.query(
        query_text=body.query,
        top_k=body.top_k,
        filters=filters,
    )

    chunks = []
    has_stale = False
    for r in results:
        chunk = RAGChunkOut(
            content=r["content"],
            source=r["metadata"].get("source", "unknown"),
            doc_type=r["metadata"].get("doc_type"),
            score=r["score"],
            is_stale=r.get("is_stale", False),
            staleness_warning=r.get("staleness_warning"),
        )
        if chunk.is_stale:
            has_stale = True
        chunks.append(chunk)

    return RAGQueryResponse(
        query=body.query,
        chunks=chunks,
        total_in_collection=store.count(),
        has_stale=has_stale,
    )


@router.get("/api/v1/rag/status", response_model=RAGStatusResponse)
def rag_status():
    """GET /api/v1/rag/status — indexed documents with scope and staleness (FR19, FR20)."""
    from rag.ingest import normalize_origin, parse_document
    from rag.vector_store import get_vector_store, staleness_of

    store = get_vector_store()
    corpus_files = []
    if os.path.isdir(settings.RAG_CORPUS_DIR):
        corpus_files = sorted(f for f in os.listdir(settings.RAG_CORPUS_DIR) if f.endswith(".md"))

    documents_map: dict[str, RAGDocumentStatus] = {}
    try:
        data = store._collection.get(include=["metadatas"])
        for m in (data or {}).get("metadatas") or []:
            src = m.get("source") or m.get("filename") or "unknown"
            if src not in documents_map:
                is_stale, warning = staleness_of(m)
                documents_map[src] = RAGDocumentStatus(
                    source=src,
                    filename=m.get("filename", src),
                    doc_type=m.get("doc_type", "general"),
                    applies_to=m.get("applies_to", "*"),
                    chunk_count=0,
                    ingested_at=m.get("ingested_at"),
                    build_version=m.get("build_version", ""),
                    is_stale=is_stale,
                    staleness_warning=warning,
                )
            documents_map[src].chunk_count += 1
    except Exception as e:
        logger.warning(f"Failed to inspect Chroma collection metadata: {e}")

    for fname in corpus_files:
        if fname in documents_map:
            continue
        try:
            with open(os.path.join(settings.RAG_CORPUS_DIR, fname), "r", encoding="utf-8") as f:
                front, _ = parse_document(f.read())
        except OSError:
            front = {}
        documents_map[fname] = RAGDocumentStatus(
            source=fname, filename=fname,
            doc_type=str(front.get("doc_type", "general")),
            applies_to=normalize_origin(front.get("applies_to")),
            chunk_count=0, ingested_at=None, build_version="",
            is_stale=True, staleness_warning="Not indexed yet — run ingestion.",
        )

    return RAGStatusResponse(
        collection_size=store.count(),
        build_version=settings.BUILD_VERSION,
        corpus_dir=os.path.basename(settings.RAG_CORPUS_DIR.rstrip("/\\")),
        corpus_files=corpus_files,
        documents=sorted(documents_map.values(), key=lambda d: d.filename),
    )


@router.post("/api/v1/rag/compare", response_model=RAGCompareResponse)
def rag_compare(body: RAGCompareRequest, db: Session = Depends(get_db)):
    """
    POST /api/v1/rag/compare — requirement analysis with RAG off vs on (FR19).
    Differences and insights are derived from the scenarios' verified source citations.
    """
    if body.target_url and not validate_target_url(body.target_url, db=db):
        _raise_disallowed_url(body.target_url, db)
    try:
        res_off = supervisor.run_step(db, test_run_id=None, step="rag_compare_off", fn=lambda: requirement_agent.run(
            body.requirement, rag_enabled=False, skip_ambiguity=True, target_url=body.target_url))
        res_on = supervisor.run_step(db, test_run_id=None, step="rag_compare_on", fn=lambda: requirement_agent.run(
            body.requirement, rag_enabled=True, skip_ambiguity=True, target_url=body.target_url))
    except StepFailed as exc:
        raise _step_error(exc)

    scenarios_off, scenarios_on = res_off["scenarios"], res_on["scenarios"]
    rag_ctx_on = res_on.get("rag_context", {})
    grounded = [s for s in scenarios_on if s.get("source_citations")]
    by_source: dict[str, list[str]] = {}
    for s in grounded:
        for src in s["source_citations"]:
            by_source.setdefault(src, []).append(s.get("title", ""))
    key_insights = [
        f"{src}: grounded {len(titles)} scenario(s) — " + "; ".join(t for t in titles[:3])
        for src, titles in sorted(by_source.items())
    ]
    unused = sorted(set(rag_ctx_on.get("chunk_sources", [])) - set(by_source))
    if unused:
        key_insights.append("Retrieved but not cited: " + ", ".join(unused))

    def _set(res: dict, enabled: bool) -> RAGCompareSet:
        ctx = res.get("rag_context", {})
        return RAGCompareSet(
            scenarios=res["scenarios"], scenario_count=len(res["scenarios"]), rag_enabled=enabled,
            chunks_used=ctx.get("chunks_used", 0), chunk_sources=ctx.get("chunk_sources", []),
            chunks=ctx.get("chunks", []), has_stale=ctx.get("has_stale", False),
        )

    return RAGCompareResponse(
        requirement=body.requirement,
        target_url=body.target_url,
        rag_off=_set(res_off, False),
        rag_on=_set(res_on, True),
        comparison=RAGCompareDifference(
            baseline_count=len(scenarios_off),
            grounded_count=len(scenarios_on),
            added_count=len(scenarios_on) - len(scenarios_off),
            rag_added_titles=[s.get("title", "") for s in grounded],
            key_insights=key_insights,
        ),
    )


@router.post(
    "/api/v1/rag/reset",
    dependencies=[Depends(require_admin)],
)
def rag_reset():
    """POST /api/v1/rag/reset — reset the vector store (admin only). Destructive!"""
    from rag.vector_store import get_vector_store
    return get_vector_store().reset()


# ══════════════════════════════════════════════════════════════════
#  PHASE 4 — Regression Agent, Metrics & Mutation Endpoints (FR18, §8)
# ══════════════════════════════════════════════════════════════════

def _generate_regression_for_bug(bug: BugReport, db: Session) -> dict:
    """FR18: replay the failing test's plan as a regression test (awaits human approval)."""
    inv = db.query(Investigation).filter(Investigation.id == bug.investigation_id).first()
    execution = db.query(Execution).filter(Execution.id == inv.execution_id).first() if inv else None
    tc = db.query(TestCase).filter(TestCase.id == execution.test_case_id).first() if execution else None
    if tc is None:
        raise _err(409, "regression_unavailable", "The failing test case for this bug no longer exists.")
    scenario = db.query(Scenario).filter(Scenario.id == tc.scenario_id).first()
    run = db.query(TestRun).filter(TestRun.id == bug.test_run_id).first()

    kwargs = dict(
        bug_report={"id": bug.id, "title": bug.title, "severity": bug.severity,
                    "suggested_owner": bug.suggested_owner, "owner_source": bug.owner_source},
        investigation={"failure_category": inv.failure_category if inv else None},
        execution={"error_message": execution.error_message if execution else ""},
        original_plan=tc.plan,
        generation_url=tc.generation_url or (run.target_url if run else None),
        scenario_title=scenario.title if scenario else tc.title,
    )
    try:
        result = supervisor.run_step(
            db, test_run_id=bug.test_run_id, step="regression_generation", subject_id=bug.id,
            fn=lambda: regression_agent.run(**kwargs), permanent=(RegressionGenerationError,), escalate=False,
        )
    except StepFailed as exc:
        raise _err(409, "regression_unavailable", str(exc.cause or exc))

    reg_test = RegressionTest(
        bug_report_id=bug.id,
        test_run_id=bug.test_run_id,
        title=result["title"],
        framework=result["framework"],
        test_code=result["test_code"],
        selectors=result["selectors"],
        file_path=result["file_path"],
        suggested_owner=result["suggested_owner"],
        owner_source=result["owner_source"],
        status="pending_approval",
    )
    db.add(reg_test)
    db.commit()
    db.refresh(reg_test)
    return RegressionTestOut.model_validate(reg_test).model_dump()


@router.get("/api/v1/regression-tests")
def list_regression_tests(db: Session = Depends(get_db)):
    """GET /api/v1/regression-tests — list all regression tests (FR18)."""
    tests = db.query(RegressionTest).order_by(RegressionTest.created_at.desc()).all()
    return [RegressionTestOut.model_validate(t) for t in tests]


@router.get("/api/v1/regression-tests/{rt_id}")
def get_regression_test(rt_id: str, db: Session = Depends(get_db)):
    """GET /api/v1/regression-tests/{id} — regression test detail."""
    rt = db.query(RegressionTest).filter(RegressionTest.id == rt_id).first()
    if not rt:
        raise _err(404, "not_found", "Regression test not found")
    return RegressionTestOut.model_validate(rt)


@router.post("/api/v1/regression-tests/{rt_id}/approve")
def approve_regression_test(rt_id: str, body: RegressionApproveRequest, db: Session = Depends(get_db)):
    """Human approval adds a generated regression test to the suite (PRD §6)."""
    rt = db.query(RegressionTest).filter(RegressionTest.id == rt_id).first()
    if not rt:
        raise _err(404, "not_found", "Regression test not found")
    if not (body.approved_by or "").strip():
        raise _err(422, "bad_request", "'approved_by' is required.")
    rt.status = "approved" if body.approve else "rejected"
    rt.approved_by = body.approved_by.strip()
    rt.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rt)
    return RegressionTestOut.model_validate(rt)


@router.post(
    "/api/v1/regression-tests/{rt_id}/execute",
    dependencies=[Depends(require_auth_outside_localhost)],
)
def execute_regression_test(rt_id: str, body: RegressionExecuteRequest, db: Session = Depends(get_db)):
    """POST /api/v1/regression-tests/{id}/execute — run an approved regression test (FR8, FR18)."""
    rt = db.query(RegressionTest).filter(RegressionTest.id == rt_id).first()
    if not rt:
        raise _err(404, "not_found", "Regression test not found")
    if rt.status != "approved":
        raise _err(409, "not_approved", "Regression tests must be approved before they run as part of the suite.")

    run = db.query(TestRun).filter(TestRun.id == rt.test_run_id).first() if rt.test_run_id else None
    target_url = body.target_url or (run.target_url if run and run.target_url else None)
    if not target_url or not validate_target_url(target_url, db=db):
        _raise_disallowed_url(target_url, db)
    if not rt.file_path:
        raise _err(400, "bad_request", "Regression test has no file on disk.")

    file_path = rt.file_path
    try:
        result = supervisor.run_step(
            db, test_run_id=rt.test_run_id, step="regression_execution", subject_id=rt.id,
            fn=lambda: run_test_file(test_file_path=file_path, target_url=target_url, max_retries=body.max_retries),
            timeout=_execution_step_timeout(body.max_retries), retries=0, escalate=False,
        )
    except StepFailed as exc:
        raise _step_error(exc)

    rt.last_run_status = "passed" if result["status"] == "passed" else "failed"
    rt.last_run_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rt)
    return {"regression_test": RegressionTestOut.model_validate(rt), "execution": result}


# ── Mutation testing (PRD §8.2) ─────────────────────────────────

@router.post(
    "/api/v1/mutations/run",
    status_code=202,
    dependencies=[Depends(require_auth_outside_localhost)],
)
def start_mutation_campaign(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Start an automated mutation campaign against the bundled target app."""
    if db.query(MutationCampaign).filter(MutationCampaign.status == "running").first():
        raise _err(409, "conflict", "A mutation campaign is already running.")
    from execution.mutation import target_app_test_cases
    if not target_app_test_cases(db):
        raise _err(409, "no_tests",
                   f"No approved generated tests target the bundled app ({settings.TARGET_APP_ORIGIN}). "
                   "Generate and approve tests against it first.")
    campaign = MutationCampaign(status="running")
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    from execution.mutation import run_campaign
    session_factory = sessionmaker(bind=db.get_bind(), autocommit=False, autoflush=False)
    background_tasks.add_task(run_campaign, session_factory, campaign.id)
    return MutationCampaignOut.model_validate(campaign)


@router.get("/api/v1/mutations/campaigns")
def list_mutation_campaigns(db: Session = Depends(get_db)):
    rows = db.query(MutationCampaign).order_by(MutationCampaign.started_at.desc()).all()
    return [MutationCampaignOut.model_validate(r) for r in rows]


@router.get("/api/v1/mutations")
def list_mutation_results(campaign_id: str | None = None, db: Session = Depends(get_db)):
    """GET /api/v1/mutations — mutant outcomes (latest completed campaign by default)."""
    if campaign_id is None:
        latest = _latest_campaign(db)
        campaign_id = latest.id if latest else None
    if campaign_id is None:
        return []
    rows = db.query(MutationResult).filter(MutationResult.campaign_id == campaign_id).order_by(MutationResult.mutant_id).all()
    return [MutationResultOut.model_validate(r) for r in rows]


def _latest_campaign(db: Session) -> MutationCampaign | None:
    return (
        db.query(MutationCampaign).filter(MutationCampaign.status == "completed")
        .order_by(MutationCampaign.finished_at.desc()).first()
    )


# ── Metrics Endpoints (PRD §8) ─────────────────────────────────

@router.get("/api/v1/metrics", response_model=AllMetrics)
def get_all_metrics(db: Session = Depends(get_db)):
    """GET /api/v1/metrics — combined metrics dashboard (all measured, nothing seeded)."""
    return AllMetrics(
        coverage=_compute_coverage(db),
        accuracy=_compute_accuracy(db),
        false_positive=_compute_false_positive(db),
        time_to_diagnosis=_compute_time_to_diagnosis(db),
        mutation_score=_compute_mutation_score(db),
    )


@router.get("/api/v1/metrics/coverage", response_model=CoverageMetrics)
def get_coverage_metrics(db: Session = Depends(get_db)):
    return _compute_coverage(db)


@router.get("/api/v1/metrics/accuracy", response_model=AccuracyMetrics)
def get_accuracy_metrics(db: Session = Depends(get_db)):
    return _compute_accuracy(db)


@router.get("/api/v1/metrics/false-positive-rate", response_model=FalsePositiveMetrics)
def get_false_positive_metrics(db: Session = Depends(get_db)):
    return _compute_false_positive(db)


@router.get("/api/v1/metrics/time-to-diagnosis", response_model=TimeToDiagnosisMetrics)
def get_time_to_diagnosis_metrics(db: Session = Depends(get_db)):
    return _compute_time_to_diagnosis(db)


@router.get("/api/v1/metrics/mutation-score", response_model=MutationScoreMetrics)
def get_mutation_score_metrics(db: Session = Depends(get_db)):
    return _compute_mutation_score(db)


def _compute_coverage(db: Session) -> CoverageMetrics:
    """% of scenarios whose latest execution passed (PRD §8.1)."""
    total_scenarios = db.query(Scenario).count()
    tcs = db.query(TestCase).all()
    scenarios_with_tc = len({tc.scenario_id for tc in tcs if tc.scenario_id})
    sc_by_tc = {tc.id: tc.scenario_id for tc in tcs}
    latest: dict[str, str] = {}
    for e in db.query(Execution).order_by(Execution.created_at).all():
        latest[e.test_case_id] = e.status
    passing = {sc_by_tc.get(tc) for tc, s in latest.items() if s == "passed" and sc_by_tc.get(tc)}
    rate = len(passing) / total_scenarios if total_scenarios else 0.0
    return CoverageMetrics(
        total_scenarios=total_scenarios,
        scenarios_with_test_cases=scenarios_with_tc,
        scenarios_with_passing_execution=len(passing),
        coverage_rate=round(rate, 4),
    )


def _compute_accuracy(db: Session) -> AccuracyMetrics:
    """Root-cause accuracy vs confidence (PRD §8.3), from human verdicts only."""
    invs = db.query(Investigation).all()
    reviewed = [i for i in invs if i.was_correct is not None]
    correct = [i for i in reviewed if i.was_correct is True]
    incorrect = [i for i in reviewed if i.was_correct is False]
    return AccuracyMetrics(
        total_investigations=len(invs),
        reviewed_count=len(reviewed),
        correct_count=len(correct),
        incorrect_count=len(incorrect),
        accuracy_rate=round(len(correct) / len(reviewed), 4) if reviewed else 0.0,
        avg_confidence_correct=round(sum(i.confidence_score for i in correct) / len(correct), 2) if correct else 0.0,
        avg_confidence_incorrect=round(sum(i.confidence_score for i in incorrect) / len(incorrect), 2) if incorrect else 0.0,
        data_points=[
            AccuracyVsConfidence(investigation_id=i.id, confidence_score=i.confidence_score, was_correct=i.was_correct,
                                 source=i.source, failure_category=i.failure_category)
            for i in invs
        ],
    )


def _compute_false_positive(db: Session) -> FalsePositiveMetrics:
    """% of DECIDED bug reports that developers rejected (PRD §8.4). Drafts are excluded."""
    bugs = db.query(BugReport).all()
    counts = {s: sum(1 for b in bugs if b.status == s) for s in ("draft", "approved", "rejected", "fixed")}
    decided = counts["approved"] + counts["rejected"] + counts["fixed"]
    return FalsePositiveMetrics(
        total_bug_reports=len(bugs),
        approved_count=counts["approved"],
        rejected_count=counts["rejected"],
        fixed_count=counts["fixed"],
        draft_count=counts["draft"],
        decided_count=decided,
        false_positive_rate=round(counts["rejected"] / decided, 4) if decided else 0.0,
    )


def _compute_time_to_diagnosis(db: Session) -> TimeToDiagnosisMetrics:
    """
    PRD §8.5: failure → human-approved root cause (investigation reviewed with was_correct=True).
    Also reports the automated part (failure → agent diagnosis) separately.
    """
    entries, automated = [], []
    for inv in db.query(Investigation).all():
        ex = db.query(Execution).filter(Execution.id == inv.execution_id).first()
        failed_at = (ex.finished_at or ex.created_at) if ex else None
        if not failed_at:
            continue
        if inv.created_at:
            automated.append(max(0.0, (_aware(inv.created_at) - _aware(failed_at)).total_seconds()))
        if inv.was_correct is True and inv.reviewed_at:
            entries.append({
                "execution_id": ex.id,
                "investigation_id": inv.id,
                "time_seconds": round(max(0.0, (_aware(inv.reviewed_at) - _aware(failed_at)).total_seconds()), 2),
            })
    baseline = settings.MANUAL_TRIAGE_BASELINE_SECONDS
    out = TimeToDiagnosisMetrics(
        manual_baseline_seconds=baseline,
        automated_count=len(automated),
        automated_median_seconds=round(statistics.median(automated), 2) if automated else 0.0,
    )
    if entries:
        times = [e["time_seconds"] for e in entries]
        out.total_diagnosed = len(entries)
        out.avg_time_seconds = round(sum(times) / len(times), 2)
        out.min_time_seconds = round(min(times), 2)
        out.max_time_seconds = round(max(times), 2)
        out.median_time_seconds = round(statistics.median(times), 2)
        out.entries = entries
    return out


def _aware(dt: datetime) -> datetime:
    """Stored timestamps are UTC; SQLite drops tzinfo, so restore it."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    """ISO-8601 UTC with explicit offset (MET-14)."""
    return _aware(dt).isoformat() if dt else None


def _compute_mutation_score(db: Session) -> MutationScoreMetrics:
    """Mutation score from the latest completed automated campaign (PRD §8.2)."""
    campaign = _latest_campaign(db)
    if not campaign:
        return MutationScoreMetrics()
    total = campaign.killed + campaign.survived
    return MutationScoreMetrics(
        total_mutants=total,
        caught_count=campaign.killed,
        missed_count=campaign.survived,
        mutation_score=round(campaign.killed / total, 4) if total else 0.0,
        campaign_id=campaign.id,
        test_case_count=campaign.test_case_count,
        measured_at=campaign.finished_at,
    )
