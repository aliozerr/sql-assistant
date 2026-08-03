from __future__ import annotations

from typing import Any

import pytest

import sql_assistant.platform.query.governed_query_service as governed
from sql_assistant.platform.governance.data_access_policy_service import (
    POLICY_STATUS_ALLOWED,
    POLICY_STATUS_DENIED,
    DataAccessPolicyDecision,
)
from sql_assistant.platform.metadata.database_metadata_service import DatabaseSchemaMetadata
from sql_assistant.platform.query.governed_query_service import (
    GovernedQueryPolicyError,
    GovernedQuerySafetyError,
    execute_governed_readonly_query,
)
from sql_assistant.platform.query.query_execution_service import ReadOnlyQueryExecutionResult
from sql_assistant.platform.query.query_safety_service import QuerySafetyCheckResult
from sql_assistant.sql.validator import SQLValidationResult


def _execute(
    monkeypatch: pytest.MonkeyPatch,
    *,
    safety_status: str,
    policy_status: str,
    calls: list[str] | None = None,
) -> list[str]:
    """Run the central service with recording fakes and return the observed order."""

    observed_calls = calls if calls is not None else []

    def validate(*_args: object, **_kwargs: object) -> SQLValidationResult:
        observed_calls.append("validate")
        return SQLValidationResult(is_valid=True, errors=[])

    def safety(*_args: object, **_kwargs: object) -> QuerySafetyCheckResult:
        observed_calls.append("safety")
        return QuerySafetyCheckResult(
            status=safety_status,
            checks={"schema_references_known": safety_status == "passed"},
            warnings=[] if safety_status == "passed" else ["unknown reference"],
        )

    def policy(*_args: object, **_kwargs: object) -> DataAccessPolicyDecision:
        observed_calls.append("policy")
        return DataAccessPolicyDecision(
            status=policy_status,
            violations=[] if policy_status == POLICY_STATUS_ALLOWED else ["denied"],
            rule_count=1,
        )

    def execute(*_args: object, **_kwargs: object) -> ReadOnlyQueryExecutionResult:
        observed_calls.append("execute")
        return ReadOnlyQueryExecutionResult(
            columns=["value"],
            rows=[{"value": 1}],
            row_count=1,
            duration_ms=1,
            row_limit=10,
            timeout_seconds=5,
            timeout_enforced=True,
        )

    monkeypatch.setattr(governed, "validate_readonly_sql", validate)
    monkeypatch.setattr(governed, "evaluate_generated_sql_safety", safety)
    monkeypatch.setattr(governed, "evaluate_data_access_policy", policy)

    call_args: dict[str, Any] = {
        "platform_session": object(),
        "user": object(),
        "workspace": object(),
        "database_connection": object(),
        "settings": object(),
        "sql": "SELECT 1",
        "dialect": "sqlite",
        "schema": DatabaseSchemaMetadata(tables=[]),
        "row_limit": 10,
        "timeout_seconds": 5,
        "execute_query": execute,
    }
    execute_governed_readonly_query(**call_args)
    return observed_calls


def test_governed_query_runs_every_gate_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _execute(
        monkeypatch,
        safety_status="passed",
        policy_status=POLICY_STATUS_ALLOWED,
    )

    assert calls == ["validate", "safety", "policy", "execute"]


def test_governed_query_stops_before_policy_and_execution_on_safety_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    with pytest.raises(GovernedQuerySafetyError):
        _execute(
            monkeypatch,
            safety_status="warning",
            policy_status=POLICY_STATUS_ALLOWED,
            calls=calls,
        )

    assert calls == ["validate", "safety"]


def test_governed_query_stops_before_execution_on_policy_denial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    with pytest.raises(GovernedQueryPolicyError):
        _execute(
            monkeypatch,
            safety_status="passed",
            policy_status=POLICY_STATUS_DENIED,
            calls=calls,
        )

    assert calls == ["validate", "safety", "policy"]
