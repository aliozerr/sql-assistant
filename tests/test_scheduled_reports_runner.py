from __future__ import annotations

import sqlite3
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import sql_assistant.maintenance.scheduled_reports as scheduled_reports
import sql_assistant.platform.reporting.saved_report_service as saved_report_service
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.maintenance.scheduled_reports import run_due_report_schedules
from sql_assistant.platform.metadata.database_connection_service import (
    create_database_connection,
    grant_connection_access,
    revoke_connection_access,
    set_connection_access_restricted,
)
from sql_assistant.platform.models import (
    DataAccessPolicyRule,
    DataAccessPolicyRuleType,
    DatabaseConnection,
    DatabaseProviderType,
    ReportSchedule,
    SavedReport,
    ScheduleFrequency,
    ScheduleRunStatus,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.reporting.report_schedule_service import create_report_schedule
from sql_assistant.platform.reporting.saved_report_service import (
    SavedReportRunResult,
    create_saved_report,
)
from sql_assistant.platform.workspace.service import create_workspace

NOW = datetime(2026, 6, 17, 8, 30, tzinfo=UTC)
RUN_AT = datetime(2026, 6, 17, 9, 0, tzinfo=UTC)


class _FakeMailbox:
    """Records digest deliveries instead of sending real SMTP mail."""

    def __init__(self) -> None:
        self.sends: list[dict[str, object]] = []

    def __call__(
        self,
        settings: object,
        *,
        recipients: list[str],
        report_name: str,
        question: str,
        columns: list[str],
        rows: list[dict[str, object]],
        row_count: int,
        generated_at: datetime,
    ) -> int:
        self.sends.append(
            {
                "recipients": list(recipients),
                "report_name": report_name,
                "columns": columns,
                "rows": rows,
                "row_count": row_count,
            }
        )
        return len(recipients)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def _connection(session: Session, settings: Settings, db_file: Path) -> DatabaseConnection:
    with sqlite3.connect(db_file) as raw:
        raw.execute("CREATE TABLE sales (amount INTEGER)")
        raw.executemany("INSERT INTO sales (amount) VALUES (?)", [(10,), (20,), (30,)])
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Reports Co")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="db",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(db_file),
    )
    session.flush()
    return connection


def _schedule_for(
    session: Session,
    connection: DatabaseConnection,
    *,
    name: str,
    sql: str,
    recipients: list[str],
    creator: User | None = None,
) -> ReportSchedule:
    workspace = session.get(Workspace, connection.workspace_id)
    assert workspace is not None
    user = creator or session.query(User).first()
    assert user is not None
    report = create_saved_report(
        session,
        workspace=workspace,
        user=user,
        name=name,
        question="q",
        database_connection=connection,
        generated_sql=sql,
        sql_hash=None,
        visualization=None,
    )
    return create_report_schedule(
        session,
        workspace=workspace,
        saved_report=report,
        user=user,
        frequency=ScheduleFrequency.DAILY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=None,
        recipients=recipients,
        now=NOW,
    )


def _add_member(session: Session, connection: DatabaseConnection, email: str) -> User:
    """Create a plain member of the connection's workspace."""

    member = create_user(session, email=email, password="Correct-password1!")
    session.add(
        WorkspaceMember(
            workspace_id=connection.workspace_id,
            user_id=member.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    session.flush()
    return member


def _deny_column(
    session: Session, connection: DatabaseConnection, table: str, column: str
) -> None:
    """Attach a deny_column policy rule to the connection."""

    session.add(
        DataAccessPolicyRule(
            workspace_id=connection.workspace_id,
            database_connection_id=connection.id,
            rule_type=DataAccessPolicyRuleType.DENY_COLUMN,
            table_name=table,
            column_name=column,
        )
    )
    session.flush()


def test_run_due_schedules_delivers_and_isolates_failures(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    good = _schedule_for(
        session,
        connection,
        name="Total sales",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com", "b@example.com"],
    )
    bad = _schedule_for(
        session,
        connection,
        name="Broken report",
        sql="SELECT * FROM does_not_exist",
        recipients=["c@example.com"],
    )
    session.commit()

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(
        session, settings, now=RUN_AT, send_digest=mailbox
    )

    by_id = {result.schedule_id: result for result in results}
    assert by_id[good.id].status is ScheduleRunStatus.SUCCESS
    assert by_id[good.id].recipients_notified == 2
    assert by_id[bad.id].status is ScheduleRunStatus.ERROR
    assert by_id[bad.id].error is not None

    # Only the healthy schedule produced a delivery, with the real result set.
    assert len(mailbox.sends) == 1
    assert mailbox.sends[0]["recipients"] == ["a@example.com", "b@example.com"]
    assert mailbox.sends[0]["columns"] == ["total"]
    assert mailbox.sends[0]["rows"] == [{"total": 60}]

    # Both schedules advanced past the run, recording their outcome.
    refreshed_good = session.get(ReportSchedule, good.id)
    refreshed_bad = session.get(ReportSchedule, bad.id)
    assert refreshed_good is not None
    assert refreshed_bad is not None
    # SQLite drops tzinfo on round-trip (Postgres keeps it); compare wall-clock.
    next_day = datetime(2026, 6, 18, 9, 0)
    assert refreshed_good.last_status is ScheduleRunStatus.SUCCESS
    assert refreshed_good.next_run_at.replace(tzinfo=None) == next_day
    assert refreshed_bad.last_status is ScheduleRunStatus.ERROR
    assert refreshed_bad.last_error is not None
    assert refreshed_bad.next_run_at.replace(tzinfo=None) == next_day


def test_run_due_schedules_skips_paused_and_future(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    schedule = _schedule_for(
        session,
        connection,
        name="Total sales",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
    )
    session.commit()

    mailbox = _FakeMailbox()
    # Before next_run_at nothing fires.
    assert run_due_report_schedules(session, settings, now=NOW, send_digest=mailbox) == []
    assert mailbox.sends == []

    # SavedReport is gone but the row remains (no FK enforcement in sqlite test):
    # the runner records an error rather than raising.
    report = session.get(SavedReport, schedule.saved_report_id)
    assert report is not None
    session.delete(report)
    session.flush()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)
    assert len(results) == 1
    assert results[0].status is ScheduleRunStatus.ERROR
    assert mailbox.sends == []


def test_run_due_schedules_does_not_retry_claimed_slot_after_delivery_error(
    session: Session,
    settings: Settings,
    tmp_path: Path,
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    _schedule_for(
        session,
        connection,
        name="Total sales",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
    )
    session.commit()
    delivery_attempts: list[str] = []

    def fail_delivery(*_args: object, **_kwargs: object) -> int:
        delivery_attempts.append("attempted")
        raise RuntimeError("SMTP unavailable")

    first_results = run_due_report_schedules(
        session,
        settings,
        now=RUN_AT,
        send_digest=fail_delivery,
    )
    second_results = run_due_report_schedules(
        session,
        settings,
        now=RUN_AT,
        send_digest=fail_delivery,
    )

    assert first_results[0].status is ScheduleRunStatus.ERROR
    assert second_results == []
    assert delivery_attempts == ["attempted"]


def test_run_due_schedules_denies_member_digest_after_rule_added(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    member = _add_member(session, connection, "member@example.com")
    schedule = _schedule_for(
        session,
        connection,
        name="Amounts",
        sql="SELECT amount FROM sales",
        recipients=["a@example.com"],
        creator=member,
    )
    # The connection gains a deny rule for the column the digest reads.
    _deny_column(session, connection, "sales", "amount")
    session.commit()

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert len(results) == 1
    assert results[0].status is ScheduleRunStatus.ERROR
    assert "amount" in (results[0].error or "").lower()
    # No email leaves for a policy-denied digest.
    assert mailbox.sends == []
    refreshed = session.get(ReportSchedule, schedule.id)
    assert refreshed is not None
    assert refreshed.last_status is ScheduleRunStatus.ERROR
    assert refreshed.last_error is not None


def test_run_due_schedules_delivers_owner_digest_despite_rule(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    # Creator defaults to the workspace owner, who bypasses the policy.
    _schedule_for(
        session,
        connection,
        name="Amounts",
        sql="SELECT amount FROM sales",
        recipients=["a@example.com", "b@example.com"],
    )
    _deny_column(session, connection, "sales", "amount")
    session.commit()

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert len(results) == 1
    assert results[0].status is ScheduleRunStatus.SUCCESS
    assert results[0].recipients_notified == 2
    assert len(mailbox.sends) == 1
    assert mailbox.sends[0]["columns"] == ["amount"]


def test_run_due_schedules_fails_closed_without_resolvable_creator(
    session: Session, settings: Settings, tmp_path: Path
) -> None:
    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    schedule = _schedule_for(
        session,
        connection,
        name="Amounts",
        sql="SELECT amount FROM sales",
        recipients=["a@example.com"],
    )
    # Neither the schedule nor the report has a resolvable creator anymore.
    report = session.get(SavedReport, schedule.saved_report_id)
    assert report is not None
    report.created_by_user_id = None
    schedule.created_by_user_id = None
    _deny_column(session, connection, "sales", "amount")
    session.commit()

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert len(results) == 1
    assert results[0].status is ScheduleRunStatus.ERROR
    assert mailbox.sends == []


def test_run_due_schedules_blocks_revoked_member_before_query_or_delivery(
    session: Session,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A removed schedule creator cannot use a formerly open connection."""

    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    member = _add_member(session, connection, "member@example.com")
    _schedule_for(
        session,
        connection,
        name="Member total",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
        creator=member,
    )
    membership = (
        session.query(WorkspaceMember)
        .filter_by(workspace_id=connection.workspace_id, user_id=member.id)
        .one()
    )
    session.delete(membership)
    session.commit()

    query_executions: list[object] = []
    monkeypatch.setattr(
        saved_report_service,
        "execute_readonly_query",
        lambda *args, **kwargs: query_executions.append((args, kwargs)),
    )

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert results[0].status is ScheduleRunStatus.ERROR
    assert results[0].error == "The scheduled report is no longer authorized."
    assert query_executions == []
    assert mailbox.sends == []


def test_run_due_schedules_blocks_inactive_actor_before_query_or_delivery(
    session: Session,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Suspending a schedule creator revokes its background execution rights."""

    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    member = _add_member(session, connection, "member@example.com")
    _schedule_for(
        session,
        connection,
        name="Member total",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
        creator=member,
    )
    member.is_active = False
    session.commit()

    query_executions: list[object] = []
    monkeypatch.setattr(
        saved_report_service,
        "execute_readonly_query",
        lambda *args, **kwargs: query_executions.append((args, kwargs)),
    )

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert results[0].status is ScheduleRunStatus.ERROR
    assert results[0].error == "The scheduled report is no longer authorized."
    assert query_executions == []
    assert mailbox.sends == []


def test_run_due_schedules_blocks_revoked_connection_access_before_delivery(
    session: Session,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Removing a member grant prevents a previously authorized schedule run."""

    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    member = _add_member(session, connection, "member@example.com")
    workspace = session.get(Workspace, connection.workspace_id)
    assert workspace is not None
    set_connection_access_restricted(session, connection, access_restricted=True)
    grant_connection_access(
        session,
        workspace=workspace,
        connection=connection,
        member_user_id=member.id,
    )
    _schedule_for(
        session,
        connection,
        name="Member total",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
        creator=member,
    )
    revoke_connection_access(session, connection=connection, member_user_id=member.id)
    session.commit()

    query_executions: list[object] = []
    monkeypatch.setattr(
        saved_report_service,
        "execute_readonly_query",
        lambda *args, **kwargs: query_executions.append((args, kwargs)),
    )

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert results[0].status is ScheduleRunStatus.ERROR
    assert results[0].error == "The scheduled report is no longer authorized."
    assert query_executions == []
    assert mailbox.sends == []


def test_run_due_schedules_allows_currently_authorized_actor(
    session: Session,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An active workspace member with connection access still receives delivery."""

    connection = _connection(session, settings, tmp_path / "reports.sqlite")
    member = _add_member(session, connection, "member@example.com")
    _schedule_for(
        session,
        connection,
        name="Member total",
        sql="SELECT SUM(amount) AS total FROM sales",
        recipients=["a@example.com"],
        creator=member,
    )
    session.commit()

    executed_by: list[object] = []

    def fake_run_saved_report(*args: object, **kwargs: object) -> SavedReportRunResult:
        executed_by.append(kwargs["acting_user"])
        return SavedReportRunResult(
            columns=["total"],
            rows=[{"total": 60}],
            row_count=1,
            duration_ms=1,
        )

    monkeypatch.setattr(scheduled_reports, "run_saved_report", fake_run_saved_report)

    mailbox = _FakeMailbox()
    results = run_due_report_schedules(session, settings, now=RUN_AT, send_digest=mailbox)

    assert results[0].status is ScheduleRunStatus.SUCCESS
    assert executed_by == [member]
    assert len(mailbox.sends) == 1
