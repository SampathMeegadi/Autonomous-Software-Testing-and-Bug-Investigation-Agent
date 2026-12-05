"""
Autonomous Testing & Bug Investigation Agent — FastAPI Application.

Phase 1 MVP: Requirement → Scenarios → Test Code Generation → Execution.
"""

import os
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from db.session import engine, ensure_sqlite_columns, configure_sqlalchemy_logging
from db.models import Base
from config.settings import settings

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
)
configure_sqlalchemy_logging(settings.DEBUG)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: create DB tables and required directories."""
    configure_sqlalchemy_logging(settings.DEBUG)
    logger.info("Creating database tables…")
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_columns(engine, Base)

    # Create output directories
    os.makedirs(settings.SCREENSHOTS_DIR, exist_ok=True)
    os.makedirs(settings.GENERATED_TESTS_DIR, exist_ok=True)
    logger.info(f"Screenshots dir: {settings.SCREENSHOTS_DIR}")
    logger.info(f"Generated tests dir: {settings.GENERATED_TESTS_DIR}")

    logger.info(f"{settings.APP_NAME} v{settings.APP_VERSION} started")
    logger.info(f"Allowed test environments: {settings.ALLOWED_TEST_ENVIRONMENTS}")
    logger.info(f"LLM provider key configured: {settings.has_any_llm_key}")

    # FR19/FR20: (re)index the knowledge base when it is empty or a document changed
    try:
        from rag.vector_store import get_vector_store, file_content_hash
        store = get_vector_store()
        indexed = {}
        for m in (store._collection.get(include=["metadatas"]) or {}).get("metadatas") or []:
            indexed[m.get("filename") or m.get("source")] = m.get("file_hash")
        on_disk = {
            f: file_content_hash(os.path.join(settings.RAG_CORPUS_DIR, f))
            for f in (os.listdir(settings.RAG_CORPUS_DIR) if os.path.isdir(settings.RAG_CORPUS_DIR) else [])
            if f.endswith(".md")
        }
        if indexed != on_disk:
            logger.info("Knowledge base changed or empty — re-indexing corpus...")
            from rag.ingest import ingest_corpus
            for removed in set(indexed) - set(on_disk):
                store.delete_source(removed)
            logger.info(f"RAG ingestion complete: {ingest_corpus()}")
        else:
            logger.info(f"RAG index up to date ({store.count()} chunks)")
    except Exception as e:
        logger.warning(f"RAG auto-ingestion failed (non-fatal): {e}")

    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Sanitized global 500 JSON handler that never leaks tracebacks or paths when DEBUG=false."""
    if settings.DEBUG:
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": str(exc) or "Internal server error",
                }
            },
        )
    logger.error(
        "Unhandled exception on %s %s: %s",
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Internal server error",
            }
        },
    )


# ── CORS ──────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Mount screenshots as static files ─────────────────────────
os.makedirs(settings.SCREENSHOTS_DIR, exist_ok=True)
app.mount("/screenshots", StaticFiles(directory=settings.SCREENSHOTS_DIR), name="screenshots")

# ── Routes ────────────────────────────────────────────────────
from api.routes import router
app.include_router(router)

from api.live_routes import router as live_router  # noqa: E402
app.include_router(live_router)


# ── Dev server ────────────────────────────────────────────────
# The agent writes generated tests (*.py) into generated_tests/. With a plain
# `uvicorn --reload`, each new file restarts the server, and the restart waits for
# the running generation task, so the API stops responding until generation ends.
# `python main.py` reloads on source edits but ignores agent output.
RELOAD_EXCLUDES = ["generated_tests/*", "generated_tests", "screenshots/*", "venv/*", ".venv/*"]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=True,
        reload_excludes=RELOAD_EXCLUDES,
    )
