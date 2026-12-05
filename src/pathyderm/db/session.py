"""Shared SQLAlchemy engine and session factory for PostgreSQL."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from dotenv import dotenv_values
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

_engine: Engine | None = None
_engine_lock = Lock()
_session_factory = sessionmaker(autoflush=False)


def normalize_database_url(value: str) -> URL:
    """Accept legacy PostgreSQL URLs and use the psycopg 3 driver."""
    url = make_url(value)
    if url.drivername in {"postgres", "postgresql"}:
        return url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise ValueError("Set DATABASE_URL to a PostgreSQL URL using postgresql+psycopg://.")
    return url


def get_database_url() -> URL:
    """Read DATABASE_URL from the environment or the project's .env file."""
    value = os.environ.get("DATABASE_URL")
    if value is None:
        value = dotenv_values(".env").get("DATABASE_URL")
    if not value or not value.strip():
        raise RuntimeError(
            "DATABASE_URL is required. Copy .env.example to .env and configure "
            "DATABASE_URL, or export it before starting Pathyderm."
        )
    return normalize_database_url(value.strip())


def get_engine() -> Engine:
    """Create the shared engine at first use."""
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = create_engine(
                get_database_url(),
                pool_pre_ping=True,
                pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
                max_overflow=int(os.environ.get("DB_MAX_OVERFLOW", "20")),
                pool_timeout=10,
                pool_recycle=300,
                echo=os.environ.get("DB_ECHO", "false").lower() == "true",
                connect_args={
                    "options": "-c idle_in_transaction_session_timeout=30000 -c statement_timeout=120000",
                },
            )
        return _engine


def SessionLocal(**kwargs) -> Session:
    """Open an application session. The caller controls its transaction."""
    return _session_factory(bind=get_engine(), **kwargs)


def get_db() -> Iterator[Session]:
    """Provide a request-scoped session for FastAPI dependencies."""
    with SessionLocal() as session:
        yield session


@contextmanager
def get_session() -> Iterator[Session]:
    """Commit on success and roll back on error."""
    with SessionLocal(expire_on_commit=False) as session, session.begin():
        yield session
