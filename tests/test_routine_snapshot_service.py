from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseRoutineMetadata,
    DatabaseRoutineParameterMetadata,
    DatabaseRoutinesMetadata,
)
from sql_assistant.platform.metadata.routine_snapshot_service import (
    create_database_routine_snapshot,
    delete_database_routine_snapshots,
    deserialize_database_routines_metadata,
    get_latest_database_routine_snapshot,
)
from sql_assistant.platform.models import DatabaseProviderType
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_create_and_read_database_routine_snapshot(session: Session) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target Postgres",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
    )
    routines = DatabaseRoutinesMetadata(
        routines=[
            DatabaseRoutineMetadata(
                schema_name="public",
                name="top_customers",
                routine_type="FUNCTION",
                return_type="TABLE",
                parameters=[
                    DatabaseRoutineParameterMetadata(
                        name="limit_count",
                        data_type="integer",
                        mode="IN",
                        ordinal_position=1,
                    )
                ],
            )
        ]
    )

    snapshot = create_database_routine_snapshot(session, workspace, database_connection, routines)

    latest_snapshot = get_latest_database_routine_snapshot(
        session,
        workspace,
        database_connection,
    )
    assert latest_snapshot == snapshot
    assert snapshot.routine_count == 1
    assert isinstance(snapshot.routine_hash, str)
    restored_routines = deserialize_database_routines_metadata(snapshot.routines_json)
    assert restored_routines == routines


def test_delete_database_routine_snapshots(session: Session) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="/tmp/test.db",
    )
    routines = DatabaseRoutinesMetadata(routines=[])
    create_database_routine_snapshot(session, workspace, database_connection, routines)
    create_database_routine_snapshot(session, workspace, database_connection, routines)

    deleted_count = delete_database_routine_snapshots(session, workspace, database_connection)

    assert deleted_count == 2
    assert get_latest_database_routine_snapshot(session, workspace, database_connection) is None
