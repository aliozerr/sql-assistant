from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ResponseLanguage,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)


class DuplicateWorkspaceSlugError(ValueError):
    """Raised when a workspace slug already exists."""


def normalize_workspace_name(name: str) -> str:
    """Normalize a workspace name for storage."""

    return " ".join(name.strip().split())


def slugify_workspace_name(name: str) -> str:
    """Create a URL-safe workspace slug from a workspace name."""

    normalized_name = normalize_workspace_name(name).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized_name).strip("-")
    return slug or "workspace"


def get_workspace_by_slug(session: Session, slug: str) -> Workspace | None:
    """Return a workspace by slug when it exists."""

    statement = select(Workspace).where(Workspace.slug == slugify_workspace_name(slug))
    return session.scalars(statement).one_or_none()


def get_user_workspace_by_slug(session: Session, user: User, slug: str) -> Workspace | None:
    """Return one of a user's workspaces by normalized slug when it exists."""

    statement = (
        select(Workspace)
        .join(WorkspaceMember)
        .where(
            WorkspaceMember.user_id == user.id,
            Workspace.slug == slugify_workspace_name(slug),
        )
    )
    return session.scalars(statement).one_or_none()


def get_workspace_by_id(session: Session, workspace_id: UUID) -> Workspace | None:
    """Return a workspace by primary key when it exists."""

    return session.get(Workspace, workspace_id)


def create_workspace(
    session: Session,
    owner: User,
    name: str,
    slug: str | None = None,
) -> Workspace:
    """Create a workspace and assign the given user as owner."""

    normalized_name = normalize_workspace_name(name)
    normalized_slug = slugify_workspace_name(slug or normalized_name)
    if get_user_workspace_by_slug(session, owner, normalized_slug) is not None:
        raise DuplicateWorkspaceSlugError("A workspace with this slug already exists.")

    workspace = Workspace(name=normalized_name, slug=normalized_slug)
    workspace.members.append(WorkspaceMember(user=owner, role=WorkspaceRole.OWNER))
    session.add(workspace)
    session.flush()
    return workspace


def list_user_workspaces(session: Session, user: User) -> list[Workspace]:
    """Return workspaces where the user has membership."""

    statement = (
        select(Workspace)
        .join(WorkspaceMember)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    return list(session.scalars(statement).all())


def update_workspace_response_language(
    session: Session,
    workspace: Workspace,
    response_language: ResponseLanguage,
) -> Workspace:
    """Update a workspace's response-language setting."""

    workspace.response_language = response_language
    session.flush()
    return workspace


def update_workspace_improvement_telemetry_enabled(
    session: Session,
    workspace: Workspace,
    improvement_telemetry_enabled: bool,
) -> Workspace:
    """Toggle the workspace-level opt-out for improvement telemetry."""

    workspace.improvement_telemetry_enabled = improvement_telemetry_enabled
    session.flush()
    return workspace


def update_workspace_llm_data_sharing(
    session: Session,
    workspace: Workspace,
    *,
    schema_samples: bool | None = None,
    query_results: bool | None = None,
    query_memory_embeddings: bool | None = None,
) -> Workspace:
    """Update explicit consent for each provider-bound database data class."""

    if schema_samples is not None:
        workspace.llm_schema_sample_sharing_enabled = schema_samples
    if query_results is not None:
        workspace.llm_result_sharing_enabled = query_results
    if query_memory_embeddings is not None:
        workspace.query_memory_embedding_sharing_enabled = query_memory_embeddings
    session.flush()
    return workspace


def delete_workspace(session: Session, workspace: Workspace) -> None:
    """Delete a workspace and its owned workspace-scoped records."""

    session.delete(workspace)
    session.flush()
