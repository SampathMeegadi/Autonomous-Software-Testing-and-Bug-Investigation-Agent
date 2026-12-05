from __future__ import annotations
"""Pydantic schemas for strict validation of structured LLM responses."""

from typing import Literal
from pydantic import BaseModel, Field


class ScenarioStepLLM(BaseModel):
    order: int = 1
    action: str
    expected: str


class ScenarioItemLLM(BaseModel):
    title: str = Field(..., min_length=1)
    category: Literal["functional", "negative", "boundary", "security"] = "functional"
    description: str = ""
    preconditions: list[str] = Field(default_factory=list)
    steps: list[ScenarioStepLLM] = Field(default_factory=list)
    priority: Literal["critical", "high", "medium", "low"] = "medium"
    # Knowledge-base sources (file names) this scenario is grounded in, if any
    sources: list[str] = Field(default_factory=list)


class ScenarioListLLM(BaseModel):
    scenarios: list[ScenarioItemLLM] = Field(default_factory=list)


class AmbiguityLLM(BaseModel):
    question: str = Field(..., min_length=5)
    context: str = ""


class RequirementAnalysisLLM(BaseModel):
    """FR1 + FR2 in one call: either clarifying questions, or scenarios."""
    ambiguities: list[AmbiguityLLM] = Field(default_factory=list)
    scenarios: list[ScenarioItemLLM] = Field(default_factory=list)


class InvestigationLLM(BaseModel):
    root_cause: str = Field(..., min_length=1)
    confidence_score: int = Field(50, ge=0, le=100)
    evidence_citations: list[str] = Field(default_factory=list)
    failure_category: str = "llm_classified"
    suggested_action: str = "Review manually"


class LocatorStrategyLLM(BaseModel):
    by: Literal["id", "name", "css", "xpath", "link_text", "tag"] = "css"
    value: str = Field(..., min_length=1)


class TestActionStepLLM(BaseModel):
    action: Literal[
        "navigate",
        "type",
        "click",
        "select_by_value",
        "select_by_text",
        "wait_url_contains",
        "wait_visible",
        "assert_text_contains",
        "assert_text_not_contains",
        "assert_url_contains",
        "assert_element_present",
        "assert_value_equals",
        "assert_field_invalid",
    ]
    description: str = "element"
    strategies: list[LocatorStrategyLLM] = Field(default_factory=list)
    value: str | None = None
    timeout: int = Field(10, ge=1, le=30)


class GeneratedTestPlanLLM(BaseModel):
    steps: list[TestActionStepLLM] = Field(..., min_length=1)
    final_assertion_note: str = ""
