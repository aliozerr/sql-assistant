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

Multi-schema semantics (over-denying is acceptable, under-denying never is):

- A **bare** rule (``customer``) denies that table name in *every* schema.
- A **qualified** rule (``sales.customer``) denies only that schema's table.
- A reference whose schema cannot be determined — an unqualified reference, or
  a table in the connection's default schema, both of which carry no schema —
  is denied by *any* rule naming that table, qualified or not. The engine
  refuses to assume an unqualified ``customer`` is the schema the rule does not
  cover.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import cast
from uuid import UUID

import sqlglot
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlglot import expressions as exp
from sqlglot.errors import ParseError, SqlglotError
from sqlglot.optimizer.qualify import qualify

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseSchemaMetadata,
    qualified_foreign_key_target,
    qualified_table_name,
    qualify_table_name,
)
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

# Key the connection's default schema under the empty string in the nested
# sqlglot mapping: sqlglot requires one uniform nesting depth, and the default
# schema's real name is deliberately not stored on the metadata (that omission
# is what keeps single-schema schema hashes stable).
_DEFAULT_SCHEMA_KEY = ""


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


@dataclass(frozen=True)
class DataAccessPromptProjection:
    """Schema and context restrictions safe to expose to an LLM provider."""

    schema: DatabaseSchemaMetadata
    status: str
    rule_count: int
    removed_table_count: int = 0
    removed_column_count: int = 0
    restrict_related_context: bool = False


class DataAccessPolicyRuleError(ValueError):
    """Base error for a data access policy rule management failure."""


class DataAccessPolicyRuleValidationError(DataAccessPolicyRuleError):
    """Raised when a rule's identifiers are invalid for its rule type."""


class DataAccessPolicyRuleNotFoundError(DataAccessPolicyRuleError):
    """Raised when a policy rule does not exist on the connection."""


def normalize_policy_identifier(name: str) -> str:
    """Normalize a table/column identifier for case-insensitive rule matching.

    Handles the dotted, schema-qualified form (``"Sales"."Customer"`` →
    ``sales.customer``) so a rule may name either a bare table or one specific
    schema's table. Each part is stripped and unquoted independently; a trailing
    or leading empty part is dropped so ``sales.`` normalizes to ``sales``.
    """

    parts = [part.strip().strip('"').strip().lower() for part in name.split(".")]
    return ".".join(part for part in parts if part)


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
    if normalized_table.count(".") > 1:
        raise DataAccessPolicyRuleValidationError(
            "A table name must be either 'table' or 'schema.table'."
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


def project_schema_for_data_access_policy(
    session: Session,
    *,
    user: User | None,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
) -> DataAccessPromptProjection:
    """Remove policy-denied schema details before any LLM prompt is built.

    Managers retain the complete schema because they bypass deny rules. For a
    member, denied tables and columns are removed together with keys, indexes,
    foreign-key hints, and sample values attached to those objects. Related
    memory/conversation/routine context must also be withheld because it may
    describe values or SQL captured before the current policy was installed.
    """

    rules = list_data_access_policy_rules(session, database_connection)
    if not rules:
        return DataAccessPromptProjection(
            schema=schema,
            status=POLICY_STATUS_NOT_APPLICABLE,
            rule_count=0,
        )
    if user is not None and _is_workspace_manager(session, workspace, user):
        return DataAccessPromptProjection(
            schema=schema,
            status="bypassed",
            rule_count=len(rules),
        )
    if user is None:
        return DataAccessPromptProjection(
            schema=DatabaseSchemaMetadata(tables=[]),
            status=POLICY_STATUS_DENIED,
            rule_count=len(rules),
            removed_table_count=len(schema.tables),
            removed_column_count=sum(len(table.columns) for table in schema.tables),
            restrict_related_context=True,
        )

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
    projected_tables = []
    removed_table_count = 0
    removed_column_count = 0
    for table in schema.tables:
        table_reference = normalize_policy_identifier(qualified_table_name(table))
        if _is_denied_table(table_reference, denied_tables):
            removed_table_count += 1
            removed_column_count += len(table.columns)
            continue

        allowed_columns = [
            column
            for column in table.columns
            if not _is_denied_column(
                table_reference,
                normalize_policy_identifier(column.name),
                denied_columns,
            )
        ]
        allowed_column_names = {column.name for column in allowed_columns}
        removed_column_count += len(table.columns) - len(allowed_columns)
        allowed_foreign_keys = []
        for foreign_key in table.foreign_keys:
            target = normalize_policy_identifier(
                qualified_foreign_key_target(foreign_key) or ""
            )
            if any(
                column not in allowed_column_names
                for column in foreign_key.constrained_columns
            ):
                continue
            if target and _is_denied_table(target, denied_tables):
                continue
            if target and any(
                _is_denied_column(
                    target,
                    normalize_policy_identifier(column),
                    denied_columns,
                )
                for column in foreign_key.referred_columns
            ):
                continue
            allowed_foreign_keys.append(foreign_key)

        projected_tables.append(
            replace(
                table,
                columns=allowed_columns,
                primary_key_columns=[
                    column
                    for column in table.primary_key_columns
                    if column in allowed_column_names
                ],
                foreign_keys=allowed_foreign_keys,
                indexes=[
                    index
                    for index in table.indexes
                    if all(column in allowed_column_names for column in index.column_names)
                ],
            )
        )

    return DataAccessPromptProjection(
        schema=DatabaseSchemaMetadata(tables=projected_tables),
        status="filtered",
        rule_count=len(rules),
        removed_table_count=removed_table_count,
        removed_column_count=removed_column_count,
        restrict_related_context=True,
    )


def serialize_data_access_prompt_projection(
    projection: DataAccessPromptProjection,
) -> dict[str, object]:
    """Return counts and status only; never expose denied object names."""

    return {
        "status": projection.status,
        "rule_count": projection.rule_count,
        "removed_table_count": projection.removed_table_count,
        "removed_column_count": projection.removed_column_count,
        "related_context_restricted": projection.restrict_related_context,
    }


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
    except SqlglotError as error:
        # Covers OptimizeError (unknown/ambiguous columns) and SchemaError
        # (ambiguous or wrongly-qualified table names across schemas): both mean
        # the statement's reads are not knowable, so it is blocked.
        return [
            "Data access policy could not resolve every table and column "
            f"reference, so the statement was blocked: {error}"
        ]

    violations: set[str] = set()

    table_names_by_ref = _table_names_by_reference(qualified)
    for referenced_table in set().union(*table_names_by_ref.values(), set()):
        if _is_denied_table(referenced_table, denied_tables):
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
            if _is_denied_column(candidate_table, column_name, denied_columns):
                violations.add(
                    f"Access to column '{candidate_table}.{column_name}' is "
                    "denied by policy."
                )

    return sorted(violations)


def _split_policy_identifier(identifier: str) -> tuple[str | None, str]:
    """Split a normalized identifier into ``(schema, name)``; schema may be None."""

    schema_name, separator, table_name = identifier.rpartition(".")
    return (schema_name if separator else None), table_name


def _table_identifier_matches(reference: str, rule_identifier: str) -> bool:
    """Return whether a resolved table reference is covered by a rule's name.

    Fail-closed by construction:

    - the table names must match (that part is never guessed);
    - a bare rule covers the table in every schema;
    - a qualified rule covers its own schema, and also covers a reference whose
      schema is unknown (unqualified or default-schema), because proving such a
      reference is *not* the rule's table would require guessing.
    """

    reference_schema, reference_table = _split_policy_identifier(reference)
    rule_schema, rule_table = _split_policy_identifier(rule_identifier)
    if reference_table != rule_table:
        return False
    if rule_schema is None:
        return True
    return reference_schema is None or reference_schema == rule_schema


def _is_denied_table(reference: str, denied_tables: set[str]) -> bool:
    """Return whether any deny_table rule covers this table reference."""

    return any(
        _table_identifier_matches(reference, rule_identifier)
        for rule_identifier in denied_tables
    )


def _is_denied_column(
    reference: str,
    column_name: str,
    denied_columns: set[tuple[str, str]],
) -> bool:
    """Return whether any deny_column rule covers this table/column reference."""

    return any(
        rule_column == column_name
        and _table_identifier_matches(reference, rule_identifier)
        for rule_identifier, rule_column in denied_columns
    )


def _sqlglot_schema_mapping(schema: DatabaseSchemaMetadata) -> dict[str, object]:
    """Build the column-type mapping sqlglot's ``qualify`` resolves against.

    Single-schema metadata keeps the flat ``{table: {column: type}}`` shape.
    As soon as one table lives outside the default schema the mapping becomes
    nested (``{schema: {table: {column: type}}}``) so ``qualify`` can attribute
    ``sales.customer`` and ``person.customer`` separately — sqlglot rejects
    mixed nesting depths, so default-schema tables move under
    ``_DEFAULT_SCHEMA_KEY`` in that case rather than staying at the top level.
    """

    if not any(table.schema_name for table in schema.tables):
        return {
            table.name: {column.name: column.data_type or "TEXT" for column in table.columns}
            for table in schema.tables
        }

    nested: dict[str, dict[str, dict[str, str]]] = {}
    for table in schema.tables:
        schema_key = table.schema_name or _DEFAULT_SCHEMA_KEY
        nested.setdefault(schema_key, {})[table.name] = {
            column.name: column.data_type or "TEXT" for column in table.columns
        }
    return cast(dict[str, object], nested)


def _table_names_by_reference(qualified: exp.Expr) -> dict[str, set[str]]:
    """Map alias/name references to every table name they may resolve to.

    Table names are keyed by their **qualified** form (``sales.customer``) so
    the same bare name in two schemas stays two distinct reads; a table in the
    default schema has no schema part and keeps its bare name. Each reference
    maps to a *set* because the same alias can be reused for different tables
    in different scopes, and because a bare reference in a multi-schema database
    may stand for several candidates; downstream checks treat a column as a read
    of every candidate, so ambiguity only over-denies. CTE references appear as
    ``exp.Table`` nodes too; when a CTE name shadows a real schema table the
    name stays in the map, which makes the check deliberately conservative (a
    CTE named after a denied table denies).
    """

    mapping: dict[str, set[str]] = {}
    for table in qualified.find_all(exp.Table):
        table_name = normalize_policy_identifier(table.name)
        if not table_name:
            continue
        schema_name = normalize_policy_identifier(table.db or "")
        qualified_name = qualify_table_name(schema_name or None, table_name)
        reference = normalize_policy_identifier(table.alias or "") or table_name
        mapping.setdefault(reference, set()).add(qualified_name)
        mapping.setdefault(table_name, set()).add(qualified_name)
        mapping.setdefault(qualified_name, set()).add(qualified_name)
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
