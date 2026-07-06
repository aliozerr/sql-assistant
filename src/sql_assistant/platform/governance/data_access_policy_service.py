"""Deny-based table/column access policies enforced before query execution.

Workspace owners/admins can attach ``deny_table`` / ``deny_column`` rules to a
database connection (``DataAccessPolicyRule``); this module decides, for a
given user and generated (or user-edited) SQL statement, whether execution may
proceed. The decision runs after read-only validation and the deterministic
safety check, and before ``execute_readonly_query`` — it is the last gate in
front of the database.

Enforcement is **fail-closed** by design:

- Rules apply to workspace members; owners and admins always bypass them.
- The statement's real table/column reads are resolved with sqlglot's
  ``qualify`` optimizer against the connection's schema metadata, which
  expands ``SELECT *`` into concrete columns and attributes every column to
  its source table (through aliases, CTEs, subqueries, and set operations).
- Anything that cannot be fully resolved — unknown tables or columns,
  ambiguous references, a missing/empty schema snapshot, or a parse failure —
  denies the query whenever the connection has any rules at all. A policy that
  cannot be evaluated precisely never falls open.

Connections without rules short-circuit to ``not_applicable`` with zero
behavioral change, so existing workspaces are unaffected until an admin
creates the first rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

import sqlglot
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlglot import expressions as exp
from sqlglot.errors import OptimizeError, ParseError
from sqlglot.optimizer.qualify import qualify

from sql_assistant.platform.metadata.database_metadata_service import DatabaseSchemaMetadata
from sql_assistant.platform.models import (
    DataAccessPolicyRule,
    DataAccessPolicyRuleType,
    DatabaseConnection,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)

_MANAGER_ROLES = {WorkspaceRole.OWNER, WorkspaceRole.ADMIN}

POLICY_STATUS_NOT_APPLICABLE = "not_applicable"
POLICY_STATUS_ALLOWED = "allowed"
POLICY_STATUS_DENIED = "denied"


@dataclass(frozen=True)
class DataAccessPolicyDecision:
    """Outcome of evaluating the connection's policy rules for one statement."""

    status: str
    violations: list[str] = field(default_factory=list)
    rule_count: int = 0
    bypass_reason: str | None = None

    @property
    def is_denied(self) -> bool:
        return self.status == POLICY_STATUS_DENIED


class DataAccessPolicyRuleError(ValueError):
    """Base error for a data access policy rule management failure."""


class DataAccessPolicyRuleValidationError(DataAccessPolicyRuleError):
    """Raised when a rule's identifiers are invalid for its rule type."""


class DataAccessPolicyRuleNotFoundError(DataAccessPolicyRuleError):
    """Raised when a policy rule does not exist on the connection."""


def normalize_policy_identifier(name: str) -> str:
    """Normalize a table/column identifier for case-insensitive rule matching."""

    return name.strip().strip('"').lower()


def list_data_access_policy_rules(
    session: Session,
    database_connection: DatabaseConnection,
) -> list[DataAccessPolicyRule]:
    """Return the policy rules attached to a connection, oldest first."""

    statement = (
        select(DataAccessPolicyRule)
        .where(
            DataAccessPolicyRule.database_connection_id == database_connection.id,
        )
        .order_by(DataAccessPolicyRule.created_at)
    )
    return list(session.scalars(statement).all())


def create_data_access_policy_rule(
    session: Session,
    *,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    rule_type: DataAccessPolicyRuleType,
    table_name: str,
    column_name: str | None = None,
) -> tuple[DataAccessPolicyRule, bool]:
    """Create one deny rule on a connection, returning ``(rule, created)``.

    Identifiers are normalized with :func:`normalize_policy_identifier` before
    storage so rules always match case-insensitively. Creation is idempotent,
    mirroring the connection access grants: re-creating an identical rule
    returns the existing row with ``created=False`` instead of raising.

    Raises :class:`DataAccessPolicyRuleValidationError` when the normalized
    table name is empty, when a ``deny_column`` rule is missing a column name,
    or when a ``deny_table`` rule carries one.
    """

    normalized_table = normalize_policy_identifier(table_name)
    normalized_column = normalize_policy_identifier(column_name or "")
    if not normalized_table:
        raise DataAccessPolicyRuleValidationError(
            "A table name is required for a policy rule."
        )
    if rule_type == DataAccessPolicyRuleType.DENY_COLUMN and not normalized_column:
        raise DataAccessPolicyRuleValidationError(
            "A column name is required for a deny_column rule."
        )
    if rule_type == DataAccessPolicyRuleType.DENY_TABLE and normalized_column:
        raise DataAccessPolicyRuleValidationError(
            "A deny_table rule must not name a column."
        )

    existing = session.scalars(
        select(DataAccessPolicyRule).where(
            DataAccessPolicyRule.database_connection_id == database_connection.id,
            DataAccessPolicyRule.rule_type == rule_type,
            DataAccessPolicyRule.table_name == normalized_table,
            DataAccessPolicyRule.column_name == normalized_column,
        )
    ).one_or_none()
    if existing is not None:
        return existing, False

    rule = DataAccessPolicyRule(
        workspace_id=workspace.id,
        database_connection_id=database_connection.id,
        rule_type=rule_type,
        table_name=normalized_table,
        column_name=normalized_column,
    )
    session.add(rule)
    session.flush()
    return rule, True


def delete_data_access_policy_rule(
    session: Session,
    *,
    database_connection: DatabaseConnection,
    rule_id: UUID,
) -> DataAccessPolicyRule:
    """Delete one policy rule by id and return the removed row.

    Raises :class:`DataAccessPolicyRuleNotFoundError` when the rule does not
    exist on this connection, so callers can map it to a 404 without leaking
    rules that belong to other connections.
    """

    rule = session.scalars(
        select(DataAccessPolicyRule).where(
            DataAccessPolicyRule.id == rule_id,
            DataAccessPolicyRule.database_connection_id == database_connection.id,
        )
    ).one_or_none()
    if rule is None:
        raise DataAccessPolicyRuleNotFoundError(
            "No such policy rule exists for this connection."
        )
    session.delete(rule)
    session.flush()
    return rule


def evaluate_data_access_policy(
    session: Session,
    *,
    user: User | None,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    sql: str,
    dialect: str,
    schema: DatabaseSchemaMetadata | None,
) -> DataAccessPolicyDecision:
    """Decide whether the statement may execute under the connection's rules.

    Returns ``not_applicable`` when the connection has no rules (the common
    case, checked with one indexed query), ``allowed`` when the caller is an
    owner/admin or no rule is violated, and ``denied`` otherwise — including
    every case where the statement's references cannot be resolved precisely
    enough to prove it safe.
    """

    rules = list_data_access_policy_rules(session, database_connection)
    if not rules:
        return DataAccessPolicyDecision(status=POLICY_STATUS_NOT_APPLICABLE)

    if user is None:
        return DataAccessPolicyDecision(
            status=POLICY_STATUS_DENIED,
            violations=[
                "Data access policy requires an authenticated user context."
            ],
            rule_count=len(rules),
        )

    if _is_workspace_manager(session, workspace, user):
        return DataAccessPolicyDecision(
            status=POLICY_STATUS_ALLOWED,
            rule_count=len(rules),
            bypass_reason="workspace_manager",
        )

    if schema is None or not schema.tables:
        return DataAccessPolicyDecision(
            status=POLICY_STATUS_DENIED,
            violations=[
                "Data access policy requires schema metadata for this "
                "connection; run metadata discovery and retry."
            ],
            rule_count=len(rules),
        )

    violations = _find_policy_violations(
        sql=sql, dialect=dialect, schema=schema, rules=rules
    )
    if violations:
        return DataAccessPolicyDecision(
            status=POLICY_STATUS_DENIED,
            violations=violations,
            rule_count=len(rules),
        )
    return DataAccessPolicyDecision(
        status=POLICY_STATUS_ALLOWED,
        rule_count=len(rules),
    )


def serialize_data_access_policy_metadata(
    decision: DataAccessPolicyDecision,
) -> dict[str, object]:
    """Serialize a policy decision for assistant message metadata."""

    metadata: dict[str, object] = {
        "status": decision.status,
        "violations": decision.violations,
        "rule_count": decision.rule_count,
    }
    if decision.bypass_reason is not None:
        metadata["bypass_reason"] = decision.bypass_reason
    return metadata


def _is_workspace_manager(
    session: Session,
    workspace: Workspace,
    user: User,
) -> bool:
    membership = session.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == user.id,
        )
    ).first()
    return membership is not None and membership.role in _MANAGER_ROLES


def _find_policy_violations(
    *,
    sql: str,
    dialect: str,
    schema: DatabaseSchemaMetadata,
    rules: list[DataAccessPolicyRule],
) -> list[str]:
    """Resolve the statement's reads and match them against the deny rules.

    Any resolution failure produces a violation instead of a pass: the policy
    gate refuses to guess what an unresolvable statement would read.
    """

    denied_tables = {
        normalize_policy_identifier(rule.table_name)
        for rule in rules
        if rule.rule_type == DataAccessPolicyRuleType.DENY_TABLE
    }
    denied_columns = {
        (
            normalize_policy_identifier(rule.table_name),
            normalize_policy_identifier(rule.column_name),
        )
        for rule in rules
        if rule.rule_type == DataAccessPolicyRuleType.DENY_COLUMN
    }

    try:
        expression = sqlglot.parse_one(sql, read=dialect)
    except ParseError as error:
        return [f"Data access policy could not parse the statement: {error}"]

    try:
        qualified = qualify(
            expression,
            schema=_sqlglot_schema_mapping(schema),
            dialect=dialect,
        )
    except OptimizeError as error:
        return [
            "Data access policy could not resolve every table and column "
            f"reference, so the statement was blocked: {error}"
        ]

    violations: set[str] = set()

    table_names_by_ref = _table_names_by_reference(qualified)
    for referenced_table in set().union(*table_names_by_ref.values(), set()):
        if referenced_table in denied_tables:
            violations.add(f"Access to table '{referenced_table}' is denied by policy.")

    output_aliases = _select_output_aliases(qualified)
    for column in qualified.find_all(exp.Column):
        column_name = normalize_policy_identifier(column.name)
        if not column_name or column_name == "*":
            continue
        table_reference = normalize_policy_identifier(column.table or "")
        if not table_reference:
            # qualify leaves only projection-output aliases (e.g. ORDER BY s)
            # without a table; anything else unattributed is refused.
            if column_name in output_aliases:
                continue
            violations.add(
                f"Column '{column.name}' could not be attributed to a table "
                "and was blocked by policy."
            )
            continue
        candidate_tables = table_names_by_ref.get(table_reference)
        if candidate_tables is None:
            # References into CTE/derived-table projections: the underlying
            # base-table reads already appear as qualified columns elsewhere
            # in the tree, so the projection alias itself carries no new read.
            continue
        # The same alias can point at different tables in different scopes;
        # a column matching a denied (table, column) pair for ANY candidate
        # denies, so alias reuse can only over-deny, never under-deny.
        for candidate_table in candidate_tables:
            if (candidate_table, column_name) in denied_columns:
                violations.add(
                    f"Access to column '{candidate_table}.{column_name}' is "
                    "denied by policy."
                )

    return sorted(violations)


def _sqlglot_schema_mapping(schema: DatabaseSchemaMetadata) -> dict[str, object]:
    """Build the {table: {column: type}} mapping sqlglot's qualify expects."""

    return {
        table.name: {column.name: column.data_type or "TEXT" for column in table.columns}
        for table in schema.tables
    }


def _table_names_by_reference(qualified: exp.Expr) -> dict[str, set[str]]:
    """Map alias/name references to every table name they may resolve to.

    A reference maps to a *set* because the same alias can be reused for
    different tables in different scopes; downstream checks treat a column as
    a read of every candidate, so ambiguity only over-denies. CTE references
    appear as ``exp.Table`` nodes too; when a CTE name shadows a real schema
    table the name stays in the map, which makes the check deliberately
    conservative (a CTE named after a denied table denies).
    """

    mapping: dict[str, set[str]] = {}
    for table in qualified.find_all(exp.Table):
        table_name = normalize_policy_identifier(table.name)
        if not table_name:
            continue
        reference = normalize_policy_identifier(table.alias or "") or table_name
        mapping.setdefault(reference, set()).add(table_name)
        mapping.setdefault(table_name, set()).add(table_name)
    return mapping


def _select_output_aliases(qualified: exp.Expr) -> set[str]:
    """Return projection aliases that may legally appear without a table."""

    aliases: set[str] = set()
    for select_expression in qualified.find_all(exp.Select):
        for projection in select_expression.expressions:
            alias_or_name = projection.alias_or_name
            if alias_or_name:
                aliases.add(normalize_policy_identifier(alias_or_name))
    return aliases
