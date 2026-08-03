from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    DatabaseProviderType,
    SavedReport,
    ScheduleFrequency,
    ScheduleRunStatus,
    Workspace,
)
from sql_assistant.platform.reporting.report_schedule_service import (
    INTERRUPTED_DELIVERY_ERROR,
    ScheduleValidationError,
    claim_schedule_run,
    compute_next_run_at,
    create_report_schedule,
    delete_report_schedule,
    get_report_schedule,
    list_due_schedules,
    list_report_schedules,
    normalize_schedule_recipients,
    record_schedule_run,
    set_report_schedule_active,
    validate_schedule_fields,
)
from sql_assistant.platform.reporting.saved_report_service import create_saved_report
from sql_assistant.platform.workspace.service import create_workspace

# 2026-06-17 is a Wednesday (weekday() == 2); anchors the cadence assertions.
NOW = datetime(2026, 6, 17, 8, 30, tzinfo=UTC)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def _saved_report(session: Session, settings: Settings) -> SavedReport:
    user = create_user(session, email="r@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Reports Co")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="db",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=":memory:",
    )
    session.flush()
    return create_saved_report(
        session,
        workspace=workspace,
        user=user,
        name="Daily totals",
        question="q",
        database_connection=connection,
        generated_sql="SELECT 1 AS n",
        sql_hash=None,
        visualization=None,
    )


def test_compute_next_run_daily() -> None:
    later_today = compute_next_run_at(
        frequency=ScheduleFrequency.DAILY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=None,
        now=NOW,
    )
    assert later_today == datetime(2026, 6, 17, 9, 0, tzinfo=UTC)

    rolls_to_tomorrow = compute_next_run_at(
        frequency=ScheduleFrequency.DAILY,
        hour_utc=8,
        day_of_week=None,
        day_of_month=None,
        now=NOW,
    )
    assert rolls_to_tomorrow == datetime(2026, 6, 18, 8, 0, tzinfo=UTC)


def test_compute_next_run_respects_minute() -> None:
    later_today = compute_next_run_at(
        frequency=ScheduleFrequency.DAILY,
        hour_utc=8,
        minute_utc=45,
        day_of_week=None,
        day_of_month=None,
        now=NOW,
    )
    assert later_today == datetime(2026, 6, 17, 8, 45, tzinfo=UTC)

    rolls_over = compute_next_run_at(
        frequency=ScheduleFrequency.DAILY,
        hour_utc=8,
        minute_utc=15,
        day_of_week=None,
        day_of_month=None,
        now=NOW,
    )
    assert rolls_over == datetime(2026, 6, 18, 8, 15, tzinfo=UTC)


def test_validate_rejects_off_grid_minute() -> None:
    with pytest.raises(ScheduleValidationError):
        validate_schedule_fields(
            frequency=ScheduleFrequency.DAILY,
            hour_utc=9,
            minute_utc=7,
            day_of_week=None,
            day_of_month=None,
            recipients=["a@example.com"],
        )


def test_compute_next_run_weekly() -> None:
    next_friday = compute_next_run_at(
        frequency=ScheduleFrequency.WEEKLY,
        hour_utc=9,
        day_of_week=4,
        day_of_month=None,
        now=NOW,
    )
    assert next_friday == datetime(2026, 6, 19, 9, 0, tzinfo=UTC)

    same_day_later = compute_next_run_at(
        frequency=ScheduleFrequency.WEEKLY,
        hour_utc=9,
        day_of_week=2,
        day_of_month=None,
        now=NOW,
    )
    assert same_day_later == datetime(2026, 6, 17, 9, 0, tzinfo=UTC)

    same_day_passed = compute_next_run_at(
        frequency=ScheduleFrequency.WEEKLY,
        hour_utc=8,
        day_of_week=2,
        day_of_month=None,
        now=NOW,
    )
    assert same_day_passed == datetime(2026, 6, 24, 8, 0, tzinfo=UTC)


def test_compute_next_run_monthly() -> None:
    later_this_month = compute_next_run_at(
        frequency=ScheduleFrequency.MONTHLY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=20,
        now=NOW,
    )
    assert later_this_month == datetime(2026, 6, 20, 9, 0, tzinfo=UTC)

    rolls_to_next_month = compute_next_run_at(
        frequency=ScheduleFrequency.MONTHLY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=10,
        now=NOW,
    )
    assert rolls_to_next_month == datetime(2026, 7, 10, 9, 0, tzinfo=UTC)


def test_validate_schedule_fields_rejects_inconsistent_input() -> None:
    with pytest.raises(ScheduleValidationError):
        validate_schedule_fields(
            frequency=ScheduleFrequency.WEEKLY,
            hour_utc=9,
            day_of_week=None,
            day_of_month=None,
            recipients=["a@example.com"],
        )
    with pytest.raises(ScheduleValidationError):
        validate_schedule_fields(
            frequency=ScheduleFrequency.MONTHLY,
            hour_utc=9,
            day_of_week=None,
            day_of_month=None,
            recipients=["a@example.com"],
        )
    with pytest.raises(ScheduleValidationError):
        validate_schedule_fields(
            frequency=ScheduleFrequency.DAILY,
            hour_utc=9,
            day_of_week=None,
            day_of_month=None,
            recipients=["not-an-email"],
        )


def test_normalize_schedule_recipients_dedupes_and_trims() -> None:
    assert normalize_schedule_recipients(
        [" a@example.com ", "a@example.com", "b@example.com", ""]
    ) == ["a@example.com", "b@example.com"]
    with pytest.raises(ScheduleValidationError):
        normalize_schedule_recipients([])


def test_create_list_get_delete_and_due(session: Session, settings: Settings) -> None:
    report = _saved_report(session, settings)
    workspace = session.get(Workspace, report.workspace_id)
    assert workspace is not None
    user = create_user(session, email="creator@example.com", password="Correct-password1!")

    schedule = create_report_schedule(
        session,
        workspace=workspace,
        saved_report=report,
        user=user,
        frequency=ScheduleFrequency.MONTHLY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=20,
        recipients=["a@example.com", "a@example.com"],
        now=NOW,
    )
    assert schedule.recipients_json == ["a@example.com"]
    assert schedule.next_run_at == datetime(2026, 6, 20, 9, 0, tzinfo=UTC)
    assert schedule.is_active is True

    assert [s.id for s in list_report_schedules(session, workspace)] == [schedule.id]
    assert get_report_schedule(session, workspace, schedule.id) is not None

    # Not due before next_run_at, due once the clock passes it.
    assert list_due_schedules(session, now=datetime(2026, 6, 19, 9, 0, tzinfo=UTC)) == []
    due_now = datetime(2026, 6, 20, 9, 0, tzinfo=UTC)
    assert [s.id for s in list_due_schedules(session, now=due_now)] == [schedule.id]

    # Pausing removes it from the due set.
    set_report_schedule_active(session, schedule, is_active=False, now=due_now)
    assert list_due_schedules(session, now=due_now) == []

    delete_report_schedule(session, schedule)
    assert get_report_schedule(session, workspace, schedule.id) is None


def test_record_schedule_run_advances_next_run(session: Session, settings: Settings) -> None:
    report = _saved_report(session, settings)
    workspace = session.get(Workspace, report.workspace_id)
    assert workspace is not None
    user = create_user(session, email="creator@example.com", password="Correct-password1!")
    schedule = create_report_schedule(
        session,
        workspace=workspace,
        saved_report=report,
        user=user,
        frequency=ScheduleFrequency.DAILY,
        hour_utc=9,
        day_of_week=None,
        day_of_month=None,
        recipients=["a@example.com"],
        now=NOW,
    )
    ran_at = datetime(2026, 6, 17, 9, 0, tzinfo=UTC)
    record_schedule_run(
        session, schedule, status=ScheduleRunStatus.SUCCESS, error=None, now=ran_at
    )
    assert schedule.last_status is ScheduleRunStatus.SUCCESS
    assert schedule.last_run_at == ran_at
    assert schedule.next_run_at == datetime(2026, 6, 18, 9, 0, tzinfo=UTC)


def test_claim_schedule_run_is_atomic_and_preserves_minute(
    session: Session,
    settings: Settings,
) -> None:
    report = _saved_report(session, settings)
    workspace = session.get(Workspace, report.workspace_id)
    assert workspace is not None
    user = create_user(session, email="claimer@example.com", password="Correct-password1!")
    schedule = create_report_schedule(
        session,
        workspace=workspace,
        saved_report=report,
        user=user,
        frequency=ScheduleFrequency.DAILY,
        hour_utc=9,
        minute_utc=15,
        day_of_week=None,
        day_of_month=None,
        recipients=["a@example.com"],
        now=NOW,
    )
    session.commit()
    scheduled_for = schedule.next_run_at
    ran_at = datetime(2026, 6, 17, 9, 15, tzinfo=UTC)

    assert claim_schedule_run(
        session,
        schedule,
        scheduled_for=scheduled_for,
        now=ran_at,
    )
    session.commit()
    assert schedule.next_run_at.replace(tzinfo=UTC) == datetime(
        2026, 6, 18, 9, 15, tzinfo=UTC
    )
    assert schedule.last_status is ScheduleRunStatus.ERROR
    assert schedule.last_error == INTERRUPTED_DELIVERY_ERROR

    # A stale runner holding the original due timestamp loses the CAS and
    # cannot claim or deliver the same slot again.
    assert not claim_schedule_run(
        session,
        schedule,
        scheduled_for=scheduled_for,
        now=ran_at,
    )
