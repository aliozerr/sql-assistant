from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.core.config import Settings, get_settings


def create_database_engine(settings: Settings | None = None) -> Engine:
    """Create the internal platform database engine from settings."""

    resolved_settings = settings or get_settings()
    return create_engine(
        resolved_settings.database_url,
        pool_pre_ping=True,
        pool_size=resolved_settings.db_pool_size,
        max_overflow=resolved_settings.db_max_overflow,
        pool_timeout=resolved_settings.db_pool_timeout_seconds,
        pool_recycle=resolved_settings.db_pool_recycle_seconds,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy session factory bound to the given engine."""

    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return the process-wide session factory, building it on first use.

    Lazy so that importing this module (or anything that transitively imports it)
    does not construct an engine or require a valid DATABASE_URL at import time.
    """

    return create_session_factory(create_database_engine())


def get_db_session() -> Generator[Session]:
    """Yield a database session for request-scoped FastAPI dependencies."""

    with get_session_factory()() as session:
        yield session
