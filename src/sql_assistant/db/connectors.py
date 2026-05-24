from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class DatabaseConnectionConfig:
    connection_id: str
    dialect: str
    display_name: str
    masked_dsn: str


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int


class DatabaseConnector(Protocol):
    """Common surface for user-provided database connections."""

    config: DatabaseConnectionConfig

    def test_connection(self) -> None: ...

    def introspect_schema(self) -> dict[str, Any]: ...

    def run_readonly_sql(self, sql: str, *, limit: int, timeout_seconds: int) -> QueryResult: ...
