from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.core.config import Settings, get_settings


def create_database_engine(settings: Settings | None = None) -> Engine:
    """Create the internal platform database engine from settings."""

    resolved_settings = settings or get_settings()
    return create_engine(resolved_settings.database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy session factory bound to the given engine."""

    return sessionmaker(bind=engine, autoflush=False, autocommit=False)


engine = create_database_engine()
SessionLocal = create_session_factory(engine)


def get_db_session() -> Generator[Session]:
    """Yield a database session for request-scoped FastAPI dependencies."""

    with SessionLocal() as session:
        yield session
