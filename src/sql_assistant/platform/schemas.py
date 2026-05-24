from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field

from sql_assistant.platform.models import WorkspaceRole


class WorkspaceCreateRequest(BaseModel):
    """Payload for creating a workspace."""

    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, min_length=1, max_length=120)


class WorkspaceResponse(BaseModel):
    """Workspace fields returned by workspace endpoints."""

    id: UUID
    name: str
    slug: str
    role: WorkspaceRole
