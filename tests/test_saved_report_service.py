from __future__ import annotations

import sqlite3
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    DataAccessPolicyRule,
    DataAccessPolicyRuleType,
    DatabaseConnection,
    DatabaseProviderType,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.reporting.saved_report_service import (
    DuplicateSavedReportNameError,
    SavedReportPolicyError,
    create_saved_report,
    delete_saved_report,
    get_saved_report,
    list_saved_reports,
    run_saved_report,
)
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


def _connection(session: Session, settings: Settings, *, database_name: str) -> DatabaseConnection:
    user = create_user(session, email="r@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Reports Co")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="reports-db",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=database_name,
    )
    session.flush()
    return connection


def _workspace(session: Session) -> Workspace:
    return session.query(Workspace).one()


def test_create_list_get_delete_saved_report(session: Session, settings: Settings) -> None:
    connection = _connection(session, settings, database_name=":memory:")
    workspace = _workspace(session)
    user = session.query(User).one()

    report = create_saved_report(
        session,
        workspace=workspace,
        user=user,
        name="Monthly revenue",
        question="Aya göre toplam gelir nedir?",
        database_connection=connection,
        generated_sql="SELECT 1 AS n",
        sql_hash="abc123",
        visualization={"chart_type": "bar"},
    )
    assert report.name == "Monthly revenue"
    assert report.workspace_id == workspace.id

    with pytest.raises(DuplicateSavedReportNameError):
        create_saved_report(
            session,
            workspace=workspace,
            user=user,
            name="Monthly revenue",
            question="x",
            database_connection=connection,
            generated_sql="SELECT 2",
            sql_hash=None,
            visualization=None,
        )

    assert [r.id for r in list_saved_reports(session, workspace)] == [report.id]
    assert get_saved_report(session, workspace, report.id) is not None

    delete_saved_report(session, report)
    assert get_saved_report(session, workspace, report.id) is None


def test_run_saved_report_executes_stored_sql(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    db_file = tmp_path / "reports.sqlite"
    with sqlite3.connect(db_file) as raw:
        raw.execute("CREATE TABLE sales (amount INTEGER)")
        raw.executemany("INSERT INTO sales (amount) VALUES (?)", [(10,), (20,), (30,)])

    connection = _connection(session, settings, database_name=str(db_file))
    workspace = _workspace(session)
    user = session.query(User).one()

    report = create_saved_report(
        session,
        workspace=workspace,
        user=user,
        name="Total sales",
        question="Toplam satış nedir?",
        database_connection=connection,
        generated_sql="SELECT SUM(amount) AS total FROM sales",
        sql_hash=None,
        visualization=None,
    )

    result = run_saved_report(session, workspace=workspace, settings=settings, report=report)
    assert result.columns == ["total"]
    assert result.row_count == 1
    assert result.rows[0]["total"] == 60


def test_run_saved_report_enforces_data_access_policy(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    db_file = tmp_path / "reports.sqlite"
    with sqlite3.connect(db_file) as raw:
        raw.execute("CREATE TABLE sales (amount INTEGER)")
        raw.executemany("INSERT INTO sales (amount) VALUES (?)", [(10,), (20,), (30,)])

    connection = _connection(session, settings, database_name=str(db_file))
    workspace = _workspace(session)
    owner = session.query(User).one()
    member = create_user(session, email="member@example.com", password="Correct-password1!")
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id, user_id=member.id, role=WorkspaceRole.MEMBER
        )
    )

    report = create_saved_report(
        session,
        workspace=workspace,
        user=owner,
        name="Amounts",
        question="Satır tutarları nedir?",
        database_connection=connection,
        generated_sql="SELECT amount FROM sales",
        sql_hash=None,
        visualization=None,
    )

    # The connection gains a deny rule for the column the report reads.
    session.add(
        DataAccessPolicyRule(
            workspace_id=workspace.id,
            database_connection_id=connection.id,
            rule_type=DataAccessPolicyRuleType.DENY_COLUMN,
            table_name="sales",
            column_name="amount",
        )
    )
    session.flush()

    # A member is blocked with the policy violation surfaced.
    with pytest.raises(SavedReportPolicyError, match="amount"):
        run_saved_report(
            session,
            workspace=workspace,
            settings=settings,
            report=report,
            acting_user=member,
        )

    # No resolvable acting user fails closed while rules exist.
    with pytest.raises(SavedReportPolicyError):
        run_saved_report(
            session,
            workspace=workspace,
            settings=settings,
            report=report,
            acting_user=None,
        )

    # An owner bypasses the policy and still gets fresh results.
    result = run_saved_report(
        session,
        workspace=workspace,
        settings=settings,
        report=report,
        acting_user=owner,
    )
    assert result.columns == ["amount"]
    assert result.row_count == 3
