from __future__ import annotations
"""
Secret & PII Redaction Utility (NFR-07).

Strips API keys, bearer tokens, passwords, email addresses, and local host
filesystem paths before prompts/logs are transmitted to external LLM providers
or stored in LLMCallLog.error_message.
"""

import re

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Provider API keys (OpenAI, Groq, Google Gemini, OpenRouter, Cerebras, generic sk-*)
    (re.compile(r"\bsk-proj-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-or-[A-Za-z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bcsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_API_KEY]"),
    # Bearer / Authorization headers
    (re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[A-Za-z0-9._-]+"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]{12,}"), r"\1[REDACTED_TOKEN]"),
    # Key-value secrets in logs/env dumps
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|api_key|apikey|token|access_token)\s*[:=]\s*['\"]?[^\s'\";,]{4,}['\"]?"), r"\1=[REDACTED]"),
    # Emails (PII)
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    # Windows & POSIX user/host absolute paths
    (re.compile(r"[A-Za-z]:\\(?:[^\\\r\n\"']+\\)+"), "[REDACTED_PATH]/"),
    (re.compile(r"/(?:Users|home)/[^\s/\"']+"), "/[REDACTED_USER]"),
]


def redact_sensitive(text: str | None) -> str:
    """Redact secrets, tokens, emails, and host filesystem paths from text."""
    if not text:
        return ""
    cleaned = text
    for pattern, replacement in _REDACTION_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def truncate_for_llm(text: str | None, max_chars: int = 2500) -> str:
    """Redact sensitive data and keep the most informative tail if oversized."""
    cleaned = redact_sensitive(text)
    if len(cleaned) <= max_chars:
        return cleaned
    head = cleaned[: max_chars // 3]
    tail = cleaned[-(max_chars - len(head) - 25) :]
    return f"{head}\n... [TRUNCATED] ...\n{tail}"
