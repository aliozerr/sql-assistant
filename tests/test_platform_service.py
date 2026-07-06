from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import WorkspaceRole
from sql_assistant.platform.workspace.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    get_user_workspace_by_slug,
    get_workspace_by_id,
    get_workspace_by_slug,
    list_user_workspaces,
    normalize_workspace_name,
    slugify_workspace_name,
)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_normalize_workspace_name_strips_and_collapses_whitespace() -> None:
    assert normalize_workspace_name("  Ada    Analytics   Team ") == "Ada Analytics Team"


def test_slugify_workspace_name_returns_url_safe_slug() -> None:
    assert slugify_workspace_name("Ada Analytics Team!") == "ada-analytics-team"
    assert slugify_workspace_name("  !!!  ") == "workspace"


def test_create_workspace_assigns_owner_membership(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")

    workspace = create_workspace(session, owner=owner, name=" Ada Analytics Team ")

    assert workspace.name == "Ada Analytics Team"
    assert workspace.slug == "ada-analytics-team"
    assert workspace.members[0].user == owner
    assert workspace.members[0].role == WorkspaceRole.OWNER


def test_create_workspace_accepts_custom_slug(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")

    workspace = create_workspace(
        session,
        owner=owner,
        name="Ada Analytics Team",
        slug="  Analytics Prod ",
    )

    assert workspace.slug == "analytics-prod"


def test_create_workspace_rejects_duplicate_slug(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    create_workspace(session, owner=owner, name="Ada Analytics Team")

    with pytest.raises(DuplicateWorkspaceSlugError):
        create_workspace(session, owner=owner, name=" ADA analytics team! ")


def test_create_workspace_allows_duplicate_slug_for_different_users(session: Session) -> None:
    first_owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    second_owner = create_user(session, email="grace@example.com", password="Correct-password1!")

    first_workspace = create_workspace(session, owner=first_owner, name="Shared Analytics")
    second_workspace = create_workspace(session, owner=second_owner, name="Shared Analytics")

    assert first_workspace.slug == "shared-analytics"
    assert second_workspace.slug == "shared-analytics"
    assert first_workspace.id != second_workspace.id


def test_get_workspace_by_slug_uses_slugified_lookup(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics Team")

    found_workspace = get_workspace_by_slug(session, " ADA analytics team! ")

    assert found_workspace == workspace


def test_get_user_workspace_by_slug_scopes_lookup_to_user(session: Session) -> None:
    first_owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    second_owner = create_user(session, email="grace@example.com", password="Correct-password1!")
    first_workspace = create_workspace(session, owner=first_owner, name="Shared Analytics")
    second_workspace = create_workspace(session, owner=second_owner, name="Shared Analytics")

    found_workspace = get_user_workspace_by_slug(
        session,
        second_owner,
        " SHARED analytics! ",
    )

    assert found_workspace == second_workspace
    assert found_workspace != first_workspace


def test_get_workspace_by_id_returns_existing_workspace(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics Team")

    found_workspace = get_workspace_by_id(session, workspace.id)

    assert found_workspace == workspace


def test_list_user_workspaces_returns_only_joined_workspaces(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    first_workspace = create_workspace(session, owner=owner, name="First Team")
    second_workspace = create_workspace(session, owner=owner, name="Second Team")
    create_workspace(session, owner=other_user, name="Other Team")

    workspaces = list_user_workspaces(session, owner)

    assert workspaces == [first_workspace, second_workspace]
