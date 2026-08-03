from __future__ import annotations

from dataclasses import replace

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseForeignKeyMetadata,
    DatabaseIndexMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.metadata.schema_snapshot_service import (
    deserialize_database_schema_metadata,
    hash_schema_json,
    serialize_database_schema_metadata,
)

# Hash of SINGLE_SCHEMA_SNAPSHOT computed with the pre-multi-schema serializer.
# It is pinned, not recomputed: query-memory compatibility keys and the pinned
# evaluation dataset hashes are stored values, so a single-schema database must
# keep hashing exactly as it did before schema qualification existed. If this
# test fails, snapshot serialization drifted and those stored hashes are stale.
SINGLE_SCHEMA_PINNED_HASH = "3b653a951d2167a4f187505f45b577936c8aaa593ca5789c0c91a8aaae09332f"

SINGLE_SCHEMA_SNAPSHOT = DatabaseSchemaMetadata(
    tables=[
        DatabaseTableMetadata(
            name="customer",
            columns=[
                DatabaseColumnMetadata(name="customer_id", data_type="INTEGER", is_nullable=False),
                DatabaseColumnMetadata(
                    name="store_id",
                    data_type="SMALLINT",
                    is_nullable=False,
                    sample_values=["1", "2"],
                ),
                DatabaseColumnMetadata(
                    name="email", data_type="VARCHAR(50)", is_nullable=True, default=None
                ),
            ],
            primary_key_columns=["customer_id"],
            foreign_keys=[
                DatabaseForeignKeyMetadata(
                    constrained_columns=["store_id"],
                    referred_table="store",
                    referred_columns=["store_id"],
                )
            ],
            indexes=[
                DatabaseIndexMetadata(
                    name="idx_customer_store_id", column_names=["store_id"], is_unique=False
                )
            ],
        ),
        DatabaseTableMetadata(
            name="store",
            columns=[
                DatabaseColumnMetadata(name="store_id", data_type="INTEGER", is_nullable=False),
            ],
            primary_key_columns=["store_id"],
        ),
    ]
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


def test_single_schema_snapshot_omits_schema_qualifiers() -> None:
    # The omission is the mechanism behind hash stability: a default-schema table
    # must serialize with no schema keys at all, exactly as before.
    schema_json = serialize_database_schema_metadata(SINGLE_SCHEMA_SNAPSHOT)
    tables = schema_json["tables"]
    assert isinstance(tables, list)

    assert all("schema_name" not in table for table in tables)
    assert all(
        "referred_schema" not in foreign_key
        for table in tables
        for foreign_key in table["foreign_keys"]
    )


def test_single_schema_hash_matches_pre_multi_schema_snapshots() -> None:
    schema_json = serialize_database_schema_metadata(SINGLE_SCHEMA_SNAPSHOT)

    assert hash_schema_json(schema_json) == SINGLE_SCHEMA_PINNED_HASH


def test_explicit_default_schema_name_hashes_like_an_omitted_one() -> None:
    # ``schema_name=None`` is the canonical spelling of "default schema", so
    # constructing it explicitly must not produce a different snapshot.
    explicit = DatabaseSchemaMetadata(
        tables=[replace(table, schema_name=None) for table in SINGLE_SCHEMA_SNAPSHOT.tables]
    )

    assert hash_schema_json(
        serialize_database_schema_metadata(explicit)
    ) == SINGLE_SCHEMA_PINNED_HASH


def test_pre_multi_schema_snapshot_json_deserializes_unchanged() -> None:
    schema_json = serialize_database_schema_metadata(SINGLE_SCHEMA_SNAPSHOT)

    restored = deserialize_database_schema_metadata(schema_json)

    assert restored == SINGLE_SCHEMA_SNAPSHOT
    assert all(table.schema_name is None for table in restored.tables)


def test_multi_schema_snapshot_changes_the_hash_and_round_trips() -> None:
    tables = list(SINGLE_SCHEMA_SNAPSHOT.tables)
    multi_schema = DatabaseSchemaMetadata(
        tables=[
            replace(
                tables[0],
                schema_name="sales",
                foreign_keys=[
                    replace(tables[0].foreign_keys[0], referred_schema="inventory")
                ],
            ),
            replace(tables[1], schema_name="inventory"),
        ]
    )

    schema_json = serialize_database_schema_metadata(multi_schema)

    assert hash_schema_json(schema_json) != SINGLE_SCHEMA_PINNED_HASH
    assert deserialize_database_schema_metadata(schema_json) == multi_schema
