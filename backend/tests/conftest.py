"""Shared pytest fixtures for backend tests."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from db.models import Base
from db.session import get_db
from main import app
from config.settings import settings

TEST_API_KEY = "test-api-key-local-suite"
DEFAULT_TEST_ENVS = [
    "https://the-internet.herokuapp.com",
    "http://localhost:8080",
    "http://staging.example.com",
]

settings.ALLOWED_TEST_ENVIRONMENTS = list(DEFAULT_TEST_ENVS)
settings.API_KEY = TEST_API_KEY
settings.AUTH_ALLOW_LOCALHOST = True


# In-memory SQLite for tests sharing single memory DB across threads
TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False,
)
TestSessionLocal = sessionmaker(bind=TEST_ENGINE)


def override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def setup_db():
    """Create tables before each test, drop after, and restore baseline settings."""
    prev_envs = list(settings.ALLOWED_TEST_ENVIRONMENTS)
    prev_api_key = settings.API_KEY
    prev_allow_localhost = settings.AUTH_ALLOW_LOCALHOST
    settings.ALLOWED_TEST_ENVIRONMENTS = list(DEFAULT_TEST_ENVS)
    settings.API_KEY = TEST_API_KEY
    settings.AUTH_ALLOW_LOCALHOST = True
    Base.metadata.create_all(bind=TEST_ENGINE)
    yield
    Base.metadata.drop_all(bind=TEST_ENGINE)
    settings.ALLOWED_TEST_ENVIRONMENTS = prev_envs
    settings.API_KEY = prev_api_key
    settings.AUTH_ALLOW_LOCALHOST = prev_allow_localhost


@pytest.fixture
def client():
    """Authenticated FastAPI test client with in-memory database."""
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, headers={"X-API-Key": TEST_API_KEY}) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def raw_client():
    """Unauthenticated FastAPI test client with in-memory database."""
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def db_session():
    """Raw database session for direct assertions."""
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()
