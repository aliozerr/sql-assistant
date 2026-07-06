from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseProviderType,
    SavedReport,
    User,
    Workspace,
)
from sql_assistant.platform.reporting.dashboard_service import (
    DashboardValidationError,
    DuplicateDashboardNameError,
    create_dashboard,
    delete_dashboard,
    get_dashboard,
    list_dashboards,
    update_dashboard,
)
from sql_assistant.platform.reporting.saved_report_service import create_saved_report
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def _setup(session: Session, settings: Settings) -> tuple[Workspace, User, DatabaseConnection]:
    user = create_user(session, email="d@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Dash Co")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="dash-db",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=":memory:",
    )
    session.flush()
    return workspace, user, connection


def _report(
    session: Session,
    workspace: Workspace,
    user: User,
    connection: DatabaseConnection,
    name: str,
) -> SavedReport:
    return create_saved_report(
        session,
        workspace=workspace,
        user=user,
        name=name,
        question="q",
        database_connection=connection,
        generated_sql="SELECT 1 AS n",
        sql_hash=None,
        visualization=None,
    )


def test_create_dashboard_orders_members(session: Session, settings: Settings) -> None:
    workspace, user, connection = _setup(session, settings)
    first = _report(session, workspace, user, connection, "A")
    second = _report(session, workspace, user, connection, "B")

    dashboard = create_dashboard(
        session,
        workspace=workspace,
        user=user,
        name="Overview",
        saved_report_ids=[second.id, first.id],
    )

    assert [(item.saved_report_id, item.position) for item in dashboard.items] == [
        (second.id, 0),
        (first.id, 1),
    ]
    assert [d.id for d in list_dashboards(session, workspace)] == [dashboard.id]


def test_create_dashboard_dedupes_member_ids(session: Session, settings: Settings) -> None:
    workspace, user, connection = _setup(session, settings)
    report = _report(session, workspace, user, connection, "A")

    dashboard = create_dashboard(
        session,
        workspace=workspace,
        user=user,
        name="Dupes",
        saved_report_ids=[report.id, report.id],
    )

    assert [item.saved_report_id for item in dashboard.items] == [report.id]


def test_duplicate_dashboard_name_rejected(session: Session, settings: Settings) -> None:
    workspace, user, _ = _setup(session, settings)
    create_dashboard(session, workspace=workspace, user=user, name="Same", saved_report_ids=[])

    with pytest.raises(DuplicateDashboardNameError):
        create_dashboard(session, workspace=workspace, user=user, name="Same", saved_report_ids=[])


def test_foreign_report_id_rejected(session: Session, settings: Settings) -> None:
    workspace, user, _ = _setup(session, settings)

    with pytest.raises(DashboardValidationError):
        create_dashboard(
            session,
            workspace=workspace,
            user=user,
            name="Bad",
            saved_report_ids=[uuid4()],
        )


def test_update_replaces_membership_and_renames(session: Session, settings: Settings) -> None:
    workspace, user, connection = _setup(session, settings)
    first = _report(session, workspace, user, connection, "A")
    second = _report(session, workspace, user, connection, "B")
    dashboard = create_dashboard(
        session,
        workspace=workspace,
        user=user,
        name="Before",
        saved_report_ids=[first.id],
    )

    update_dashboard(
        session,
        workspace=workspace,
        dashboard=dashboard,
        name="After",
        saved_report_ids=[second.id],
    )

    reloaded = get_dashboard(session, workspace, dashboard.id)
    assert reloaded is not None
    assert reloaded.name == "After"
    assert [item.saved_report_id for item in reloaded.items] == [second.id]


def test_delete_dashboard(session: Session, settings: Settings) -> None:
    workspace, user, _ = _setup(session, settings)
    dashboard = create_dashboard(
        session, workspace=workspace, user=user, name="Gone", saved_report_ids=[]
    )

    delete_dashboard(session, dashboard)

    assert get_dashboard(session, workspace, dashboard.id) is None
