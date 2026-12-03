from __future__ import annotations
"""
Requirement Agent (PRD §3.1 — FR1, FR2, FR19, FR20)

Turns a natural-language requirement into structured test scenarios
(functional / negative / boundary / security) using the LLM router,
grounded in knowledge-base documents scoped to the target under test.

FR2 ambiguity handling has two layers:
  1. a deterministic whole-word check for vague, untestable wording
  2. the LLM itself reports underspecified behaviour (missing rules/limits)
When either finds ambiguity, clarifying questions are returned and NO
scenarios are produced until the user answers them.

There is no template fallback: if no LLM provider is reachable the agent
raises LLMRouterError and the API reports the outage.
"""

import logging
import re

from llm.redactor import truncate_for_llm
from llm.router import get_llm_router
from llm.schemas import RequirementAnalysisLLM
from rag.retrieval import format_for_prompt, retrieve, summarize

logger = logging.getLogger(__name__)

# Vague wording that cannot be turned into a pass/fail assertion.
# Matched as whole words/phrases only (so "fetch" does not match "etc").
VAGUE_TERMS = [
    "should handle errors",
    "should work properly",
    "should be secure",
    "user friendly",
    "user-friendly",
    "and so on",
    "etc",
    "various",
    "appropriate",
    "appropriately",
    "easily",
    "better",
    "fast",
    "quickly",
    "good",
    "properly",
    "intuitive",
    "seamless",
    "as needed",
    "if necessary",
]
_VAGUE_RES = [(t, re.compile(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", re.IGNORECASE)) for t in VAGUE_TERMS]


def detect_ambiguity(requirement: str) -> list[dict]:
    """FR2 layer 1: deterministic detection of vague, untestable wording."""
    questions = []
    for term, pattern in _VAGUE_RES:
        if pattern.search(requirement or ""):
            questions.append({
                "question": f"The requirement says '{term}'. What exact, observable behaviour or limit is expected?",
                "context": f"'{term}' cannot be turned into a pass/fail assertion without concrete acceptance criteria.",
                "source": "rule",
            })
    return questions


_PROMPT = """You are a senior QA engineer. Analyse the requirement for the web application at {target}.

REQUIREMENT:
{requirement}

PROJECT KNOWLEDGE BASE (only documents for this application or general guidance):
{knowledge}

TASK:
{ambiguity_task}
Otherwise produce test scenarios covering these categories where they apply:
functional (happy path), negative (invalid input / error handling), boundary (limits, empty, max length),
security (injection, XSS, auth bypass — benign payloads only).

Rules:
- Base concrete details (field names, messages, test accounts, limits) ONLY on the requirement and the
  knowledge base above. Never invent credentials, URLs, or messages that are not given there.
- For every scenario, list in "sources" the knowledge-base source file names you relied on (empty if none).
- Each step has: order, action, expected.
- priority is one of critical, high, medium, low.

Return ONLY JSON: {{"ambiguities": [{{"question": "...", "context": "..."}}], "scenarios": [{{"title": "...", "category": "...", "description": "...", "preconditions": ["..."], "steps": [{{"order": 1, "action": "...", "expected": "..."}}], "priority": "...", "sources": ["..."]}}]}}"""

_AMBIGUITY_TASK = (
    "First decide whether the requirement is too underspecified to test reliably (e.g. missing validation "
    "rules, limits, expected messages, or which users/roles it applies to) AND the knowledge base does not "
    "answer it. If so, return those questions in \"ambiguities\" and an EMPTY \"scenarios\" list."
)
_NO_AMBIGUITY_TASK = (
    "The user has already answered clarifying questions (see 'Clarifications' in the requirement). "
    "Return an empty \"ambiguities\" list."
)


class RequirementAgent:
    """Translates natural-language requirements into structured test scenarios."""

    def run(
        self,
        requirement: str,
        rag_enabled: bool = True,
        skip_ambiguity: bool = False,
        target_url: str | None = None,
    ) -> dict:
        """
        Returns {"scenarios", "clarifying_questions", "used_llm", "llm_meta", "rag_context"}.
        Raises llm.router.LLMRouterError when no LLM provider can serve the request.
        """
        if not skip_ambiguity:
            questions = detect_ambiguity(requirement)
            if questions:
                return {
                    "scenarios": [],
                    "clarifying_questions": questions,
                    "used_llm": False,
                    "llm_meta": None,
                    "rag_context": summarize({"chunks": []}),
                }

        rag_context = retrieve(requirement, target_url=target_url) if rag_enabled else {
            "chunks": [], "has_stale": False, "rag_enabled": False,
        }
        prompt = _PROMPT.format(
            target=target_url or "the target application",
            requirement=truncate_for_llm(requirement, max_chars=3000),
            knowledge=format_for_prompt(rag_context["chunks"]) or "(none)",
            ambiguity_task=_NO_AMBIGUITY_TASK if skip_ambiguity else _AMBIGUITY_TASK,
        )
        parsed, meta = get_llm_router().complete_json(
            role="requirement",
            prompt=prompt,
            response_model=RequirementAnalysisLLM,
            temperature=0.2,
            max_tokens=3000,
        )
        logger.info(f"Requirement analysed via {meta['provider']}/{meta['model']}")

        if parsed.ambiguities and not skip_ambiguity:
            return {
                "scenarios": [],
                "clarifying_questions": [
                    {"question": a.question, "context": a.context, "source": "llm"} for a in parsed.ambiguities
                ],
                "used_llm": True,
                "llm_meta": meta,
                "rag_context": summarize(rag_context),
            }

        retrieved_sources = {c["source"] for c in rag_context["chunks"]}
        scenarios = []
        for s in parsed.scenarios:
            item = s.model_dump()
            # Keep only citations of documents that were actually retrieved
            cited = [src for src in item.pop("sources", []) if src in retrieved_sources]
            item["source_citations"] = cited
            item["rag_grounded"] = bool(cited)
            scenarios.append(item)

        return {
            "scenarios": scenarios,
            "clarifying_questions": [],
            "used_llm": True,
            "llm_meta": meta,
            "rag_context": summarize(rag_context),
        }
