"""
Repository-wide pytest fixtures shared by backend/tests and tests/.

Default suite (`pytest`): offline and deterministic.
  - every LLM call is answered by llm.fake.FakeLLM (schema-valid, prompt-derived)
  - the knowledge base is indexed into a temporary Chroma store
  - generated tests and screenshots go to temporary directories
  - browser tests run against the bundled target app (target_app/) started locally

Live suite (`pytest -m live`): real LLM providers configured in backend/.env,
real browser, bundled target app. Nothing is faked.
"""

import os
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from config.settings import settings  # noqa: E402
from llm.fake import FakeLLM  # noqa: E402
from llm.router import get_llm_router  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "live: uses real LLM providers (run with -m live)")
    config.addinivalue_line("markers", "browser: starts headless Chrome against the bundled target app")


@pytest.fixture(scope="session", autouse=True)
def _isolated_dirs(tmp_path_factory):
    base = tmp_path_factory.mktemp("agent")
    prev = (settings.GENERATED_TESTS_DIR, settings.SCREENSHOTS_DIR, settings.RAG_PERSIST_DIR)
    settings.GENERATED_TESTS_DIR = str(base / "generated_tests")
    settings.SCREENSHOTS_DIR = str(base / "screenshots")
    settings.RAG_PERSIST_DIR = str(base / "chroma")
    os.makedirs(settings.GENERATED_TESTS_DIR, exist_ok=True)
    os.makedirs(settings.SCREENSHOTS_DIR, exist_ok=True)

    import rag.vector_store as vs
    vs._vector_store = None
    from rag.ingest import ingest_corpus
    ingest_corpus()
    yield base
    settings.GENERATED_TESTS_DIR, settings.SCREENSHOTS_DIR, settings.RAG_PERSIST_DIR = prev
    vs._vector_store = None


@pytest.fixture(autouse=True)
def fake_llm(request):
    """Install the deterministic fake LLM unless the test is marked `live`."""
    router = get_llm_router()
    router.reset_state()
    if request.node.get_closest_marker("live"):
        router.set_test_responder(None)
        yield None
        return
    fake = FakeLLM()
    router.set_test_responder(fake)
    prev_auto = settings.AUTO_INVESTIGATE_FAILURES
    yield fake
    router.set_test_responder(None)
    settings.AUTO_INVESTIGATE_FAILURES = prev_auto


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def target_app():
    """Start the bundled Demo Shop on a free port; yields its origin (allow-listed by `allow_target`)."""
    from execution.mutation import AppInstance

    with AppInstance(str(ROOT / "target_app"), _free_port()) as app:
        yield app.origin


@pytest.fixture
def allow_target(target_app):
    """Add the running target app's origin to the allow-list for this test."""
    if target_app not in settings.ALLOWED_TEST_ENVIRONMENTS:
        settings.ALLOWED_TEST_ENVIRONMENTS = [*settings.ALLOWED_TEST_ENVIRONMENTS, target_app]
    return target_app
