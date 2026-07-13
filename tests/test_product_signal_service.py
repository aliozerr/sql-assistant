from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import (
    ProductSignal,
    ProductSignalType,
)
from sql_assistant.platform.observability.product_signal_service import (
    ProductSignalPayloadError,
    build_chart_override_payload,
    build_chart_override_payload_from_context,
    build_clarification_outcome_payload,
    build_followup_chip_click_payload,
    build_followup_chip_click_payload_from_context,
    build_policy_denial_payload,
    build_repair_pair_payload,
    build_sql_edit_pair_payload,
    record_chart_override,
    record_clarification_outcome,
    record_followup_chip_click,
    record_policy_denial,
    record_repair_pair,
    record_signal_via_http,
    record_sql_edit_pair,
)
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def _seed_workspace(session: Session):
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    return user, workspace


# ---------------------------------------------------------------------------
# Per-type payload builders
# ---------------------------------------------------------------------------


def test_sql_edit_pair_payload_returns_bounded_fields() -> None:
    payload = build_sql_edit_pair_payload(
        source_message_id="abcd",
        source_sql_hash="hash-1",
        edited_sql_hash="hash-2",
        edited_sql="SELECT 1",
        validation_passed=True,
        execution_status="succeeded",
    )
    assert payload == {
        "source_message_id": "abcd",
        "source_sql_hash": "hash-1",
        "edited_sql_hash": "hash-2",
        "edited_sql": "SELECT 1",
        "validation_passed": True,
        "execution_status": "succeeded",
    }


def test_sql_edit_pair_payload_rejects_bad_types() -> None:
    with pytest.raises(ProductSignalPayloadError):
        build_sql_edit_pair_payload(
            source_message_id="id",
            source_sql_hash="hash",
            edited_sql_hash="hash",
            edited_sql="SELECT 1",
            validation_passed="yes",  # type: ignore[arg-type]
            execution_status="succeeded",
        )


def test_repair_pair_payload_supports_absent_repaired_sql() -> None:
    payload = build_repair_pair_payload(
        failed_sql="SELECT * FROM missing",
        failed_sql_hash="h1",
        error_class="ReadOnlyQueryExecutionError",
        repaired_sql=None,
        repaired_sql_hash=None,
        succeeded=False,
    )
    assert payload["succeeded"] is False
    assert payload["repaired_sql"] is None
    assert payload["repaired_sql_hash"] is None


def test_clarification_outcome_payload_stores_hashes_only() -> None:
    payload = build_clarification_outcome_payload(
        asked_question_hash="h1",
        answer_hash="h2",
        resulting_status="answered",
    )
    assert set(payload) == {"asked_question_hash", "answer_hash", "resulting_status"}


def test_policy_denial_payload_stores_counts_only() -> None:
    payload = build_policy_denial_payload(
        surface="chat_pipeline",
        rule_count=3,
        violation_count=1,
    )
    assert payload == {
        "surface": "chat_pipeline",
        "rule_count": 3,
        "violation_count": 1,
    }


def test_policy_denial_payload_rejects_negative_counts() -> None:
    with pytest.raises(ProductSignalPayloadError):
        build_policy_denial_payload(surface="rerun", rule_count=-1, violation_count=0)


def test_followup_chip_click_payload_from_context_rejects_extras() -> None:
    with pytest.raises(ProductSignalPayloadError):
        build_followup_chip_click_payload_from_context(
            {
                "source_message_id": "id",
                "suggestion_index": 0,
                "suggestion_length": 20,
                "extra": "leak",  # unexpected — must reject
            }
        )


def test_followup_chip_click_payload_from_context_requires_int_index() -> None:
    with pytest.raises(ProductSignalPayloadError):
        build_followup_chip_click_payload_from_context(
            {
                "source_message_id": "id",
                "suggestion_index": True,  # bool rejected as int
                "suggestion_length": 20,
            }
        )


def test_chart_override_payload_from_context_rejects_missing_keys() -> None:
    with pytest.raises(ProductSignalPayloadError):
        build_chart_override_payload_from_context(
            {"source_message_id": "id", "planned_chart_type": "bar"}
        )


def test_chart_override_payload_from_context_accepts_whitelisted_fields() -> None:
    payload = build_chart_override_payload_from_context(
        {
            "source_message_id": "id",
            "planned_chart_type": "bar",
            "chosen_view": "table",
        }
    )
    assert payload["chosen_view"] == "table"


def test_followup_chip_click_direct_builder_defaults() -> None:
    payload = build_followup_chip_click_payload(
        source_message_id="id",
        suggestion_index=0,
        suggestion_length=42,
    )
    assert payload["suggestion_length"] == 42


def test_chart_override_direct_builder_defaults() -> None:
    payload = build_chart_override_payload(
        source_message_id="id",
        planned_chart_type="bar",
        chosen_view="chart",
    )
    assert payload["chosen_view"] == "chart"


# ---------------------------------------------------------------------------
# Recorder functions — flag on / flag off / no-raise
# ---------------------------------------------------------------------------


def _all_signals(session: Session) -> list[ProductSignal]:
    return list(session.execute(select(ProductSignal)).scalars().all())


def test_record_sql_edit_pair_writes_when_flag_is_on(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    assert workspace.improvement_telemetry_enabled is True

    signal = record_sql_edit_pair(
        session,
        workspace=workspace,
        user=user,
        source_message_id="abcd",
        source_sql_hash="hash-1",
        edited_sql_hash="hash-2",
        edited_sql="SELECT 1",
        validation_passed=True,
        execution_status="succeeded",
    )
    session.flush()
    stored = _all_signals(session)
    assert signal is not None
    assert stored[0].signal_type is ProductSignalType.SQL_EDIT_PAIR
    assert stored[0].payload_json["edited_sql"] == "SELECT 1"
    assert stored[0].workspace_id == workspace.id
    assert stored[0].user_id == user.id


def test_record_sql_edit_pair_is_noop_when_flag_is_off(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    workspace.improvement_telemetry_enabled = False
    session.flush()

    signal = record_sql_edit_pair(
        session,
        workspace=workspace,
        user=user,
        source_message_id="abcd",
        source_sql_hash="hash-1",
        edited_sql_hash="hash-2",
        edited_sql="SELECT 1",
        validation_passed=True,
        execution_status="succeeded",
    )
    assert signal is None
    assert _all_signals(session) == []


def test_record_repair_pair_records_success(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    signal = record_repair_pair(
        session,
        workspace=workspace,
        user=user,
        failed_sql="SELECT * FROM missing",
        failed_sql_hash="h1",
        error_class="ReadOnlyQueryExecutionError",
        repaired_sql="SELECT * FROM existing",
        repaired_sql_hash="h2",
        succeeded=True,
    )
    session.flush()
    assert signal is not None
    stored = _all_signals(session)
    assert stored[0].signal_type is ProductSignalType.REPAIR_PAIR
    assert stored[0].payload_json["succeeded"] is True


def test_record_clarification_outcome_stores_hashes(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    record_clarification_outcome(
        session,
        workspace=workspace,
        user=user,
        asked_question_hash="h-ask",
        answer_hash="h-ans",
        resulting_status="answered",
    )
    session.flush()
    stored = _all_signals(session)
    assert stored[0].signal_type is ProductSignalType.CLARIFICATION_OUTCOME
    assert stored[0].payload_json["resulting_status"] == "answered"


def test_record_policy_denial_stores_counts(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    record_policy_denial(
        session,
        workspace=workspace,
        user=user,
        surface="chat_pipeline",
        rule_count=2,
        violation_count=1,
    )
    session.flush()
    stored = _all_signals(session)
    assert stored[0].signal_type is ProductSignalType.POLICY_DENIAL
    assert stored[0].payload_json == {
        "surface": "chat_pipeline",
        "rule_count": 2,
        "violation_count": 1,
    }


def test_record_followup_chip_click_records_context(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    record_followup_chip_click(
        session,
        workspace=workspace,
        user=user,
        context={
            "source_message_id": "msg-1",
            "suggestion_index": 0,
            "suggestion_length": 42,
        },
    )
    session.flush()
    stored = _all_signals(session)
    assert stored[0].signal_type is ProductSignalType.FOLLOWUP_CHIP_CLICK


def test_record_chart_override_ignores_bad_payloads(session: Session) -> None:
    """Bad context is dropped (payload builder raises, recorder logs-and-continues)."""

    user, workspace = _seed_workspace(session)
    record_chart_override(
        session,
        workspace=workspace,
        user=user,
        context={"source_message_id": "msg-1"},  # missing required fields
    )
    session.flush()
    assert _all_signals(session) == []


def test_record_signal_via_http_dispatches_by_type(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    record_signal_via_http(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.CHART_OVERRIDE,
        context={
            "source_message_id": "msg-1",
            "planned_chart_type": "bar",
            "chosen_view": "table",
        },
    )
    session.flush()
    stored = _all_signals(session)
    assert stored[0].signal_type is ProductSignalType.CHART_OVERRIDE


def test_record_signal_via_http_refuses_backend_only_type(session: Session) -> None:
    _user, workspace = _seed_workspace(session)
    with pytest.raises(ProductSignalPayloadError):
        record_signal_via_http(
            session,
            workspace=workspace,
            user=None,
            signal_type=ProductSignalType.SQL_EDIT_PAIR,
            context={},
        )


def test_all_recorders_noop_when_flag_is_off(session: Session) -> None:
    user, workspace = _seed_workspace(session)
    workspace.improvement_telemetry_enabled = False
    session.flush()

    record_sql_edit_pair(
        session,
        workspace=workspace,
        user=user,
        source_message_id="a",
        source_sql_hash="h",
        edited_sql_hash="h",
        edited_sql="SELECT 1",
        validation_passed=True,
        execution_status="succeeded",
    )
    record_repair_pair(
        session,
        workspace=workspace,
        user=user,
        failed_sql="SELECT 1",
        failed_sql_hash="h",
        error_class="E",
        repaired_sql=None,
        repaired_sql_hash=None,
        succeeded=False,
    )
    record_clarification_outcome(
        session,
        workspace=workspace,
        user=user,
        asked_question_hash="h",
        answer_hash="h",
        resulting_status="answered",
    )
    record_policy_denial(
        session,
        workspace=workspace,
        user=user,
        surface="chat_pipeline",
        rule_count=1,
        violation_count=1,
    )
    record_followup_chip_click(
        session,
        workspace=workspace,
        user=user,
        context={
            "source_message_id": "id",
            "suggestion_index": 0,
            "suggestion_length": 4,
        },
    )
    record_chart_override(
        session,
        workspace=workspace,
        user=user,
        context={
            "source_message_id": "id",
            "planned_chart_type": "bar",
            "chosen_view": "table",
        },
    )
    session.flush()
    assert _all_signals(session) == []
