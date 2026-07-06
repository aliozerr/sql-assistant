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
    evaluate_data_access_policy,
    normalize_policy_identifier,
    serialize_data_access_policy_metadata,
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
