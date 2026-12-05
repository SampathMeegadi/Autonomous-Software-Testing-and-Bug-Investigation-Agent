"""
SQLAlchemy engine and session factory.

Uses SQLite for local development (swappable to PostgreSQL via DATABASE_URL).
"""

import logging
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from config.settings import settings

# SQLite requires check_same_thread=False for FastAPI's threaded request handling.
connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    connect_args["timeout"] = 30  # parallel executions write concurrently; wait instead of "database is locked"

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=bool(settings.DEBUG),
)


def configure_sqlalchemy_logging(debug: bool | None = None) -> None:
    """Sync SQLAlchemy engine echo and logger levels with DEBUG setting."""
    is_debug = bool(settings.DEBUG if debug is None else debug)
    engine.echo = is_debug
    level = logging.INFO if is_debug else logging.WARNING
    for logger_name in ("sqlalchemy.engine", "sqlalchemy.engine.Engine", "sqlalchemy.pool"):
        sa_logger = logging.getLogger(logger_name)
        sa_logger.setLevel(level)


configure_sqlalchemy_logging(settings.DEBUG)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def ensure_sqlite_columns(target_engine, base) -> None:
    """Add missing columns to existing SQLite tables so schema upgrades don't fail on older DBs."""
    if not str(target_engine.url).startswith("sqlite"):
        return
    inspector = inspect(target_engine)
    existing_tables = set(inspector.get_table_names())
    with target_engine.begin() as conn:
        for table_name, table in base.metadata.tables.items():
            if table_name not in existing_tables:
                continue
            db_cols = {c["name"] for c in inspector.get_columns(table_name)}
            for col in table.columns:
                if col.name not in db_cols:
                    col_type = col.type.compile(dialect=target_engine.dialect)
                    default_sql = ""
                    # Give existing rows the model's scalar default instead of NULL
                    if col.default is not None and getattr(col.default, "is_scalar", False):
                        value = col.default.arg
                        if isinstance(value, bool):
                            default_sql = f" DEFAULT {int(value)}"
                        elif isinstance(value, (int, float)):
                            default_sql = f" DEFAULT {value}"
                        elif isinstance(value, str):
                            default_sql = " DEFAULT '" + value.replace("'", "''") + "'"
                    conn.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN "{col.name}" {col_type}{default_sql}'))


def get_db():
    """FastAPI dependency that yields a DB session and closes it after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
