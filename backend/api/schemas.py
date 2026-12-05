from __future__ import annotations
"""
Pydantic v2 schemas for API request/response validation.
Maps to CONTRACT.md shapes.
"""

import os
from pydantic import BaseModel, Field, field_validator, model_validator
from datetime import datetime


def _sanitize_rel_path(val: str | None, folder: str) -> str | None:
    """Ensure local host absolute drive paths are never exposed in API responses (NFR-17)."""
    if not val:
        return val
    norm = val.replace("\\", "/")
    if norm.startswith(f"{folder}/"):
        return norm
    # Keep mock/non-windows paths untouched if they don't carry drive letters
    if len(norm) >= 2 and norm[1] == ":" or "/" in norm:
        return f"{folder}/{os.path.basename(norm)}"
    return f"{folder}/{norm}"


# ── Request Schemas ────────────────────────────────────────────────

class RequirementCreate(BaseModel):
    requirement: str = Field(..., min_length=10, max_length=20000, description="Natural-language requirement text")
    target_url: str | None = Field(None, description="Target staging URL (must be in allow-list)")
    rag_enabled: bool = Field(True, description="Whether to ground requirement with RAG context")

    @field_validator("requirement", mode="before")
    @classmethod
    def _strip(cls, v):
        # Whitespace never counts toward the minimum length
        return v.strip() if isinstance(v, str) else v


class ClarifyRequest(BaseModel):
    """POST /requirements/{id}/clarify — answer clarifying questions (FR2)."""
    answers: list[str] | None = Field(None, description="Answers corresponding to clarifying questions")
    clarification: str | None = Field(None, description="Freeform clarification text")
    rag_enabled: bool = Field(True, description="Whether to ground resumed generation with RAG context")


class ScenarioUpdate(BaseModel):
    title: str | None = None
    category: str | None = None
    description: str | None = None
    preconditions: list[str] | None = None
    steps: list[dict] | None = None
    priority: str | None = None
    is_approved: bool | None = None


class TestCaseGenerateRequest(BaseModel):
    test_run_id: str = Field(..., description="ID of the test run with approved scenarios")
    target_url: str = Field(..., description="URL to inspect for DOM-grounded selectors (FR5)")
    framework: str = Field("playwright", description="Test framework to generate for")


class ExecutionCreate(BaseModel):
    test_case_id: str = Field(..., description="ID of the test case to execute")
    target_url: str = Field(..., description="Must be in ALLOWED_TEST_ENVIRONMENTS (FR8)")
    max_retries: int = Field(2, ge=0, le=5, description="Auto-retry count before reporting failure (FR9)")


class ScenarioApproveBatch(BaseModel):
    scenario_ids: list[str] = Field(..., description="List of scenario IDs to approve")
    live_scenario_id: str | None = Field(None, description="Scenario whose test runs live (default: first approved)")
    auto_run: bool = Field(False, description="Chain approval -> generation -> execution in the background")
    target_url: str | None = Field(None, description="Target for auto_run (defaults to the run's target_url)")
    max_retries: int = Field(2, ge=0, le=5, description="Auto-retry count for auto_run")


class RunExecuteRequest(BaseModel):
    target_url: str | None = Field(None, description="Target staging URL (must be in allow-list)")
    max_retries: int = Field(2, ge=0, le=5, description="Auto-retry count")


# ── Response Schemas ───────────────────────────────────────────────

class ScenarioOut(BaseModel):
    id: str
    test_run_id: str
    title: str
    category: str
    description: str | None = None
    preconditions: list[str] = []
    steps: list[dict] = []
    priority: str = "medium"
    is_approved: bool = False
    watch_live: bool = False

    @field_validator("watch_live", mode="before")
    @classmethod
    def _null_is_false(cls, v):
        # rows created before the column existed hold NULL
        return bool(v)
    source_citations: list[str] | None = []
    rag_grounded: bool | None = False
    created_at: datetime

    model_config = {"from_attributes": True}


class TestRunOut(BaseModel):
    id: str
    requirement: str = Field(alias="requirement_text")
    target_url: str | None = None
    status: str
    clarifying_questions: list[dict] = []
    scenario_count: int = 0
    pass_count: int = 0
    fail_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}


class TestCaseOut(BaseModel):
    id: str
    test_run_id: str
    scenario_id: str
    title: str
    framework: str
    test_code: str
    selectors: list[dict] = []
    file_path: str | None = None
    status: str
    plan: dict | None = None
    generation_url: str | None = None
    generation_context: dict | None = None
    created_at: datetime

    @field_validator("file_path", mode="before")
    @classmethod
    def sanitize_file_path(cls, v):
        return _sanitize_rel_path(v, "backend/generated_tests")

    model_config = {"from_attributes": True}


class ExecutionOut(BaseModel):
    id: str
    test_run_id: str
    test_case_id: str
    test_case_title: str | None = None
    target_url: str
    status: str
    duration_ms: int | None = None
    retry_count: int = 0
    flakiness_score: float = 0.0
    attempts: list[dict] = []
    console_logs: list[dict] = []
    network_log: list[dict] = []
    page_url: str | None = None
    page_title: str | None = None
    error_message: str | None = None
    logs: str | None = None
    screenshot_path: str | None = None
    screenshot_url: str | None = None
    created_at: datetime

    @field_validator("screenshot_path", mode="before")
    @classmethod
    def sanitize_screenshot_path(cls, v):
        return _sanitize_rel_path(v, "screenshots")

    model_config = {"from_attributes": True}


# ── Phase 2: Investigation Schemas ─────────────────────────────

class InvestigationCreate(BaseModel):
    execution_id: str = Field(..., description="ID of the failed execution to investigate")


class InvestigationOut(BaseModel):
    id: str
    execution_id: str
    test_run_id: str
    root_cause: str
    confidence_score: int = 0
    evidence_citations: list[str] = []
    source: str = "rule"
    failure_category: str | None = None
    suggested_action: str | None = None
    needs_human_review: bool = False
    human_review_reason: str | None = None
    rule_id: str | None = None
    confidence_basis: dict | None = None
    console_logs: list | None = None
    was_correct: bool | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    logs_analyzed: str | None = None
    screenshot_analyzed: str | None = None
    network_trace: dict | None = None
    status: str = "completed"
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Phase 2: Bug Report Schemas ────────────────────────────────

class BugReportCreate(BaseModel):
    investigation_id: str = Field(..., description="ID of the investigation to generate a bug report from")


class BugReportUpdate(BaseModel):
    """PATCH /bug-reports/{id} — approve, reject, or edit a draft (FR17)."""
    status: str | None = Field(None, description="draft | approved | rejected")
    approved_by: str | None = None
    title: str | None = None
    severity: str | None = None
    steps_to_reproduce: list[dict | str] | None = None
    expected_behavior: str | None = None
    actual_behavior: str | None = None


class BugReportOut(BaseModel):
    id: str
    investigation_id: str
    test_run_id: str
    title: str
    severity: str = "medium"
    environment: str | None = None
    steps_to_reproduce: list[dict | str] = []
    expected_behavior: str | None = None
    actual_behavior: str | None = None
    root_cause: str | None = None
    evidence: list[dict] = []
    suggested_owner: str | None = None
    suggested_team: str | None = None
    owner_source: str = "OWNERS.yaml"
    status: str = "draft"
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def populate_team(self):
        if not self.suggested_team and self.suggested_owner:
            self.suggested_team = self.suggested_owner
        return self

    model_config = {"from_attributes": True}


# ── Phase 2: Flakiness ─────────────────────────────────────────

class FlakeRateOut(BaseModel):
    test_case_id: str
    test_case_title: str
    total_executions: int
    passed: int
    failed: int
    flake_rate: float = Field(description="0.0 = stable, 1.0 = maximally flaky")
    total_attempts: int = 0
    passed_on_retry: int = 0
    reliable: bool = False
    min_samples: int = 0


# ── Phase 3: RAG Schemas ───────────────────────────────────────

class RAGQueryRequest(BaseModel):
    query: str = Field(..., min_length=3, description="Natural-language query for the knowledge base")
    top_k: int = Field(5, ge=1, le=20, description="Number of results to return")
    doc_type: str | None = Field(None, description="Filter by doc type: app_flow, coding_standards, past_bug")


class RAGChunkOut(BaseModel):
    content: str
    source: str
    doc_type: str | None = None
    score: float = 0.0
    is_stale: bool = False
    staleness_warning: str | None = None


class RAGQueryResponse(BaseModel):
    query: str
    chunks: list[RAGChunkOut] = []
    total_in_collection: int = 0
    has_stale: bool = False


class RAGIngestResponse(BaseModel):
    files_processed: int = 0
    documents_indexed: int = 0
    total_chunks: int = 0
    collection_size: int = 0
    corpus_dir: str = ""

    @model_validator(mode="after")
    def sync_docs(self):
        if not self.documents_indexed and self.files_processed:
            self.documents_indexed = self.files_processed
        elif not self.files_processed and self.documents_indexed:
            self.files_processed = self.documents_indexed
        return self


class RAGDocumentStatus(BaseModel):
    source: str
    filename: str
    doc_type: str = "general"
    applies_to: str = "*"
    chunk_count: int = 0
    ingested_at: str | None = None
    build_version: str = "1.0.0"
    is_stale: bool = False
    staleness_warning: str | None = None


class RAGStatusResponse(BaseModel):
    collection_size: int = 0
    build_version: str = ""
    corpus_dir: str = ""
    corpus_files: list[str] = []
    documents: list[RAGDocumentStatus] = []


class RAGCompareRequest(BaseModel):
    requirement: str = Field(..., min_length=5, description="Requirement to analyze")
    target_url: str | None = Field(None, description="Optional target staging URL")


class RAGCompareSet(BaseModel):
    scenarios: list[dict] = []
    scenario_count: int = 0
    rag_enabled: bool = True
    chunks_used: int = 0
    chunk_sources: list[str] = []
    chunks: list[dict] = []
    has_stale: bool = False


class RAGCompareDifference(BaseModel):
    baseline_count: int = 0
    grounded_count: int = 0
    added_count: int = 0
    rag_added_titles: list[str] = []
    key_insights: list[str] = []


class RAGCompareResponse(BaseModel):
    requirement: str
    target_url: str | None = None
    rag_off: RAGCompareSet
    rag_on: RAGCompareSet
    comparison: RAGCompareDifference
    key_insights: list[str] = []

    @model_validator(mode="after")
    def sync_insights(self):
        if not self.key_insights and self.comparison and self.comparison.key_insights:
            self.key_insights = self.comparison.key_insights
        return self


# ── Phase 4: Regression Test Schemas ───────────────────────────

class RegressionExecuteRequest(BaseModel):
    target_url: str | None = Field(None, description="Target staging URL (must be in allow-list)")
    max_retries: int = Field(2, ge=0, le=5)


class AllowedEnvironmentCreate(BaseModel):
    url: str = Field(..., min_length=4, description="Target origin or URL to authorize")
    label: str | None = Field(None, max_length=200, description="Optional friendly label")
    added_by: str | None = Field(None, max_length=200, description="Optional author")


class AllowedEnvironmentOut(BaseModel):
    id: str
    origin: str
    label: str | None = None
    added_by: str | None = None
    source: str = "ui"
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class RegressionTestOut(BaseModel):
    id: str
    bug_report_id: str
    test_run_id: str
    title: str
    framework: str = "playwright"
    test_code: str
    selectors: list[dict] = []
    file_path: str | None = None
    suggested_owner: str | None = None
    owner_source: str = "OWNERS.yaml"
    status: str = "pending_approval"
    approved_by: str | None = None
    approved_at: datetime | None = None
    last_run_status: str | None = None
    last_run_at: datetime | None = None
    created_at: datetime

    @field_validator("file_path", mode="before")
    @classmethod
    def sanitize_file_path(cls, v):
        return _sanitize_rel_path(v, "backend/generated_tests")

    model_config = {"from_attributes": True}


# ── Phase 4: Investigation Update (was_correct) ───────────────

class InvestigationUpdate(BaseModel):
    """PATCH /investigations/{id} — set was_correct for accuracy tracking."""
    was_correct: bool | None = Field(None, description="Human verdict: was the root cause correct?")
    reviewed_by: str | None = Field(None, max_length=200, description="Reviewer name (required with a verdict)")


class RegressionApproveRequest(BaseModel):
    approved_by: str = Field(..., min_length=1, max_length=200)
    approve: bool = Field(True, description="True = add to suite, False = reject")


class InvestigationOutV2(BaseModel):
    """Extended investigation output with was_correct field for Phase 4."""
    id: str
    execution_id: str
    test_run_id: str
    root_cause: str
    confidence_score: int = 0
    evidence_citations: list[str] = []
    source: str = "rule"
    failure_category: str | None = None
    suggested_action: str | None = None
    needs_human_review: bool = False
    human_review_reason: str | None = None
    rule_id: str | None = None
    confidence_basis: dict | None = None
    console_logs: list | None = None
    was_correct: bool | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    logs_analyzed: str | None = None
    screenshot_analyzed: str | None = None
    network_trace: dict | None = None
    status: str = "completed"
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Phase 4: Mutation Result Schemas ───────────────────────────

class MutationCampaignOut(BaseModel):
    id: str
    status: str
    test_case_count: int = 0
    total_mutants: int = 0
    killed: int = 0
    survived: int = 0
    baseline_passed: bool | None = None
    error: str | None = None
    started_at: datetime
    finished_at: datetime | None = None

    model_config = {"from_attributes": True}


class MutationResultOut(BaseModel):
    id: str
    campaign_id: str | None = None
    operator: str | None = None
    file: str | None = None
    line: int | None = None
    mutant_id: str
    test_case_id: str | None = None
    description: str | None = None
    caught: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Phase 4: Metrics Schemas (PRD §8) ─────────────────────────

class CoverageMetrics(BaseModel):
    """Coverage rate: % of scenarios with a passing generated automation."""
    total_scenarios: int = 0
    scenarios_with_test_cases: int = 0
    scenarios_with_passing_execution: int = 0
    coverage_rate: float = 0.0  # 0.0–1.0


class AccuracyVsConfidence(BaseModel):
    """Root-cause accuracy vs confidence data point."""
    investigation_id: str
    confidence_score: int
    was_correct: bool | None = None
    source: str = "rule"
    failure_category: str | None = None


class AccuracyMetrics(BaseModel):
    """Root-cause accuracy vs confidence aggregate."""
    total_investigations: int = 0
    reviewed_count: int = 0
    correct_count: int = 0
    incorrect_count: int = 0
    accuracy_rate: float = 0.0  # among reviewed
    avg_confidence_correct: float = 0.0
    avg_confidence_incorrect: float = 0.0
    data_points: list[AccuracyVsConfidence] = []


class FalsePositiveMetrics(BaseModel):
    """False-positive rate: % of bug reports marked rejected."""
    total_bug_reports: int = 0
    approved_count: int = 0
    rejected_count: int = 0
    fixed_count: int = 0
    draft_count: int = 0
    decided_count: int = 0
    false_positive_rate: float = 0.0  # rejected / decided (approved + rejected + fixed)


class TimeToDiagnosisMetrics(BaseModel):
    """Time-to-diagnosis: timestamp delta between execution failure and investigation completion."""
    total_diagnosed: int = 0
    avg_time_seconds: float = 0.0
    min_time_seconds: float = 0.0
    max_time_seconds: float = 0.0
    median_time_seconds: float = 0.0
    entries: list[dict] = []  # [{execution_id, investigation_id, time_seconds}]
    # failure -> automated diagnosis (agent only, before human review)
    automated_count: int = 0
    automated_median_seconds: float = 0.0
    # optional configured manual-triage baseline (MANUAL_TRIAGE_BASELINE_SECONDS); None = not configured
    manual_baseline_seconds: float | None = None


class MutationScoreMetrics(BaseModel):
    """Mutation score: % of mutants caught by the test suite."""
    total_mutants: int = 0
    caught_count: int = 0
    missed_count: int = 0
    mutation_score: float = 0.0  # caught / total
    campaign_id: str | None = None
    test_case_count: int = 0
    measured_at: datetime | None = None


class AllMetrics(BaseModel):
    """Combined metrics dashboard response."""
    coverage: CoverageMetrics
    accuracy: AccuracyMetrics
    false_positive: FalsePositiveMetrics
    time_to_diagnosis: TimeToDiagnosisMetrics
    mutation_score: MutationScoreMetrics
