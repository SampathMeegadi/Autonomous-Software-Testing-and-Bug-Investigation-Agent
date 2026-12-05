from __future__ import annotations
"""
Investigation Agent (PRD §3.1 — FR11, FR12, FR13, FR14, FR19, FR20)

Diagnoses a failed execution from multiple evidence sources (FR11):
  - pytest output / error message
  - browser console messages captured at the moment of failure
  - network responses >= 400 and failed requests (performance log)
  - the page URL / title the browser was on when the test failed

Tier 1 — deterministic rules (FR13). Every rule is evaluated. Infrastructure
causes (connection, 5xx, SSL, auth, 404, JS errors) outrank the symptoms they
produce (missing elements, timeouts, assertion mismatches), so a 500 page that
also triggers "element not found" is diagnosed as a backend error.

Tier 2 — LLM reasoning when no rule matches. The LLM's evidence citations are
verified against the real evidence; fabricated citations are discarded.

Confidence (FR12/FR14) is not a constant per rule. It is computed from:
  evidence strength  (structured network/console evidence > log text)
  corroboration      (independent sources agreeing, consistent symptoms)
  conflicts          (competing root causes lower confidence)
and calibrated with human verdicts on past investigations from the same rule:
  confidence = 100 * (correct + s*K) / (reviewed + K),  K = prior weight
Below CONFIDENCE_THRESHOLD the result is flagged for mandatory human review.
"""

import logging
import re
from dataclasses import dataclass, field

from config.settings import settings
from llm.redactor import truncate_for_llm
from llm.router import LLMRouterError, get_llm_router
from llm.schemas import InvestigationLLM
from rag.retrieval import format_for_prompt, retrieve, summarize

logger = logging.getLogger(__name__)

PRIOR_WEIGHT = 4.0  # K: how many human verdicts the evidence-based prior is worth


@dataclass
class Evidence:
    """Normalized evidence for one failed execution."""
    error_message: str = ""
    logs: str = ""
    console: list[dict] = field(default_factory=list)
    network: list[dict] = field(default_factory=list)
    page_url: str | None = None
    page_title: str | None = None

    def text_lines(self) -> list[tuple[str, str]]:
        """(source, line) pairs for text matching."""
        out: list[tuple[str, str]] = []
        for src, blob in (("error", self.error_message), ("log", self.logs)):
            for line in (blob or "").splitlines():
                if line.strip():
                    out.append((src, line.strip()))
        for c in self.console:
            out.append(("console", f"{c.get('level', '')} {c.get('message', '')}".strip()))
        if self.page_title:
            out.append(("page", f"title: {self.page_title}"))
        return out

    def all_text(self) -> str:
        return "\n".join(line for _, line in self.text_lines()) + "\n" + "\n".join(
            _net_line(n) for n in self.network
        )

    def is_empty(self) -> bool:
        return not (self.error_message or self.logs or self.console or self.network)


def _net_line(n: dict) -> str:
    if n.get("type") == "http_error":
        return f"{n.get('method', '')} {n.get('url', '')} -> HTTP {n.get('status')} {n.get('status_text', '')}".strip()
    return f"{n.get('method', '')} {n.get('url', '')} -> {n.get('error', 'request failed')}".strip()


def _is_primary_resource(n: dict) -> bool:
    return (n.get("resource_type") or "").lower() in ("document", "xhr", "fetch", "")


# ── Rule definitions ────────────────────────────────────────────

@dataclass
class Match:
    rule: "Rule"
    citations: list[str]
    sources: set[str]
    detail: str = ""


@dataclass
class Rule:
    id: str
    name: str
    category: str
    kind: str            # "cause" (explains other symptoms) | "symptom"
    priority: int        # lower = evaluated as more fundamental
    base_strength: float
    root_cause: str      # may contain {detail}
    suggested_action: str
    text_patterns: list[str] = field(default_factory=list)
    network: str | None = None  # network predicate name

    def __post_init__(self):
        self._compiled = [re.compile(p, re.IGNORECASE) for p in self.text_patterns]

    def match(self, ev: Evidence) -> Match | None:
        citations: list[str] = []
        sources: set[str] = set()
        detail = ""
        if self.network:
            for n in ev.network:
                if _NETWORK_PREDICATES[self.network](n):
                    citations.append(f"[network] {_net_line(n)}")
                    sources.add("network")
                    detail = detail or _net_line(n)
        error_detail = ""
        for src, line in ev.text_lines():
            if any(p.search(line) for p in self._compiled):
                cite = f"[{src}] {line[:300]}"
                if cite not in citations:
                    citations.append(cite)
                    sources.add(src)
                    detail = detail or line[:200]
                    # pytest's "E   ..." lines describe the error; traceback code lines don't
                    if not error_detail and line.startswith("E "):
                        error_detail = line[1:].strip()[:200]
        if not citations:
            return None
        if error_detail and not detail.startswith(("GET", "POST", "PUT", "DELETE", "PATCH")):
            detail = error_detail
        if ev.page_url:
            detail = f"{detail} (page at failure: {ev.page_url})"
        return Match(self, citations[:10], sources, detail)


_NETWORK_PREDICATES = {
    "server_error": lambda n: n.get("type") == "http_error" and int(n.get("status") or 0) >= 500 and _is_primary_resource(n),
    "auth_error": lambda n: n.get("type") == "http_error" and int(n.get("status") or 0) in (401, 403) and _is_primary_resource(n),
    "not_found": lambda n: n.get("type") == "http_error" and int(n.get("status") or 0) == 404
        and (n.get("resource_type") or "").lower() == "document",
    "connection": lambda n: n.get("type") == "request_failed" and bool(re.search(
        r"ERR_(CONNECTION_(REFUSED|RESET|CLOSED|TIMED_OUT)|NAME_NOT_RESOLVED|ADDRESS_UNREACHABLE|INTERNET_DISCONNECTED)",
        n.get("error", ""))) and _is_primary_resource(n),
    "ssl": lambda n: n.get("type") == "request_failed"
        and bool(re.search(r"ERR_(CERT|SSL)_", n.get("error") or "")),
}

FAILURE_RULES: list[Rule] = [
    Rule("RULE-CONN", "Connection failure", "connection_error", "cause", 10, 0.8,
         "The target service could not be reached ({detail}). The environment is down, restarting, or unreachable.",
         "Check that the target environment is running and reachable from the test runner.",
         [r"ConnectionRefusedError", r"\bERR_CONNECTION_(REFUSED|RESET|CLOSED|TIMED_OUT)\b",
          r"\bERR_NAME_NOT_RESOLVED\b", r"Max retries exceeded with url"], network="connection"),
    Rule("RULE-5XX", "Server error (5xx)", "backend_error", "cause", 20, 0.85,
         "The application returned a server error: {detail}. This is a backend defect, not a test problem.",
         "Inspect server logs for the failing request; escalate to the owning backend team.",
         [r"\b50[0-4] (Internal Server Error|Bad Gateway|Service Unavailable|Gateway Timeout)\b", r"\bHTTP\s*5\d\d\b"],
         network="server_error"),
    Rule("RULE-SSL", "TLS/certificate error", "ssl_error", "cause", 30, 0.8,
         "A TLS/certificate error blocked the page: {detail}.",
         "Check the environment's certificate (expiry, hostname, trust chain).",
         [r"\bERR_CERT_[A-Z_]+\b", r"\bERR_SSL_[A-Z_]+\b", r"\bSSLError\b", r"certificate (has expired|verify failed|is not trusted)"],
         network="ssl"),
    Rule("RULE-AUTH", "Authentication/authorization rejected", "auth_failure", "cause", 40, 0.75,
         "The application rejected the request as unauthenticated/unauthorized: {detail}.",
         "Verify the test account, its permissions, and session handling for this flow.",
         [r"\b401 Unauthorized\b", r"\b403 Forbidden\b"], network="auth_error"),
    Rule("RULE-404", "Page not found", "page_not_found", "cause", 50, 0.75,
         "A page the test navigated to does not exist: {detail}. A route changed or a link is broken.",
         "Check whether the route was renamed/removed and update links or the test path.",
         [r"\b404 Not Found\b"], network="not_found"),
    Rule("RULE-JS", "Uncaught JavaScript error", "javascript_error", "cause", 60, 0.6,
         "The page threw a JavaScript error during the test: {detail}. The frontend may be broken.",
         "Reproduce in a browser with devtools open; fix the script error before re-running.",
         [r"^SEVERE .*(Uncaught|TypeError|ReferenceError|SyntaxError|RangeError)"]),
    Rule("RULE-ORIGIN", "Navigation left the approved origin", "navigation_left_target", "cause", 70, 0.8,
         "The browser left the allow-listed origin during the test: {detail}.",
         "Check for unexpected redirects (SSO, external links) in the application flow.",
         [r"TargetOriginError", r"left the allow-listed origin"]),
    Rule("RULE-TIMEOUT", "Timeout waiting for page/element", "timeout", "symptom", 80, 0.5,
         "The page or an expected element did not appear in time: {detail}.",
         "Check application responsiveness; if the element was renamed, update selectors.",
         [r"\bTimeoutException\b", r"timed out after \d+ seconds", r"Timed out receiving message from renderer",
          r"\bTimeout \d+ms exceeded\b", r"playwright\._impl\._errors\.TimeoutError"]),
    Rule("RULE-STALE", "Stale element reference", "selector_flaky", "symptom", 90, 0.55,
         "An element was re-rendered between lookup and interaction: {detail}.",
         "Re-locate the element right before interacting; this is usually test flakiness.",
         [r"StaleElementReferenceException", r"stale element reference"]),
    Rule("RULE-ELEMENT", "Element not found", "selector_failure", "symptom", 100, 0.55,
         "A UI element the test needs could not be located with any locator strategy: {detail}. "
         "The UI changed (renamed/removed element) or the page did not reach the expected state.",
         "Compare the failure screenshot with the expected page; update selectors if the UI changed intentionally.",
         [r"NoSuchElementException", r"Unable to locate element", r"\bCould not (click|type into)\b",
          r"Expected element not visible", r"Select not found", r"Assertion target not found", r"Input not found"]),
    Rule("RULE-ASSERT", "Behaviour differs from expectation", "assertion_failure", "symptom", 110, 0.5,
         "The application behaved differently than the scenario expects: {detail}.",
         "Decide whether the requirement/test expectation is outdated or the application has a bug.",
         [r"AssertionError: Expected", r"\bExpected .* (in text|URL containing|value)\b", r"^E\s+assert\s"]),
]


# ── Agent ───────────────────────────────────────────────────────

class InvestigationAgent:
    """Investigates test failures across multiple evidence sources."""

    def run(
        self,
        execution_id: str,
        error_message: str | None = None,
        logs: str | None = None,
        screenshot_path: str | None = None,
        requirement_text: str | None = None,
        console_logs: list[dict] | None = None,
        network_log: list[dict] | None = None,
        page_url: str | None = None,
        page_title: str | None = None,
        target_url: str | None = None,
        history: dict | None = None,
    ) -> dict:
        """
        Produce a root-cause analysis. `history` maps rule_id -> (correct, reviewed)
        from human verdicts and calibrates confidence.
        """
        ev = Evidence(error_message or "", logs or "", console_logs or [], network_log or [], page_url, page_title)
        history = history or {}

        if ev.is_empty():
            return self._finalize({
                "root_cause": "No error output, console messages or network data were captured for this failure.",
                "confidence_score": 0,
                "evidence_citations": [],
                "source": "none",
                "rule_id": None,
                "failure_category": "insufficient_data",
                "suggested_action": "Re-run the test; if it fails again, inspect the raw logs manually.",
                "confidence_basis": {"reason": "no evidence"},
            }, summarize({"chunks": []}))

        rag_context = retrieve(
            ev.error_message[:400] + " " + " ".join(_net_line(n) for n in ev.network[:3]),
            target_url=target_url or page_url,
            doc_types=["past_bug", "app_flow"],
        )

        matches = [m for m in (r.match(ev) for r in FAILURE_RULES) if m]
        if matches:
            result = self._from_rules(matches, history)
        else:
            result = self._from_llm(ev, requirement_text, rag_context, history)

        past = [c["source"] for c in rag_context.get("chunks", []) if c.get("doc_type") == "past_bug"]
        if past:
            result["suggested_action"] += f" Similar past bugs: {', '.join(sorted(set(past))[:3])}."
        if rag_context.get("has_stale"):
            stale = sorted({c["source"] for c in rag_context["chunks"] if c.get("is_stale")})
            result["rag_staleness_warning"] = (
                f"⚠️ Some knowledge-base context may be outdated: {', '.join(stale)}. Verify against the current build."
            )
        return self._finalize(result, summarize(rag_context))

    # ── Tier 1: rules ───────────────────────────────────────────

    def _from_rules(self, matches: list[Match], history: dict) -> dict:
        matches.sort(key=lambda m: m.rule.priority)
        primary = matches[0]
        causes = [m for m in matches if m.rule.kind == "cause"]
        conflicting = [m for m in causes if m is not primary and m.rule.category != primary.rule.category]
        symptoms = [m for m in matches if m.rule.kind == "symptom" and m is not primary]

        strength = primary.rule.base_strength
        basis = {"rule_id": primary.rule.id, "base_strength": primary.rule.base_strength, "adjustments": []}
        if len(primary.sources) >= 2:
            strength += 0.1
            basis["adjustments"].append(f"+0.10 corroborated by {sorted(primary.sources)}")
        if primary.rule.kind == "cause" and symptoms:
            strength += 0.05
            basis["adjustments"].append(f"+0.05 consistent downstream symptoms ({', '.join(m.rule.id for m in symptoms)})")
        if conflicting:
            strength -= 0.25
            basis["adjustments"].append(f"-0.25 competing causes ({', '.join(m.rule.id for m in conflicting)})")

        confidence, cal = _calibrate(strength, history.get(primary.rule.id))
        basis.update(cal)

        citations = list(primary.citations)
        for m in matches[1:]:
            for c in m.citations[:2]:
                if c not in citations:
                    citations.append(c)

        return {
            "root_cause": primary.rule.root_cause.format(detail=primary.detail or primary.rule.name),
            "confidence_score": confidence,
            "evidence_citations": citations[:10],
            "source": "rule",
            "rule_id": primary.rule.id,
            "rule_name": primary.rule.name,
            "failure_category": primary.rule.category,
            "suggested_action": primary.rule.suggested_action,
            "competing_causes": [m.rule.id for m in conflicting],
            "confidence_basis": basis,
        }

    # ── Tier 2: LLM ─────────────────────────────────────────────

    def _from_llm(self, ev: Evidence, requirement_text: str | None, rag_context: dict, history: dict) -> dict:
        network_text = "\n".join(_net_line(n) for n in ev.network) or "(none captured)"
        console_text = "\n".join(f"{c.get('level')} {c.get('message')}" for c in ev.console) or "(none captured)"
        prompt = (
            "You are a senior QA engineer diagnosing a failed automated UI test. No deterministic rule matched.\n\n"
            f"## Requirement under test\n{truncate_for_llm(requirement_text or 'Not available', 800)}\n\n"
            f"## Error\n{truncate_for_llm(ev.error_message or 'Not available', 1500)}\n\n"
            f"## Test output\n{truncate_for_llm(ev.logs or 'Not available', 2500)}\n\n"
            f"## Browser console at failure\n{truncate_for_llm(console_text, 1200)}\n\n"
            f"## Network errors at failure\n{truncate_for_llm(network_text, 1200)}\n\n"
            f"## Page at failure\nURL: {ev.page_url or 'unknown'}\nTitle: {ev.page_title or 'unknown'}\n\n"
            f"## Related knowledge (past bugs / app docs)\n{format_for_prompt(rag_context.get('chunks', [])) or '(none)'}\n\n"
            "Rules: cite ONLY lines copied verbatim from the evidence above in evidence_citations. "
            "If the evidence is insufficient, say so and give a low confidence_score.\n"
            'Return ONLY JSON: {"root_cause": "...", "confidence_score": 0-100, '
            '"evidence_citations": ["verbatim line", "..."], "failure_category": "...", "suggested_action": "..."}'
        )
        try:
            parsed, meta = get_llm_router().complete_json(
                role="investigation", prompt=prompt, response_model=InvestigationLLM,
                temperature=0.1, max_tokens=900,
            )
        except LLMRouterError as exc:
            logger.warning(f"LLM investigation unavailable: {exc}")
            return {
                "root_cause": "No deterministic rule matched this failure and no LLM provider is available "
                              "for open-ended diagnosis. Manual investigation is required.",
                "confidence_score": 0,
                "evidence_citations": [],
                "source": "none",
                "rule_id": None,
                "failure_category": "unclassified",
                "suggested_action": "Review the failure evidence manually. Consider adding a deterministic rule if this recurs.",
                "confidence_basis": {"reason": "llm_unavailable", "error": str(exc)[:300]},
            }

        haystack = _normalize(ev.all_text())
        verified = [c for c in parsed.evidence_citations if c.strip() and _normalize(c) in haystack]
        dropped = len(parsed.evidence_citations) - len(verified)
        cited_ratio = (len(verified) / len(parsed.evidence_citations)) if parsed.evidence_citations else 0.0
        strength = (parsed.confidence_score / 100.0) * (0.5 + 0.5 * cited_ratio)
        basis = {
            "rule_id": "LLM",
            "llm_self_reported": parsed.confidence_score,
            "citations_verified": len(verified),
            "citations_dropped_as_unverifiable": dropped,
            "llm": f"{meta.get('provider')}/{meta.get('model')}",
        }
        if not verified:
            strength = min(strength, 0.3)
            basis["cap"] = "no verifiable citations → capped at 0.30"
        confidence, cal = _calibrate(strength, history.get("LLM"))
        basis.update(cal)
        return {
            "root_cause": parsed.root_cause,
            "confidence_score": confidence,
            "evidence_citations": [f"[llm-cited] {c[:300]}" for c in verified][:10],
            "source": "llm",
            "rule_id": "LLM",
            "failure_category": parsed.failure_category,
            "suggested_action": parsed.suggested_action,
            "confidence_basis": basis,
        }

    # ── Confidence gate (FR14) ──────────────────────────────────

    @staticmethod
    def _finalize(result: dict, rag_summary: dict) -> dict:
        threshold = settings.CONFIDENCE_THRESHOLD
        conf = int(result.get("confidence_score", 0))
        result["confidence_score"] = conf
        if conf < threshold or result.get("competing_causes"):
            result["needs_human_review"] = True
            reason = f"Confidence {conf} is below the review threshold of {threshold}." if conf < threshold else ""
            if result.get("competing_causes"):
                reason = (reason + " Competing root causes were detected: " + ", ".join(result["competing_causes"]) + ".").strip()
            result["human_review_reason"] = reason
        else:
            result["needs_human_review"] = False
            result["human_review_reason"] = None
        rag_summary = dict(rag_summary)
        rag_summary.pop("chunks", None)
        result["rag_context"] = rag_summary
        return result


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _calibrate(strength: float, record: tuple[int, int] | None) -> tuple[int, dict]:
    """Blend the evidence-based prior with human verdicts for this rule."""
    s = max(0.05, min(0.95, strength))
    correct, reviewed = record if record else (0, 0)
    conf = 100.0 * (correct + s * PRIOR_WEIGHT) / (reviewed + PRIOR_WEIGHT)
    return int(round(conf)), {
        "evidence_strength": round(s, 3),
        "human_verdicts": {"correct": correct, "reviewed": reviewed},
        "prior_weight": PRIOR_WEIGHT,
    }
