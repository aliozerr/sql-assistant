from __future__ import annotations

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.query.query_schema_context_service import (
    strip_schema_sample_values,
)


def test_strip_schema_sample_values_preserves_structure_without_mutating_source() -> None:
    """Consent filtering removes values while retaining useful schema metadata."""

    source = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="customers",
                schema_name="sales",
                columns=[
                    DatabaseColumnMetadata(
                        name="segment",
                        data_type="TEXT",
                        is_nullable=False,
                        sample_values=["private-enterprise"],
                    )
                ],
                primary_key_columns=["segment"],
            )
        ]
    )

    filtered = strip_schema_sample_values(source)

    assert filtered.tables[0].schema_name == "sales"
    assert filtered.tables[0].primary_key_columns == ["segment"]
    assert filtered.tables[0].columns[0].sample_values == []
    assert source.tables[0].columns[0].sample_values == ["private-enterprise"]
