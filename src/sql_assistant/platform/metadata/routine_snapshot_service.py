from __future__ import annotations

import json
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseRoutineMetadata,
    DatabaseRoutineParameterMetadata,
    DatabaseRoutinesMetadata,
)
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseRoutineSnapshot,
    Workspace,
)


def create_database_routine_snapshot(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    routines: DatabaseRoutinesMetadata,
) -> DatabaseRoutineSnapshot:
    """Persist a database routine metadata snapshot."""

    routines_json = serialize_database_routines_metadata(routines)
    snapshot = DatabaseRoutineSnapshot(
        workspace=workspace,
        database_connection=database_connection,
        routine_hash=hash_routines_json(routines_json),
        routine_count=len(routines.routines),
        routines_json=routines_json,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def get_latest_database_routine_snapshot(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> DatabaseRoutineSnapshot | None:
    """Return the newest routine snapshot for a database connection."""

    statement = (
        select(DatabaseRoutineSnapshot)
        .where(
            DatabaseRoutineSnapshot.workspace_id == workspace.id,
            DatabaseRoutineSnapshot.database_connection_id == database_connection.id,
        )
        .order_by(DatabaseRoutineSnapshot.created_at.desc(), DatabaseRoutineSnapshot.id.desc())
        .limit(1)
    )
    return session.scalars(statement).one_or_none()


def delete_database_routine_snapshots(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> int:
    """Delete cached routine snapshots for a database connection."""

    statement = select(DatabaseRoutineSnapshot).where(
        DatabaseRoutineSnapshot.workspace_id == workspace.id,
        DatabaseRoutineSnapshot.database_connection_id == database_connection.id,
    )
    snapshots = list(session.scalars(statement).all())
    for snapshot in snapshots:
        session.delete(snapshot)
    session.flush()
    return len(snapshots)


def deserialize_database_routines_metadata(
    routines_json: dict[str, object],
) -> DatabaseRoutinesMetadata:
    """Convert persisted routine JSON back into routine metadata dataclasses."""

    routine_payloads = routines_json.get("routines")
    routines = (
        [
            _deserialize_routine_metadata(routine_payload)
            for routine_payload in routine_payloads
            if isinstance(routine_payload, dict)
        ]
        if isinstance(routine_payloads, list)
        else []
    )
    return DatabaseRoutinesMetadata(routines=routines)


def serialize_database_routines_metadata(routines: DatabaseRoutinesMetadata) -> dict[str, object]:
    """Convert routine metadata dataclasses into stable JSON."""

    return {
        "routines": [
            {
                "schema_name": routine.schema_name,
                "name": routine.name,
                "routine_type": routine.routine_type,
                "return_type": routine.return_type,
                "parameters": [
                    {
                        "name": parameter.name,
                        "data_type": parameter.data_type,
                        "mode": parameter.mode,
                        "ordinal_position": parameter.ordinal_position,
                    }
                    for parameter in routine.parameters
                ],
            }
            for routine in routines.routines
        ]
    }


def hash_routines_json(routines_json: dict[str, object]) -> str:
    """Return a stable routine hash for a serialized routine snapshot."""

    return sha256(json.dumps(routines_json, sort_keys=True).encode("utf-8")).hexdigest()


def _deserialize_routine_metadata(payload: dict[str, object]) -> DatabaseRoutineMetadata:
    return DatabaseRoutineMetadata(
        schema_name=_optional_string(payload.get("schema_name")),
        name=_string_value(payload.get("name")),
        routine_type=_string_value(payload.get("routine_type")),
        return_type=_optional_string(payload.get("return_type")),
        parameters=[
            _deserialize_routine_parameter_metadata(parameter_payload)
            for parameter_payload in _list_of_dicts(payload.get("parameters"))
        ],
    )


def _deserialize_routine_parameter_metadata(
    payload: dict[str, object],
) -> DatabaseRoutineParameterMetadata:
    return DatabaseRoutineParameterMetadata(
        name=_optional_string(payload.get("name")),
        data_type=_optional_string(payload.get("data_type")),
        mode=_optional_string(payload.get("mode")),
        ordinal_position=_optional_int(payload.get("ordinal_position")),
    )


def _list_of_dicts(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _string_value(value: object) -> str:
    return value if isinstance(value, str) else ""
