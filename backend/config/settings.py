from __future__ import annotations
"""
Application settings via pydantic-settings.

All configuration is driven by environment variables (or a .env file).
The ALLOWED_TEST_ENVIRONMENTS list enforces FR8 from the PRD:
no test execution may target a URL not on this allow-list.
"""

import json
import os
import re
from typing import Annotated, List
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ENV_FILE = os.path.join(_BACKEND_DIR, ".env")


class Settings(BaseSettings):
    """Central configuration for the Autonomous Testing Agent."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Application ──────────────────────────────────────────────
    APP_NAME: str = "Autonomous Testing Agent"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    # ── CORS & Authentication ────────────────────────────────────
    ALLOWED_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    API_KEY: str = ""
    AUTH_ALLOW_LOCALHOST: bool = True
    # Admin key gating allow-list changes (FR8). Required even on localhost;
    # when empty, environments can only be configured via .env.
    ADMIN_API_KEY: str = ""

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def _parse_allowed_origins(cls, value):
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                # Tolerate a trailing comma (`["a","b",]`) — a common hand-edit mistake in .env
                raw = re.sub(r",\s*\]$", "]", raw)
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("ALLOWED_ORIGINS JSON must be a list of strings")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        return value

    # ── Database ─────────────────────────────────────────────────
    DATABASE_URL: str = f"sqlite:///{os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'test_agent.db').replace(os.sep, '/')}"

    # ── Security / Execution (FR8) ───────────────────────────────
    ALLOWED_TEST_ENVIRONMENTS: List[str] = []
    BLOCKED_PRODUCTION_DOMAINS: List[str] = []

    # ── LLM / GenAI & Multi-Provider Router ─────────────────────
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    # Local Ollama fallback (last in every role chain). Enabled only when both are set.
    OLLAMA_BASE_URL: str = ""
    OLLAMA_MODEL: str = ""
    OLLAMA_TIMEOUT_SECONDS: float = 300.0

    LLM_CACHE_ENABLED: bool = True
    LLM_TIMEOUT_LIGHT: float = 12.0
    LLM_TIMEOUT_STRONG: float = 20.0
    LLM_PROVIDER_COOLDOWN_SECONDS: int = 60
    # When every provider is cooling down, wait up to this long for the soonest one instead of failing
    LLM_COOLDOWN_MAX_WAIT_SECONDS: float = 65.0
    LLM_MAX_ATTEMPTS: int = 0  # 0 = try every configured provider in the role chain
    FORCE_LLM_TIMEOUT: bool = False
    FORCE_BAD_JSON: bool = False
    PROVIDERS_FILE: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "llm", "providers.yaml")

    # ── Execution / Phase 2 ──────────────────────────────────────
    RETRY_LIMIT: int = 2             # FR9: max auto-retries before escalation
    CONFIDENCE_THRESHOLD: int = 70   # FR14: below this → needs_human_review=True
    TEST_EXECUTION_TIMEOUT_SECONDS: int = 180
    BROWSER_ENGINE: str = "chromium"  # Playwright engine for generated tests: chromium | firefox | webkit
    EXECUTION_CONCURRENCY: int = 3   # test cases of one run executed in parallel

    # ── Live view (stream one chosen test into the dashboard) ──
    LIVE_VIEW_ENABLED: bool = True
    LIVE_MAX_FPS: int = 10
    LIVE_JPEG_QUALITY: int = 60
    LIVE_MAX_WIDTH: int = 1280
    LIVE_DEFAULT_SLOWMO_MS: int = 500
    LIVE_MAX_SLOWMO_MS: int = 2000
    LIVE_MAX_PAUSE_SECONDS: int = 300
    LIVE_INGEST_URL: str = "ws://127.0.0.1:8000"  # where test subprocesses reach this backend
    FLAKE_MIN_SAMPLES: int = 5       # FR10: attempts needed before a flake score is "reliable"

    # ── Supervisor (PRD §6 Reliability) ──────────────────────────
    SUPERVISOR_STEP_TIMEOUT_SECONDS: float = 600.0
    SUPERVISOR_STEP_RETRIES: int = 1
    AUTO_INVESTIGATE_FAILURES: bool = True   # failed execution → investigation → bug draft

    # ── Metrics (PRD §8) ─────────────────────────────────────────
    # Median manual triage time used for "time saved" comparison. Unset = no comparison shown.
    MANUAL_TRIAGE_BASELINE_SECONDS: float | None = None

    # ── Mutation testing against the bundled target app (PRD §8.2) ──
    TARGET_APP_DIR: str = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "target_app")
    TARGET_APP_ORIGIN: str = "http://localhost:8080"   # where you run target_app for normal test runs
    MUTATION_MAX_MUTANTS: int = 20
    MUTATION_APP_PORT: int = 8099

    # ── RAG / Phase 3 (FR19, FR20) ──────────────────────────────
    BUILD_VERSION: str = "1.0.0"     # FR20: staleness marker for RAG chunks
    RAG_CORPUS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "rag", "corpus")
    RAG_PERSIST_DIR: str = ""  # empty = backend/rag/chroma_data
    RAG_TOP_K: int = 6

    # ── Paths ────────────────────────────────────────────────────
    SCREENSHOTS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "screenshots")
    GENERATED_TESTS_DIR: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "generated_tests")
    OWNERS_FILE: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "OWNERS.yaml")

    @property
    def has_any_llm_key(self) -> bool:
        def _valid(val: str) -> bool:
            return bool(val) and not val.startswith("your-")

        return any([
            _valid(self.GROQ_API_KEY),
            _valid(self.GEMINI_API_KEY),
            _valid(self.OPENROUTER_API_KEY),
            _valid(self.OPENAI_API_KEY),
            bool(self.OLLAMA_BASE_URL and self.OLLAMA_MODEL),
        ])


# Module-level singleton
settings = Settings()
