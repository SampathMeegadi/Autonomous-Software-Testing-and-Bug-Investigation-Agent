import os
import sys
from pathlib import Path
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

# Ensure backend directory is in sys.path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

# Configure TEST DATABASE (test.db) - Never touch demo data
test_db_path = backend_dir / "test.db"
TEST_DATABASE_URL = f"sqlite:///{test_db_path.as_posix()}"

TEST_API_KEY = "test-api-key-integration-suite"

# Set environment variables for testing
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ALLOWED_TEST_ENVIRONMENTS"] = '["https://the-internet.herokuapp.com"]'
os.environ["API_KEY"] = TEST_API_KEY

from config.settings import settings
settings.DATABASE_URL = TEST_DATABASE_URL
settings.ALLOWED_TEST_ENVIRONMENTS = ["https://the-internet.herokuapp.com"]
settings.API_KEY = TEST_API_KEY
settings.AUTH_ALLOW_LOCALHOST = True

from db.models import Base
from db.session import get_db
from main import app

# Engine bound to test.db
test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False
)
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

def override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()

@pytest.fixture(scope="session", autouse=True)
def init_test_db():
    """Create all tables in test.db for test session."""
    if test_db_path.exists():
        try:
            test_db_path.unlink()
        except Exception:
            pass
    Base.metadata.create_all(bind=test_engine)
    yield
    # Keep test.db intact for post-hoc inspection or cleanup

@pytest.fixture
def db_session():
    """Yield a fresh DB session for direct assertions."""
    session = TestSessionLocal()
    try:
        yield session
    finally:
        session.close()

@pytest.fixture
def client():
    """FastAPI TestClient using test.db with suite API key."""
    prev_api_key = settings.API_KEY
    prev_allow_localhost = settings.AUTH_ALLOW_LOCALHOST
    prev_envs = list(settings.ALLOWED_TEST_ENVIRONMENTS)
    settings.API_KEY = TEST_API_KEY
    settings.AUTH_ALLOW_LOCALHOST = True
    settings.ALLOWED_TEST_ENVIRONMENTS = ["https://the-internet.herokuapp.com"]
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app, headers={"X-API-Key": TEST_API_KEY}) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        settings.API_KEY = prev_api_key
        settings.AUTH_ALLOW_LOCALHOST = prev_allow_localhost
        settings.ALLOWED_TEST_ENVIRONMENTS = prev_envs
