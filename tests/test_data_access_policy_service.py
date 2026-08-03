from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.db.base import Base
from sql_assistant.platform.governance.data_access_policy_service import (
    POLICY_STATUS_ALLOWED,
    POLICY_STATUS_DENIED,
    POLICY_STATUS_NOT_APPLICABLE,
    DataAccessPolicyRuleValidationError,
    create_data_access_policy_rule,
    evaluate_data_access_policy,
    normalize_policy_identifier,
    project_schema_for_data_access_policy,
    serialize_data_access_policy_metadata,
    serialize_data_access_prompt_projection,
)
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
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


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def context(session: Session) -> dict[str, object]:
    owner = User(email="owner@example.com", hashed_password="x")
    member = User(email="member@example.com", hashed_password="x")
    outsider = User(email="outsider@example.com", hashed_password="x")
    session.add_all([owner, member, outsider])
    session.flush()
    workspace = Workspace(name="Acme", slug="acme")
    session.add(workspace)
    session.flush()
    session.add_all(
        [
            WorkspaceMember(
                workspace_id=workspace.id, user_id=owner.id, role=WorkspaceRole.OWNER
            ),
            WorkspaceMember(
                workspace_id=workspace.id, user_id=member.id, role=WorkspaceRole.MEMBER
            ),
        ]
    )
    connection = DatabaseConnection(
        workspace_id=workspace.id,
        name="warehouse",
        provider_type=DatabaseProviderType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="warehouse",
        username="reader",
        encrypted_password="enc",
    )
    session.add(connection)
    session.commit()
    return {
        "owner": owner,
        "member": member,
        "outsider": outsider,
        "workspace": workspace,
        "connection": connection,
    }


SCHEMA = DatabaseSchemaMetadata(
    tables=[
        DatabaseTableMetadata(
            name="employees",
            columns=[
                DatabaseColumnMetadata(name="id", data_type="integer", is_nullable=False),
                DatabaseColumnMetadata(name="name", data_type="text", is_nullable=False),
                DatabaseColumnMetadata(name="salary", data_type="integer", is_nullable=True),
                DatabaseColumnMetadata(name="dept_id", data_type="integer", is_nullable=True),
            ],
        ),
        DatabaseTableMetadata(
            name="departments",
            columns=[
                DatabaseColumnMetadata(name="id", data_type="integer", is_nullable=False),
                DatabaseColumnMetadata(name="name", data_type="text", is_nullable=False),
            ],
        ),
        DatabaseTableMetadata(
            name="audit_secrets",
            columns=[
                DatabaseColumnMetadata(name="id", data_type="integer", is_nullable=False),
                DatabaseColumnMetadata(name="token", data_type="text", is_nullable=False),
            ],
        ),
    ]
)


def _table(
    name: str,
    schema_name: str | None,
    column_names: list[str],
) -> DatabaseTableMetadata:
    return DatabaseTableMetadata(
        name=name,
        schema_name=schema_name,
        columns=[
            DatabaseColumnMetadata(name=column, data_type="text", is_nullable=True)
            for column in column_names
        ],
    )


# Two schemas own a `customer` table, one table name is unique across schemas,
# and one table lives in the connection's default schema (no qualifier at all).
MULTI_SCHEMA = DatabaseSchemaMetadata(
    tables=[
        _table("customer", "sales", ["id", "name", "region_id"]),
        _table("customer", "person", ["id", "name", "email"]),
        _table("orders", "sales", ["id", "customer_id", "total"]),
        _table("audit", None, ["id", "note"]),
    ]
)


def add_rule(
    session: Session,
    context: dict[str, object],
    rule_type: DataAccessPolicyRuleType,
    table_name: str,
    column_name: str = "",
) -> None:
    workspace = context["workspace"]
    connection = context["connection"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    session.add(
        DataAccessPolicyRule(
            workspace_id=workspace.id,
            database_connection_id=connection.id,
            rule_type=rule_type,
            table_name=normalize_policy_identifier(table_name),
            column_name=normalize_policy_identifier(column_name),
        )
    )
    session.commit()


def evaluate(
    session: Session,
    context: dict[str, object],
    sql: str,
    *,
    user_key: str = "member",
    schema: DatabaseSchemaMetadata | None = SCHEMA,
):
    user = context[user_key] if user_key else None
    workspace = context["workspace"]
    connection = context["connection"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    assert user is None or isinstance(user, User)
    return evaluate_data_access_policy(
        session,
        user=user,
        workspace=workspace,
        database_connection=connection,
        sql=sql,
        dialect="postgres",
        schema=schema,
    )


def test_no_rules_is_not_applicable(session: Session, context: dict[str, object]) -> None:
    decision = evaluate(session, context, "SELECT salary FROM employees")
    assert decision.status == POLICY_STATUS_NOT_APPLICABLE
    assert decision.rule_count == 0
    assert not decision.violations


def test_owner_bypasses_rules(session: Session, context: dict[str, object]) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(
        session, context, "SELECT * FROM employees", user_key="owner"
    )
    assert decision.status == POLICY_STATUS_ALLOWED
    assert decision.bypass_reason == "workspace_manager"


def test_missing_user_denies_when_rules_exist(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(session, context, "SELECT 1", user_key="")
    assert decision.status == POLICY_STATUS_DENIED


def test_prompt_projection_removes_denied_tables_columns_and_values(
    session: Session,
    context: dict[str, object],
) -> None:
    add_rule(
        session,
        context,
        DataAccessPolicyRuleType.DENY_COLUMN,
        "employees",
        "salary",
    )
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "audit_secrets")
    workspace = context["workspace"]
    connection = context["connection"]
    member = context["member"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    assert isinstance(member, User)
    schema_with_sample = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name=table.name,
                columns=[
                    DatabaseColumnMetadata(
                        name=column.name,
                        data_type=column.data_type,
                        is_nullable=column.is_nullable,
                        sample_values=["secret-sample"]
                        if column.name == "salary"
                        else [],
                    )
                    for column in table.columns
                ],
            )
            for table in SCHEMA.tables
        ]
    )

    projection = project_schema_for_data_access_policy(
        session,
        user=member,
        workspace=workspace,
        database_connection=connection,
        schema=schema_with_sample,
    )

    tables = {table.name: table for table in projection.schema.tables}
    assert set(tables) == {"employees", "departments"}
    assert {column.name for column in tables["employees"].columns} == {
        "id",
        "name",
        "dept_id",
    }
    assert "secret-sample" not in repr(projection.schema)
    assert projection.restrict_related_context is True
    assert serialize_data_access_prompt_projection(projection) == {
        "status": "filtered",
        "rule_count": 2,
        "removed_table_count": 1,
        "removed_column_count": 3,
        "related_context_restricted": True,
    }


def test_prompt_projection_preserves_full_schema_for_manager(
    session: Session,
    context: dict[str, object],
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    workspace = context["workspace"]
    connection = context["connection"]
    owner = context["owner"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    assert isinstance(owner, User)

    projection = project_schema_for_data_access_policy(
        session,
        user=owner,
        workspace=workspace,
        database_connection=connection,
        schema=SCHEMA,
    )

    assert projection.schema is SCHEMA
    assert projection.status == "bypassed"
    assert projection.restrict_related_context is False


def test_non_manager_member_without_membership_row_denies(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(
        session, context, "SELECT id FROM departments", user_key="outsider"
    )
    # An outsider is not a manager; rules still evaluate (and pass here), but
    # they never receive the manager bypass.
    assert decision.status == POLICY_STATUS_ALLOWED
    assert decision.bypass_reason is None


def test_denied_table_direct_reference(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(session, context, "SELECT id FROM employees")
    assert decision.is_denied
    assert "employees" in decision.violations[0]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT e.id FROM employees e",
        "SELECT d.name FROM departments d JOIN employees e ON e.dept_id = d.id",
        "SELECT id FROM departments WHERE id IN (SELECT dept_id FROM employees)",
        "WITH t AS (SELECT dept_id FROM employees) SELECT dept_id FROM t",
        "SELECT id FROM departments UNION ALL SELECT id FROM employees",
        "SELECT public.employees.id FROM public.employees",
        'SELECT id FROM "EMPLOYEES"',
    ],
)
def test_denied_table_indirect_references(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    assert evaluate(session, context, sql).is_denied


def test_cte_shadowing_denied_table_is_conservatively_denied(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(
        session,
        context,
        "WITH employees AS (SELECT 1 AS x) SELECT x FROM employees",
    )
    assert decision.is_denied


def test_allowed_table_passes(session: Session, context: dict[str, object]) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "audit_secrets")
    decision = evaluate(
        session,
        context,
        "SELECT e.name, d.name FROM employees e JOIN departments d ON e.dept_id = d.id",
    )
    assert decision.status == POLICY_STATUS_ALLOWED
    assert decision.rule_count == 1


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT salary FROM employees",
        "SELECT e.salary FROM employees e",
        "SELECT * FROM employees",
        "SELECT * FROM employees e JOIN departments d ON e.dept_id = d.id",
        "SELECT name FROM employees ORDER BY salary",
        "SELECT AVG(salary) FROM employees",
        "SELECT name FROM employees WHERE salary > 100",
        "WITH t AS (SELECT salary AS s FROM employees) SELECT s FROM t",
        "SELECT s FROM (SELECT salary AS s FROM employees) sub",
        "SELECT SALARY FROM EMPLOYEES",
    ],
)
def test_denied_column_variants(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "salary"
    )
    decision = evaluate(session, context, sql)
    assert decision.is_denied, sql
    assert any("employees.salary" in violation for violation in decision.violations)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id, name FROM employees",
        "SELECT name FROM departments",
        "SELECT e.name FROM employees e ORDER BY e.name",
        "SELECT COUNT(*) FROM employees",
        "SELECT name AS salary_label FROM employees ORDER BY salary_label",
    ],
)
def test_denied_column_does_not_block_other_reads(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "salary"
    )
    decision = evaluate(session, context, sql)
    assert decision.status == POLICY_STATUS_ALLOWED, sql


def test_same_column_name_on_other_table_is_allowed(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "name"
    )
    decision = evaluate(session, context, "SELECT name FROM departments")
    assert decision.status == POLICY_STATUS_ALLOWED


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT bogus FROM employees",
        "SELECT x FROM missing_table",
        "SELECT name FROM employees e JOIN departments d ON e.dept_id = d.id",
    ],
)
def test_unresolvable_references_fail_closed(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "salary"
    )
    decision = evaluate(session, context, sql)
    assert decision.is_denied, sql
    assert any("could not" in violation for violation in decision.violations)


def test_unparseable_statement_fails_closed(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    decision = evaluate(session, context, "SELECT FROM WHERE (((")
    assert decision.is_denied


def test_missing_schema_fails_closed(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    for schema in (None, DatabaseSchemaMetadata(tables=[])):
        decision = evaluate(
            session, context, "SELECT id FROM departments", schema=schema
        )
        assert decision.is_denied
        assert any("schema metadata" in violation for violation in decision.violations)


def test_alias_reuse_across_scopes_over_denies(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "salary"
    )
    sql = (
        "SELECT a.s, b.n FROM "
        "(SELECT e.salary AS s FROM employees e) a, "
        "(SELECT e.name AS n FROM departments e) b"
    )
    decision = evaluate(session, context, sql)
    assert decision.is_denied


def test_serialize_includes_bypass_reason_only_when_present(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "employees")
    allowed = serialize_data_access_policy_metadata(
        evaluate(session, context, "SELECT id FROM employees", user_key="owner")
    )
    assert allowed["bypass_reason"] == "workspace_manager"
    denied = serialize_data_access_policy_metadata(
        evaluate(session, context, "SELECT id FROM employees")
    )
    assert denied == {
        "status": POLICY_STATUS_DENIED,
        "violations": denied["violations"],
        "rule_count": 1,
    }


def test_normalize_policy_identifier_handles_the_qualified_form() -> None:
    assert normalize_policy_identifier('"Sales"."Customer"') == "sales.customer"
    assert normalize_policy_identifier(" Sales . Customer ") == "sales.customer"
    assert normalize_policy_identifier("customer") == "customer"
    assert normalize_policy_identifier("sales.") == "sales"


def test_qualified_rule_is_rejected_beyond_schema_and_table(
    session: Session, context: dict[str, object]
) -> None:
    workspace = context["workspace"]
    connection = context["connection"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    with pytest.raises(DataAccessPolicyRuleValidationError):
        create_data_access_policy_rule(
            session,
            workspace=workspace,
            database_connection=connection,
            rule_type=DataAccessPolicyRuleType.DENY_TABLE,
            table_name="warehouse.sales.customer",
        )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM sales.customer",
        "SELECT id FROM person.customer",
        "SELECT c.name FROM sales.customer c",
    ],
)
def test_bare_rule_denies_the_table_in_every_schema(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "customer")
    decision = evaluate(session, context, sql, schema=MULTI_SCHEMA)
    assert decision.is_denied, sql


def test_qualified_rule_denies_only_its_own_schema(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "sales.customer")

    denied = evaluate(session, context, "SELECT id FROM sales.customer", schema=MULTI_SCHEMA)
    assert denied.is_denied
    assert "sales.customer" in denied.violations[0]

    allowed = evaluate(session, context, "SELECT id FROM person.customer", schema=MULTI_SCHEMA)
    assert allowed.status == POLICY_STATUS_ALLOWED


def test_ambiguous_unqualified_reference_fails_closed(
    session: Session, context: dict[str, object]
) -> None:
    # `customer` exists in two schemas: the statement's real read is unknowable,
    # so it is blocked rather than resolved to a guess.
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "sales.customer")
    decision = evaluate(session, context, "SELECT id FROM customer", schema=MULTI_SCHEMA)
    assert decision.is_denied
    assert any("could not" in violation for violation in decision.violations)


def test_unqualified_reference_to_a_unique_table_is_denied_by_a_qualified_rule(
    session: Session, context: dict[str, object]
) -> None:
    # `orders` resolves (only one schema owns it) but the reference itself
    # carries no schema, so a qualified rule on that table name still denies.
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "sales.orders")
    decision = evaluate(session, context, "SELECT id FROM orders", schema=MULTI_SCHEMA)
    assert decision.is_denied


def test_unqualified_reference_passes_when_no_rule_names_that_table(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "sales.customer")
    decision = evaluate(session, context, "SELECT id FROM orders", schema=MULTI_SCHEMA)
    assert decision.status == POLICY_STATUS_ALLOWED


def test_default_schema_table_is_matched_alongside_named_schemas(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "audit")

    denied = evaluate(session, context, "SELECT note FROM audit", schema=MULTI_SCHEMA)
    assert denied.is_denied
    assert "'audit'" in denied.violations[0]

    # ...and the nested mapping still resolves the named schemas around it.
    allowed = evaluate(session, context, "SELECT id FROM sales.customer", schema=MULTI_SCHEMA)
    assert allowed.status == POLICY_STATUS_ALLOWED


def test_qualified_column_rule_denies_only_its_own_schema(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(
        session,
        context,
        DataAccessPolicyRuleType.DENY_COLUMN,
        "person.customer",
        "name",
    )

    denied = evaluate(session, context, "SELECT name FROM person.customer", schema=MULTI_SCHEMA)
    assert denied.is_denied
    assert any("person.customer.name" in violation for violation in denied.violations)

    allowed = evaluate(session, context, "SELECT name FROM sales.customer", schema=MULTI_SCHEMA)
    assert allowed.status == POLICY_STATUS_ALLOWED


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT name FROM sales.customer",
        "SELECT name FROM person.customer",
        "SELECT c.name FROM person.customer c",
        "SELECT * FROM sales.customer",
    ],
)
def test_bare_column_rule_denies_the_column_in_every_schema(
    session: Session, context: dict[str, object], sql: str
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_COLUMN, "customer", "name")
    assert evaluate(session, context, sql, schema=MULTI_SCHEMA).is_denied, sql


def test_cross_schema_join_denies_on_the_denied_side_only(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "person.customer")
    sql = (
        "SELECT o.total FROM sales.orders o "
        "JOIN sales.customer c ON c.id = o.customer_id"
    )
    assert evaluate(session, context, sql, schema=MULTI_SCHEMA).status == POLICY_STATUS_ALLOWED

    denied_sql = (
        "SELECT o.total FROM sales.orders o "
        "JOIN person.customer c ON c.id = o.customer_id"
    )
    assert evaluate(session, context, denied_sql, schema=MULTI_SCHEMA).is_denied


def test_cte_shadowing_a_qualified_denied_table_is_conservatively_denied(
    session: Session, context: dict[str, object]
) -> None:
    add_rule(session, context, DataAccessPolicyRuleType.DENY_TABLE, "sales.customer")
    decision = evaluate(
        session,
        context,
        "WITH customer AS (SELECT 1 AS x) SELECT x FROM customer",
        schema=MULTI_SCHEMA,
    )
    assert decision.is_denied


def test_rerun_edited_sql_is_policy_gated(
    session: Session, context: dict[str, object], tmp_path
) -> None:
    """The edited-SQL rerun path enforces the same policy gate, fail-closed."""

    from sqlalchemy import create_engine as create_target_engine
    from sqlalchemy import text

    from sql_assistant.core.config import Settings
    from sql_assistant.platform.metadata.schema_snapshot_service import (
        create_database_schema_snapshot,
    )
    from sql_assistant.platform.query.chat_sql_rerun_service import (
        ChatSqlRerunValidationError,
        rerun_edited_sql,
    )

    target_database_path = tmp_path / "rerun-policy.db"
    target_engine = create_target_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as target:
        target.execute(
            text("CREATE TABLE employees (id INTEGER PRIMARY KEY, salary INTEGER)")
        )
        target.execute(text("INSERT INTO employees (salary) VALUES (100), (200)"))

    workspace = context["workspace"]
    connection = context["connection"]
    owner = context["owner"]
    member = context["member"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    assert isinstance(owner, User)
    assert isinstance(member, User)
    connection.provider_type = DatabaseProviderType.SQLITE
    connection.database_name = str(target_database_path)
    connection.username = None
    connection.encrypted_password = None
    create_database_schema_snapshot(session, workspace, connection, SCHEMA)
    session.commit()
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "employees", "salary"
    )
    settings = Settings(fernet_key="test-fernet-key")

    with pytest.raises(ChatSqlRerunValidationError) as denied:
        rerun_edited_sql(
            session,
            user=member,
            workspace=workspace,
            database_connection=connection,
            settings=settings,
            sql="SELECT salary FROM employees",
        )
    assert "denied by policy" in str(denied.value)

    allowed = rerun_edited_sql(
        session,
        user=owner,
        workspace=workspace,
        database_connection=connection,
        settings=settings,
        sql="SELECT salary FROM employees",
    )
    assert allowed.execution.row_count == 2
    assert allowed.data_access_policy.status == POLICY_STATUS_ALLOWED


def test_rerun_edited_sql_is_policy_gated_per_schema(
    session: Session, context: dict[str, object], tmp_path
) -> None:
    """The rerun path resolves qualified SQL through the same multi-schema gates.

    No rerun-specific code is involved: it validates, safety-checks, policy-gates,
    and executes through the shared services, so a qualified rule must deny only
    the schema it names while the other schema still executes.
    """

    from sqlalchemy import create_engine as create_target_engine
    from sqlalchemy import text

    from sql_assistant.core.config import Settings
    from sql_assistant.platform.metadata.schema_snapshot_service import (
        create_database_schema_snapshot,
    )
    from sql_assistant.platform.query.chat_sql_rerun_service import (
        ChatSqlRerunValidationError,
        rerun_edited_sql,
    )

    target_database_path = tmp_path / "rerun-multi-schema.db"
    target_engine = create_target_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as target:
        target.execute(
            text("CREATE TABLE employees (id INTEGER PRIMARY KEY, salary INTEGER)")
        )
        target.execute(text("INSERT INTO employees (salary) VALUES (100), (200)"))

    workspace = context["workspace"]
    connection = context["connection"]
    member = context["member"]
    assert isinstance(workspace, Workspace)
    assert isinstance(connection, DatabaseConnection)
    assert isinstance(member, User)
    connection.provider_type = DatabaseProviderType.SQLITE
    connection.database_name = str(target_database_path)
    connection.username = None
    connection.encrypted_password = None
    # SQLite addresses its own database as `main`, which gives a real two-schema
    # snapshot whose `main` side is genuinely executable.
    create_database_schema_snapshot(
        session,
        workspace,
        connection,
        DatabaseSchemaMetadata(
            tables=[
                _table("employees", "main", ["id", "salary"]),
                _table("employees", "hr", ["id", "salary"]),
            ]
        ),
    )
    session.commit()
    add_rule(
        session, context, DataAccessPolicyRuleType.DENY_COLUMN, "hr.employees", "salary"
    )
    settings = Settings(fernet_key="test-fernet-key")

    with pytest.raises(ChatSqlRerunValidationError) as denied:
        rerun_edited_sql(
            session,
            user=member,
            workspace=workspace,
            database_connection=connection,
            settings=settings,
            sql="SELECT salary FROM hr.employees",
        )
    assert "denied by policy" in str(denied.value)

    allowed = rerun_edited_sql(
        session,
        user=member,
        workspace=workspace,
        database_connection=connection,
        settings=settings,
        sql="SELECT salary FROM main.employees",
    )
    assert allowed.execution.row_count == 2
    assert allowed.data_access_policy.status == POLICY_STATUS_ALLOWED
