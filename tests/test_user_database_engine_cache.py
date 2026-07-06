from __future__ import annotations

import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.platform.models import DatabaseProviderType
from sql_assistant.platform.query import query_execution_service as qes


class _FakeEngine:
    def __init__(self, url: str) -> None:
        self.url = url
        self.disposed = False

    def dispose(self) -> None:
        self.disposed = True


@pytest.fixture(autouse=True)
def _patch_engine_factory(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(qes, "create_engine", lambda url, **_: _FakeEngine(url))
    qes.reset_user_database_engine_cache()
    yield
    qes.reset_user_database_engine_cache()


def _connection(provider: DatabaseProviderType, connection_id: uuid.UUID | None = None) -> Any:
    return SimpleNamespace(id=connection_id or uuid.uuid4(), provider_type=provider)


def _settings(**overrides: Any) -> Settings:
    return Settings(app_env="local", **overrides)


def test_pooled_provider_reuses_cached_engine() -> None:
    connection = _connection(DatabaseProviderType.POSTGRESQL)
    settings = _settings()

    engine_a, dispose_a = qes._acquire_engine(connection, settings, "postgresql://a/db")
    engine_b, dispose_b = qes._acquire_engine(connection, settings, "postgresql://a/db")

    assert engine_a is engine_b
    assert dispose_a is False and dispose_b is False


def test_credential_change_rebuilds_engine() -> None:
    connection = _connection(DatabaseProviderType.POSTGRESQL)
    settings = _settings()

    engine_a, _ = qes._acquire_engine(connection, settings, "postgresql://a:old@h/db")
    engine_b, _ = qes._acquire_engine(connection, settings, "postgresql://a:new@h/db")

    assert engine_a is not engine_b


def test_sqlite_engine_is_throwaway_and_uncached() -> None:
    connection = _connection(DatabaseProviderType.SQLITE)
    settings = _settings()

    engine_a, dispose_a = qes._acquire_engine(connection, settings, "sqlite:///x.db")
    engine_b, _ = qes._acquire_engine(connection, settings, "sqlite:///x.db")

    assert dispose_a is True
    assert engine_a is not engine_b


def test_cache_evicts_least_recently_used() -> None:
    settings = _settings(user_db_engine_cache_size=2)
    first = _connection(DatabaseProviderType.POSTGRESQL)
    second = _connection(DatabaseProviderType.POSTGRESQL)
    third = _connection(DatabaseProviderType.POSTGRESQL)

    evicted, _ = qes._acquire_engine(first, settings, "postgresql://1/db")
    qes._acquire_engine(second, settings, "postgresql://2/db")
    qes._acquire_engine(third, settings, "postgresql://3/db")

    # oldest engine was disposed on overflow
    assert cast(_FakeEngine, evicted).disposed is True


def test_evict_user_database_engines_drops_connection() -> None:
    connection = _connection(DatabaseProviderType.POSTGRESQL)
    settings = _settings()

    engine, _ = qes._acquire_engine(connection, settings, "postgresql://a/db")
    qes.evict_user_database_engines(connection.id)

    assert cast(_FakeEngine, engine).disposed is True
    rebuilt, _ = qes._acquire_engine(connection, settings, "postgresql://a/db")
    assert rebuilt is not engine
