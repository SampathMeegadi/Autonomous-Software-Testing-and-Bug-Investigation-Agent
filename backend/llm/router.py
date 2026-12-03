from __future__ import annotations
"""
Multi-Provider LLM Router (PRD §6 — Cost/Latency, NFR-01/02/05/06/07, REQ-13).

Routes agent LLM requests across configured OpenAI-compatible providers
(Groq, Google Gemini, OpenRouter, OpenAI, and a local Ollama last-resort
fallback) defined in providers.yaml.

There is NO offline/template fallback: when every provider fails the router
raises LLMRouterError and callers surface a clear "LLM unavailable" error.

Features:
  - Per-role ordered fallback chains (`light` vs `strong` tiers)
  - Per-provider timeouts (Ollama gets OLLAMA_TIMEOUT_SECONDS)
  - Zero-sleep failover + per-provider cooldown on 429 / 5xx / timeout
  - Secret & PII redaction before outbound requests or DB error logging
  - Strict Pydantic JSON validation with 1 automatic repair retry
  - Deterministic prompt-hash response caching (toggleable via LLM_CACHE_ENABLED)
  - Audit logging (provider, model, tokens, latency, cache hit) to `llm_calls`
  - Test flags: FORCE_LLM_TIMEOUT and FORCE_BAD_JSON
"""

import hashlib
import json
import logging
import os
import re
import time
from typing import Any, Type, TypeVar

import openai
import yaml
from pydantic import BaseModel, ValidationError

from config.settings import settings
from llm.redactor import redact_sensitive

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMRouterError(Exception):
    """Raised when all configured LLM providers fail or none are configured."""


# A test responder replaces real provider calls: (role, messages, schema_name) -> dict | str.
# Only the test suite installs one (see llm/fake.py); production never does.
TestResponder = Any


def _strip_markdown_fences(text: str) -> str:
    """Extract raw JSON payload from markdown code fences or surrounding prose."""
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return cleaned


def _extract_status_code(exc: Exception) -> int | None:
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return status
    resp = getattr(exc, "response", None)
    if resp is not None and isinstance(getattr(resp, "status_code", None), int):
        return resp.status_code
    return None


def _is_retryable_failover(exc: Exception) -> bool:
    """Return True for rate limits (429), 5xx server errors, and network/timeout errors."""
    if isinstance(exc, (TimeoutError, openai.APITimeoutError, openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)):
        return True
    code = _extract_status_code(exc)
    if code is not None and (code == 429 or 500 <= code < 600):
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "rate limit", "too many requests", "timeout", "timed out", "502", "503", "504", "500"))


class LLMRouter:
    """Routes structured and unstructured LLM calls across configured providers."""

    def __init__(self, config_path: str | None = None):
        self.config_path = config_path or settings.PROVIDERS_FILE
        self._config = self._load_config()
        self._cooldowns: dict[str, float] = {}
        self._cache: dict[str, tuple[Any, dict]] = {}
        self._test_responder: TestResponder | None = None

    def set_test_responder(self, responder: TestResponder | None) -> None:
        """Install (or clear) a deterministic responder used instead of real providers in tests."""
        self._test_responder = responder
        self._cache.clear()

    @property
    def has_test_responder(self) -> bool:
        return self._test_responder is not None

    def _load_config(self) -> dict:
        if not os.path.exists(self.config_path):
            logger.warning(f"providers.yaml not found at {self.config_path}; using defaults")
            return {"providers": {}, "roles": {}}
        with open(self.config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {"providers": {}, "roles": {}}

    @staticmethod
    def _get_env_or_setting(name: str) -> str:
        if not name:
            return ""
        val = getattr(settings, name, None)
        if val is None:
            val = os.environ.get(name, "")
        return str(val or "").strip()

    def _resolve_provider(self, provider_name: str) -> dict | None:
        """Return resolved provider config dict if enabled & has valid credentials, else None."""
        providers = self._config.get("providers", {})
        cfg = providers.get(provider_name)
        if not cfg:
            return None

        models = dict(cfg.get("models", {}) or {})
        timeout: float | None = None

        # Local providers (Ollama) are opt-in via base_url_env + model_env
        if "base_url_env" in cfg:
            base_url = self._get_env_or_setting(cfg["base_url_env"]).rstrip("/")
            if not base_url:
                return None
            if not base_url.endswith("/v1"):
                base_url = f"{base_url}/v1"
            api_key = cfg.get("default_api_key", "ollama")
        else:
            base_url = cfg.get("base_url", "")
            key_env = cfg.get("api_key_env", "")
            api_key = self._get_env_or_setting(key_env)
            if not api_key or api_key.startswith("your-"):
                return None

        if cfg.get("model_env"):
            model_name = self._get_env_or_setting(cfg["model_env"])
            if not model_name:
                return None
            models = {"light": model_name, "strong": model_name}

        if cfg.get("timeout_env"):
            raw_timeout = self._get_env_or_setting(cfg["timeout_env"])
            try:
                timeout = float(raw_timeout) if raw_timeout else None
            except ValueError:
                timeout = None

        if not models:
            return None

        return {
            "name": provider_name,
            "base_url": base_url,
            "api_key": api_key,
            "supports_json_object": bool(cfg.get("supports_json_object", False)),
            "models": models,
            "timeout": timeout,
            "extra_body": dict(cfg.get("extra_body") or {}),
        }

    def get_candidates(self, role: str) -> list[dict]:
        """Return ordered list of active, non-cooled-down providers for an agent role."""
        roles = self._config.get("roles", {})
        role_cfg = roles.get(role) or {
            "tier": "light",
            "fallbacks": list(self._config.get("providers", {}).keys()),
        }
        tier = role_cfg.get("tier", "light")
        fallbacks = role_cfg.get("fallbacks", [])

        now = time.monotonic()
        active: list[dict] = []

        for pname in fallbacks:
            resolved = self._resolve_provider(pname)
            if not resolved:
                continue
            model_id = resolved["models"].get(tier) or resolved["models"].get("light")
            if not model_id:
                continue
            candidate = {**resolved, "model": model_id, "tier": tier}
            if self._cooldowns.get(pname, 0.0) <= now:
                active.append(candidate)

        return active

    def _cooling_candidates(self, role: str) -> list[dict]:
        """Configured providers for `role` that are currently in cooldown (soonest first)."""
        roles = self._config.get("roles", {})
        role_cfg = roles.get(role) or {"tier": "light", "fallbacks": list(self._config.get("providers", {}))}
        tier = role_cfg.get("tier", "light")
        now = time.monotonic()
        out = []
        for pname in role_cfg.get("fallbacks", []):
            resolved = self._resolve_provider(pname)
            until = self._cooldowns.get(pname, 0.0)
            if resolved and until > now:
                model_id = resolved["models"].get(tier) or resolved["models"].get("light")
                if model_id:
                    out.append({**resolved, "model": model_id, "tier": tier, "cooldown_remaining": until - now})
        return sorted(out, key=lambda c: c["cooldown_remaining"])

    def reset_state(self) -> None:
        """Clear cooldowns and in-memory cache (used in tests)."""
        self._cooldowns.clear()
        self._cache.clear()

    def _set_cooldown(self, provider_name: str) -> None:
        cooldown_sec = max(0, int(settings.LLM_PROVIDER_COOLDOWN_SECONDS))
        if cooldown_sec > 0:
            self._cooldowns[provider_name] = time.monotonic() + cooldown_sec

    @staticmethod
    def _make_client(base_url: str, api_key: str, timeout: float) -> openai.OpenAI:
        return openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            max_retries=0,
        )

    @staticmethod
    def _compute_prompt_hash(role: str, messages: list[dict[str, str]], schema_name: str) -> str:
        payload = json.dumps({"role": role, "messages": messages, "schema": schema_name}, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def _log_call(
        *,
        agent_role: str,
        provider: str,
        model: str,
        prompt_hash: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        latency_ms: int,
        status: str,
        is_cached: bool = False,
        error_message: str | None = None,
    ) -> None:
        """Persist telemetry to llm_calls without ever exposing API keys."""
        safe_err = redact_sensitive(error_message)[:1000] if error_message else None
        try:
            from db.session import SessionLocal
            from db.models import LLMCallLog

            db = SessionLocal()
            try:
                entry = LLMCallLog(
                    agent_role=agent_role,
                    provider=provider,
                    model=model,
                    prompt_hash=prompt_hash,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    latency_ms=latency_ms,
                    status=status,
                    is_cached=is_cached,
                    error_message=safe_err,
                )
                db.add(entry)
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.debug(f"LLMCallLog DB write skipped: {e}")

    def _invoke_once(
        self,
        candidate: dict,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        timeout: float,
        force_bad_json: bool = False,
    ) -> tuple[str, int, int, int]:
        """Execute a single completion request against one provider."""
        if settings.FORCE_LLM_TIMEOUT:
            raise TimeoutError(f"Forced timeout on provider {candidate['name']}")

        if force_bad_json:
            return "{not valid json :::", 10, 5, 15

        client = self._make_client(candidate["base_url"], candidate["api_key"], timeout)
        kwargs: dict[str, Any] = {
            "model": candidate["model"],
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if candidate.get("supports_json_object"):
            kwargs["response_format"] = {"type": "json_object"}
        if candidate.get("extra_body"):
            kwargs["extra_body"] = candidate["extra_body"]

        response = client.chat.completions.create(**kwargs)
        content = (response.choices[0].message.content or "").strip()
        usage = getattr(response, "usage", None)
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        t_tok = int(getattr(usage, "total_tokens", p_tok + c_tok) or (p_tok + c_tok))
        return content, p_tok, c_tok, t_tok

    def complete_json(
        self,
        *,
        role: str,
        prompt: str,
        response_model: Type[T],
        system_prompt: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> tuple[T, dict]:
        """
        Route a structured JSON request for `role`, validate with `response_model`,
        retry once on malformed JSON, and fail over on 429/5xx/timeout.

        Returns `(validated_pydantic_instance, metadata_dict)`.
        """
        redacted_prompt = redact_sensitive(prompt)
        redacted_system = redact_sensitive(system_prompt) if system_prompt else None

        messages: list[dict[str, str]] = []
        if redacted_system:
            messages.append({"role": "system", "content": redacted_system})
        messages.append({"role": "user", "content": redacted_prompt})

        schema_name = response_model.__name__
        prompt_hash = self._compute_prompt_hash(role, messages, schema_name)

        if settings.LLM_CACHE_ENABLED and prompt_hash in self._cache:
            cached_raw, cached_meta = self._cache[prompt_hash]
            validated = response_model.model_validate(cached_raw)
            self._log_call(
                agent_role=role,
                provider=cached_meta["provider"],
                model=cached_meta["model"],
                prompt_hash=prompt_hash,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                latency_ms=0,
                status="cached",
                is_cached=True,
            )
            return validated, {**cached_meta, "cached": True}

        if self._test_responder is not None:
            return self._complete_via_test_responder(role, messages, response_model, prompt_hash)

        candidates = self.get_candidates(role)
        if not candidates:
            cooling = self._cooling_candidates(role)
            if not cooling:
                raise LLMRouterError(
                    f"No LLM provider is configured for role '{role}'. "
                    "Set at least one provider key (or OLLAMA_BASE_URL + OLLAMA_MODEL) in backend/.env."
                )
            # Every configured provider is cooling down after rate limits/outages: wait for the
            # soonest one (bounded) instead of failing instantly.
            wait = min(c["cooldown_remaining"] for c in cooling)
            if wait > settings.LLM_COOLDOWN_MAX_WAIT_SECONDS:
                raise LLMRouterError(
                    f"All LLM providers for role '{role}' are cooling down after rate limits/outages "
                    f"(next available in {wait:.0f}s). Retry later or configure another provider."
                )
            logger.warning(f"All providers for '{role}' cooling down; waiting {wait:.1f}s for the next one")
            time.sleep(max(0.0, wait))
            candidates = self.get_candidates(role) or cooling

        max_attempts = int(settings.LLM_MAX_ATTEMPTS or 0)
        if max_attempts > 0:
            candidates = candidates[:max_attempts]
        errors: list[str] = []
        bad_json_injected = False

        for candidate in candidates:
            pname = candidate["name"]
            model = candidate["model"]
            timeout = float(candidate.get("timeout") or (
                settings.LLM_TIMEOUT_STRONG if candidate.get("tier") == "strong" else settings.LLM_TIMEOUT_LIGHT
            ))
            start = time.monotonic()

            try:
                inject_bad = bool(settings.FORCE_BAD_JSON) and not bad_json_injected
                if inject_bad:
                    bad_json_injected = True

                raw_text, p_tok, c_tok, t_tok = self._invoke_once(
                    candidate,
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                    force_bad_json=inject_bad,
                )

                try:
                    parsed_dict = json.loads(_strip_markdown_fences(raw_text))
                    validated = response_model.model_validate(parsed_dict)
                    latency_ms = int((time.monotonic() - start) * 1000)
                    meta = {
                        "provider": pname,
                        "model": model,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "total_tokens": t_tok,
                        "latency_ms": latency_ms,
                        "status": "ok",
                        "cached": False,
                    }
                    self._log_call(
                        agent_role=role,
                        provider=pname,
                        model=model,
                        prompt_hash=prompt_hash,
                        prompt_tokens=p_tok,
                        completion_tokens=c_tok,
                        total_tokens=t_tok,
                        latency_ms=latency_ms,
                        status="ok",
                    )
                    if settings.LLM_CACHE_ENABLED:
                        self._cache[prompt_hash] = (validated.model_dump(), meta)
                    return validated, meta

                except (json.JSONDecodeError, ValidationError) as parse_err:
                    # REQ-13: One repair retry with error feedback
                    logger.warning(f"Malformed JSON from {pname}/{model}, attempting 1 repair retry: {parse_err}")
                    repair_messages = messages + [
                        {"role": "assistant", "content": raw_text[:2000]},
                        {
                            "role": "user",
                            "content": (
                                f"Your previous output failed JSON/schema validation ({parse_err}). "
                                "Return ONLY valid JSON matching the requested schema, with no markdown fences or extra text."
                            ),
                        },
                    ]
                    rep_text, rp_tok, rc_tok, rt_tok = self._invoke_once(
                        candidate,
                        repair_messages,
                        temperature=0.0,
                        max_tokens=max_tokens,
                        timeout=timeout,
                        force_bad_json=False,
                    )
                    parsed_rep = json.loads(_strip_markdown_fences(rep_text))
                    validated = response_model.model_validate(parsed_rep)
                    latency_ms = int((time.monotonic() - start) * 1000)
                    total_p = p_tok + rp_tok
                    total_c = c_tok + rc_tok
                    total_all = t_tok + rt_tok
                    meta = {
                        "provider": pname,
                        "model": model,
                        "prompt_tokens": total_p,
                        "completion_tokens": total_c,
                        "total_tokens": total_all,
                        "latency_ms": latency_ms,
                        "status": "repaired",
                        "cached": False,
                    }
                    self._log_call(
                        agent_role=role,
                        provider=pname,
                        model=model,
                        prompt_hash=prompt_hash,
                        prompt_tokens=total_p,
                        completion_tokens=total_c,
                        total_tokens=total_all,
                        latency_ms=latency_ms,
                        status="repaired",
                    )
                    if settings.LLM_CACHE_ENABLED:
                        self._cache[prompt_hash] = (validated.model_dump(), meta)
                    return validated, meta

            except Exception as exc:
                latency_ms = int((time.monotonic() - start) * 1000)
                redacted_err = redact_sensitive(str(exc))
                errors.append(f"{pname}: {redacted_err}")
                self._log_call(
                    agent_role=role,
                    provider=pname,
                    model=model,
                    prompt_hash=prompt_hash,
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                    latency_ms=latency_ms,
                    status="failed",
                    error_message=redacted_err,
                )
                if _is_retryable_failover(exc):
                    logger.warning(f"Provider '{pname}' failed ({redacted_err}); cooling down and failing over.")
                    self._set_cooldown(pname)
                    continue
                logger.warning(f"Provider '{pname}' error ({redacted_err}); trying next candidate.")
                continue

        raise LLMRouterError(f"All LLM providers failed for role '{role}': {'; '.join(errors)}")

    def _complete_via_test_responder(
        self,
        role: str,
        messages: list[dict[str, str]],
        response_model: Type[T],
        prompt_hash: str,
    ) -> tuple[T, dict]:
        """Deterministic test path: same validation contract as real providers."""
        start = time.monotonic()
        try:
            raw = self._test_responder(role, messages, response_model.__name__)
            if isinstance(raw, str):
                raw = json.loads(_strip_markdown_fences(raw))
            validated = response_model.model_validate(raw)
        except Exception as exc:
            raise LLMRouterError(f"Test responder failed for role '{role}': {exc}") from exc
        latency_ms = int((time.monotonic() - start) * 1000)
        meta = {
            "provider": "test-responder",
            "model": "fake",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "latency_ms": latency_ms,
            "status": "ok",
            "cached": False,
        }
        self._log_call(
            agent_role=role, provider="test-responder", model="fake", prompt_hash=prompt_hash,
            prompt_tokens=0, completion_tokens=0, total_tokens=0, latency_ms=latency_ms, status="ok",
        )
        return validated, meta

    def is_available(self, role: str) -> bool:
        """True when at least one provider (or the test responder) can serve `role`."""
        return self._test_responder is not None or bool(self.get_candidates(role))

    def get_status(self) -> dict:
        """Return configured providers, cooldown state, and role routing info (safe, no keys)."""
        now = time.monotonic()
        providers_status = []
        for pname, cfg in self._config.get("providers", {}).items():
            resolved = self._resolve_provider(pname)
            cooldown_rem = max(0, int(self._cooldowns.get(pname, 0.0) - now))
            providers_status.append({
                "name": pname,
                "configured": resolved is not None,
                "base_url": resolved["base_url"] if resolved else cfg.get("base_url", ""),
                "models": resolved["models"] if resolved else cfg.get("models", {}),
                "timeout_seconds": resolved.get("timeout") if resolved else None,
                "in_cooldown": cooldown_rem > 0,
                "cooldown_remaining_seconds": cooldown_rem,
            })
        return {
            "cache_enabled": settings.LLM_CACHE_ENABLED,
            "cache_entries": len(self._cache),
            "providers": providers_status,
            "roles": self._config.get("roles", {}),
        }


_router: LLMRouter | None = None


def get_llm_router() -> LLMRouter:
    """Lazy singleton for LLMRouter."""
    global _router
    if _router is None:
        _router = LLMRouter()
    return _router
