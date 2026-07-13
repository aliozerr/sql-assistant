"""Privacy-safe product-improvement telemetry.

Every recorded signal is metadata/hash-level. Generated SQL text is permitted
for edit and repair pairs because it is already persisted in chat message
metadata today, but result rows are never captured and question text lives
only in fields that already carry it elsewhere. Every ``record_*`` function

* no-ops when the workspace opt-out ``improvement_telemetry_enabled`` is
  ``False`` — signals are never written for opted-out workspaces, and the
  service never surfaces the opt-out state to callers.
* never raises into its caller — the pipeline and route paths must always
  succeed even if telemetry storage fails. Failures are logged instead.

The per-type payload builders are the sole source of every ``payload_json``
shape stored in the database. The HTTP ingest endpoint constructs its
payloads through them too, so an attacker cannot smuggle unexpected fields
past the whitelist even for the two HTTP-safe signal types
(``followup_chip_click`` and ``chart_override``).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ProductSignal,
    ProductSignalType,
    User,
    Workspace,
)

logger = logging.getLogger(__name__)

# Bounded upper bound on the length of any SQL text stored in a signal payload.
# The chat message metadata already truncates similarly; matching that here
# stops a pathological rerun from ballooning a signal row.
_MAX_SQL_LENGTH: Final[int] = 12000
# Bounded upper bound for any short label (chart type, error class, rule
# identifiers). Long enough for realistic values, short enough to keep any
# payload cheap to store and cheap to summarize later.
_MAX_LABEL_LENGTH: Final[int] = 200
# Cap on the ``followup_chip_click`` context's clicked-suggestion text: long
# enough for a natural-language follow-up, short enough to stay well below
# the ``chat_question_max_chars`` used elsewhere in the pipeline.
_MAX_SUGGESTION_LENGTH: Final[int] = 500


class ProductSignalPayloadError(ValueError):
    """Raised when a per-type payload builder rejects its inputs."""


def _clip(value: str, *, limit: int) -> str:
    return value if len(value) <= limit else value[:limit]


def _require_str(name: str, value: object, *, limit: int) -> str:
    if not isinstance(value, str):
        raise ProductSignalPayloadError(f"'{name}' must be a string.")
    return _clip(value, limit=limit)


def _optional_str(name: str, value: object, *, limit: int) -> str | None:
    if value is None:
        return None
    return _require_str(name, value, limit=limit)


def _require_bool(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise ProductSignalPayloadError(f"'{name}' must be a boolean.")
    return value


def _require_int(name: str, value: object, *, minimum: int = 0) -> int:
    # ``bool`` is a subclass of ``int`` in Python — reject it explicitly so a
    # forged ``True`` cannot pass as an integer count.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProductSignalPayloadError(f"'{name}' must be an integer.")
    if value < minimum:
        raise ProductSignalPayloadError(f"'{name}' must be >= {minimum}.")
    return value


def _reject_unknown(name: str, payload: dict[str, object], allowed: set[str]) -> None:
    unexpected = set(payload) - allowed
    if unexpected:
        raise ProductSignalPayloadError(
            f"{name} received unexpected fields: {sorted(unexpected)}"
        )


# ---------------------------------------------------------------------------
# Per-type payload builders — the single source of truth for payload shapes.
# ---------------------------------------------------------------------------


def build_sql_edit_pair_payload(
    *,
    source_message_id: str,
    source_sql_hash: str,
    edited_sql_hash: str,
    edited_sql: str,
    validation_passed: bool,
    execution_status: str,
) -> dict[str, object]:
    """Payload for a user-edited-SQL rerun pair (original ↔ edited)."""

    return {
        "source_message_id": _require_str(
            "source_message_id", source_message_id, limit=_MAX_LABEL_LENGTH
        ),
        "source_sql_hash": _require_str(
            "source_sql_hash", source_sql_hash, limit=_MAX_LABEL_LENGTH
        ),
        "edited_sql_hash": _require_str(
            "edited_sql_hash", edited_sql_hash, limit=_MAX_LABEL_LENGTH
        ),
        "edited_sql": _require_str("edited_sql", edited_sql, limit=_MAX_SQL_LENGTH),
        "validation_passed": _require_bool("validation_passed", validation_passed),
        "execution_status": _require_str(
            "execution_status", execution_status, limit=_MAX_LABEL_LENGTH
        ),
    }


def build_repair_pair_payload(
    *,
    failed_sql: str,
    failed_sql_hash: str,
    error_class: str,
    repaired_sql: str | None,
    repaired_sql_hash: str | None,
    succeeded: bool,
) -> dict[str, object]:
    """Payload for the pipeline's one-shot SQL execution-repair attempt."""

    payload: dict[str, object] = {
        "failed_sql": _require_str("failed_sql", failed_sql, limit=_MAX_SQL_LENGTH),
        "failed_sql_hash": _require_str(
            "failed_sql_hash", failed_sql_hash, limit=_MAX_LABEL_LENGTH
        ),
        "error_class": _require_str("error_class", error_class, limit=_MAX_LABEL_LENGTH),
        "succeeded": _require_bool("succeeded", succeeded),
    }
    payload["repaired_sql"] = (
        _optional_str("repaired_sql", repaired_sql, limit=_MAX_SQL_LENGTH)
        if repaired_sql is not None
        else None
    )
    payload["repaired_sql_hash"] = _optional_str(
        "repaired_sql_hash", repaired_sql_hash, limit=_MAX_LABEL_LENGTH
    )
    return payload


def build_clarification_outcome_payload(
    *,
    asked_question_hash: str,
    answer_hash: str,
    resulting_status: str,
) -> dict[str, object]:
    """Payload for a turn that follows a prior clarification.

    Only hashes of the clarifying question and the user's answer are stored:
    the raw text is already carried by the associated chat messages, so
    repeating it here would only duplicate data without adding signal.
    """

    return {
        "asked_question_hash": _require_str(
            "asked_question_hash", asked_question_hash, limit=_MAX_LABEL_LENGTH
        ),
        "answer_hash": _require_str(
            "answer_hash", answer_hash, limit=_MAX_LABEL_LENGTH
        ),
        "resulting_status": _require_str(
            "resulting_status", resulting_status, limit=_MAX_LABEL_LENGTH
        ),
    }


def build_policy_denial_payload(
    *,
    surface: str,
    rule_count: int,
    violation_count: int,
) -> dict[str, object]:
    """Payload for a data-access-policy denial (schema metadata only).

    ``violation_count`` is a count, not the violation strings — the raw
    violation strings name tables and columns and are already carried by the
    chat message metadata that surfaces the block to the user.
    """

    return {
        "surface": _require_str("surface", surface, limit=_MAX_LABEL_LENGTH),
        "rule_count": _require_int("rule_count", rule_count),
        "violation_count": _require_int("violation_count", violation_count),
    }


def build_followup_chip_click_payload(
    *,
    source_message_id: str,
    suggestion_index: int,
    suggestion_length: int,
) -> dict[str, object]:
    """Payload for a click on a follow-up suggestion chip.

    The frontend never sends the suggestion text itself: the length and index
    are enough to correlate with the assistant message's already-persisted
    ``followup_suggestions`` metadata (which stores the suggestion strings).
    """

    return {
        "source_message_id": _require_str(
            "source_message_id", source_message_id, limit=_MAX_LABEL_LENGTH
        ),
        "suggestion_index": _require_int("suggestion_index", suggestion_index),
        "suggestion_length": _require_int("suggestion_length", suggestion_length),
    }


def build_chart_override_payload(
    *,
    source_message_id: str,
    planned_chart_type: str,
    chosen_view: str,
) -> dict[str, object]:
    """Payload for a chart→table toggle in the result panel."""

    return {
        "source_message_id": _require_str(
            "source_message_id", source_message_id, limit=_MAX_LABEL_LENGTH
        ),
        "planned_chart_type": _require_str(
            "planned_chart_type", planned_chart_type, limit=_MAX_LABEL_LENGTH
        ),
        "chosen_view": _require_str(
            "chosen_view", chosen_view, limit=_MAX_LABEL_LENGTH
        ),
    }


# ---------------------------------------------------------------------------
# HTTP payload builders — accept caller-supplied dicts, validate strictly, and
# reject any unexpected field. Never construct a payload from arbitrary HTTP
# input directly; always route it through these helpers.
# ---------------------------------------------------------------------------


_FOLLOWUP_CHIP_CLICK_ALLOWED: Final[set[str]] = {
    "source_message_id",
    "suggestion_index",
    "suggestion_length",
}
_CHART_OVERRIDE_ALLOWED: Final[set[str]] = {
    "source_message_id",
    "planned_chart_type",
    "chosen_view",
}


def build_followup_chip_click_payload_from_context(
    context: dict[str, object],
) -> dict[str, object]:
    """Validate a caller-supplied ``followup_chip_click`` context.

    Raises :class:`ProductSignalPayloadError` when the context contains
    unexpected fields or fields with the wrong type. The HTTP endpoint uses
    this to reject payloads that try to smuggle extra keys.
    """

    _reject_unknown("followup_chip_click context", context, _FOLLOWUP_CHIP_CLICK_ALLOWED)
    return build_followup_chip_click_payload(
        source_message_id=_require_context_str(context, "source_message_id"),
        suggestion_index=_require_context_int(context, "suggestion_index"),
        suggestion_length=_require_context_int(context, "suggestion_length"),
    )


def build_chart_override_payload_from_context(
    context: dict[str, object],
) -> dict[str, object]:
    """Validate a caller-supplied ``chart_override`` context."""

    _reject_unknown("chart_override context", context, _CHART_OVERRIDE_ALLOWED)
    return build_chart_override_payload(
        source_message_id=_require_context_str(context, "source_message_id"),
        planned_chart_type=_require_context_str(context, "planned_chart_type"),
        chosen_view=_require_context_str(context, "chosen_view"),
    )


def _require_context_str(context: dict[str, object], name: str) -> str:
    if name not in context:
        raise ProductSignalPayloadError(f"'{name}' is required.")
    return _require_str(name, context[name], limit=_MAX_SUGGESTION_LENGTH)


def _require_context_int(context: dict[str, object], name: str) -> int:
    if name not in context:
        raise ProductSignalPayloadError(f"'{name}' is required.")
    return _require_int(name, context[name])


# ---------------------------------------------------------------------------
# Recorder functions — one per signal type, all no-op when the flag is off and
# all log-and-continue on failure.
# ---------------------------------------------------------------------------


def _telemetry_enabled(workspace: Workspace) -> bool:
    return bool(getattr(workspace, "improvement_telemetry_enabled", False))


def _persist(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    signal_type: ProductSignalType,
    payload: dict[str, object],
) -> ProductSignal | None:
    """Stage a signal row in the current transaction, swallowing failures."""

    try:
        signal = ProductSignal(
            workspace=workspace,
            user=user,
            signal_type=signal_type,
            payload_json=payload,
        )
        session.add(signal)
        return signal
    except Exception:  # pragma: no cover - defensive; the caller must never fail
        logger.exception(
            "product_signal.persist_failed",
            extra={"signal_type": signal_type.value},
        )
        return None


def record_sql_edit_pair(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    source_message_id: str,
    source_sql_hash: str,
    edited_sql_hash: str,
    edited_sql: str,
    validation_passed: bool,
    execution_status: str,
) -> ProductSignal | None:
    """Record an edited-SQL rerun pair, if telemetry is enabled."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_sql_edit_pair_payload(
            source_message_id=source_message_id,
            source_sql_hash=source_sql_hash,
            edited_sql_hash=edited_sql_hash,
            edited_sql=edited_sql,
            validation_passed=validation_passed,
            execution_status=execution_status,
        )
    except ProductSignalPayloadError:
        logger.exception("product_signal.sql_edit_pair.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.SQL_EDIT_PAIR,
        payload=payload,
    )


def record_repair_pair(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    failed_sql: str,
    failed_sql_hash: str,
    error_class: str,
    repaired_sql: str | None,
    repaired_sql_hash: str | None,
    succeeded: bool,
) -> ProductSignal | None:
    """Record a one-shot execution-repair before/after pair."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_repair_pair_payload(
            failed_sql=failed_sql,
            failed_sql_hash=failed_sql_hash,
            error_class=error_class,
            repaired_sql=repaired_sql,
            repaired_sql_hash=repaired_sql_hash,
            succeeded=succeeded,
        )
    except ProductSignalPayloadError:
        logger.exception("product_signal.repair_pair.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.REPAIR_PAIR,
        payload=payload,
    )


def record_clarification_outcome(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    asked_question_hash: str,
    answer_hash: str,
    resulting_status: str,
) -> ProductSignal | None:
    """Record the resolution of a prior clarification turn."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_clarification_outcome_payload(
            asked_question_hash=asked_question_hash,
            answer_hash=answer_hash,
            resulting_status=resulting_status,
        )
    except ProductSignalPayloadError:
        logger.exception("product_signal.clarification_outcome.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.CLARIFICATION_OUTCOME,
        payload=payload,
    )


def record_policy_denial(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    surface: str,
    rule_count: int,
    violation_count: int,
) -> ProductSignal | None:
    """Record a data-access-policy denial (schema metadata only)."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_policy_denial_payload(
            surface=surface,
            rule_count=rule_count,
            violation_count=violation_count,
        )
    except ProductSignalPayloadError:
        logger.exception("product_signal.policy_denial.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.POLICY_DENIAL,
        payload=payload,
    )


def record_followup_chip_click(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    context: dict[str, object],
) -> ProductSignal | None:
    """Record a follow-up-chip click reported by the frontend."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_followup_chip_click_payload_from_context(context)
    except ProductSignalPayloadError:
        logger.exception("product_signal.followup_chip_click.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.FOLLOWUP_CHIP_CLICK,
        payload=payload,
    )


def record_chart_override(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    context: dict[str, object],
) -> ProductSignal | None:
    """Record a chart→table toggle reported by the frontend."""

    if not _telemetry_enabled(workspace):
        return None
    try:
        payload = build_chart_override_payload_from_context(context)
    except ProductSignalPayloadError:
        logger.exception("product_signal.chart_override.payload_rejected")
        return None
    return _persist(
        session,
        workspace=workspace,
        user=user,
        signal_type=ProductSignalType.CHART_OVERRIDE,
        payload=payload,
    )


# ---------------------------------------------------------------------------
# HTTP dispatch — the ingest endpoint is deliberately narrow.
# ---------------------------------------------------------------------------


HTTP_ALLOWED_SIGNAL_TYPES: Final[frozenset[ProductSignalType]] = frozenset(
    {ProductSignalType.FOLLOWUP_CHIP_CLICK, ProductSignalType.CHART_OVERRIDE}
)


def record_signal_via_http(
    session: Session,
    *,
    workspace: Workspace,
    user: User | None,
    signal_type: ProductSignalType,
    context: dict[str, object],
) -> ProductSignal | None:
    """Ingest a frontend-originated signal.

    Only the two HTTP-safe signal types (``followup_chip_click`` and
    ``chart_override``) are accepted; backend-only types are rejected up
    front by the caller and never reach this function.
    """

    if signal_type is ProductSignalType.FOLLOWUP_CHIP_CLICK:
        return record_followup_chip_click(
            session, workspace=workspace, user=user, context=context
        )
    if signal_type is ProductSignalType.CHART_OVERRIDE:
        return record_chart_override(
            session, workspace=workspace, user=user, context=context
        )
    # This branch is unreachable because the router constrains the request
    # enum, but keeping it fail-closed defends against future refactors.
    raise ProductSignalPayloadError(
        f"signal_type {signal_type.value!r} cannot be ingested over HTTP."
    )


def workspace_signal_types_over_window(
    session: Session,
    *,
    workspace: Workspace,
) -> Sequence[Any]:
    """Testing helper: rows recorded in this transaction, newest first."""

    return list(
        session.query(ProductSignal)
        .filter(ProductSignal.workspace_id == workspace.id)
        .order_by(ProductSignal.created_at.desc(), ProductSignal.id.desc())
        .all()
    )
