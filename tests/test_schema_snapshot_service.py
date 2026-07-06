from __future__ import annotations

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.metadata.schema_snapshot_service import (
    deserialize_database_schema_metadata,
    hash_schema_json,
    serialize_database_schema_metadata,
)


def _schema(sample_values: list[str]) -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="products",
                columns=[
                    DatabaseColumnMetadata(name="id", data_type="INTEGER", is_nullable=False),
                    DatabaseColumnMetadata(
                        name="status",
                        data_type="TEXT",
                        is_nullable=True,
                        sample_values=sample_values,
                    ),
                ],
                primary_key_columns=["id"],
            )
        ]
    )


def test_serialize_round_trip_preserves_sample_values() -> None:
    schema = _schema(["active", "archived"])

    restored = deserialize_database_schema_metadata(
        serialize_database_schema_metadata(schema)
    )

    assert restored.tables[0].columns[1].sample_values == ["active", "archived"]


def test_schema_hash_ignores_sample_values() -> None:
    # Sampled values are data, not structure: the same structure must hash the same
    # even when the sampled example values differ, so query-memory compatibility
    # (keyed on the schema hash) survives a re-snapshot of changed data.
    hash_a = hash_schema_json(serialize_database_schema_metadata(_schema(["active"])))
    hash_b = hash_schema_json(
        serialize_database_schema_metadata(_schema(["active", "archived", "draft"]))
    )

    assert hash_a == hash_b


def test_schema_hash_changes_when_structure_changes() -> None:
    base = serialize_database_schema_metadata(_schema(["active"]))
    renamed = serialize_database_schema_metadata(
        DatabaseSchemaMetadata(
            tables=[
                DatabaseTableMetadata(
                    name="products",
                    columns=[
                        DatabaseColumnMetadata(name="id", data_type="INTEGER", is_nullable=False),
                        DatabaseColumnMetadata(name="state", data_type="TEXT", is_nullable=True),
                    ],
                    primary_key_columns=["id"],
                )
            ]
        )
    )

    assert hash_schema_json(base) != hash_schema_json(renamed)
