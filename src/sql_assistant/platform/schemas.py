from __future__ import annotations

from datetime import datetime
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


class ChatSessionCreateRequest(BaseModel):
    """Payload for creating a workspace-scoped chat session."""

    title: str | None = Field(default=None, max_length=255)


class ChatSessionResponse(BaseModel):
    """Chat session fields returned by session endpoints."""

    id: UUID
    workspace_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
