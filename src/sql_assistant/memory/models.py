from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class QueryMemoryStatus(StrEnum):
    candidate = "candidate"
    approved = "approved"
    rejected = "rejected"


class QueryMemoryRecord(BaseModel):
    id: str
    workspace_id: str
    database_id: str
    question: str
    sql: str
    dialect: str
    schema_hash: str
    status: QueryMemoryStatus = QueryMemoryStatus.candidate
    tables: list[str] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
