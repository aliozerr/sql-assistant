from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.governance.data_access_policy_service import (
    DataAccessPolicyRuleNotFoundError,
    DataAccessPolicyRuleValidationError,
    create_data_access_policy_rule,
    delete_data_access_policy_rule,
    list_data_access_policy_rules,
)
from sql_assistant.platform.metadata.database_connection_service import (
    ConnectionAccessGrantNotFoundError,
    ConnectionAccessMemberNotFoundError,
    DuplicateDatabaseConnectionNameError,
    SQLiteDatabasePathError,
    UnsupportedDatabaseProviderError,
    create_database_connection,
    delete_database_connection,
    get_database_connection,
    grant_connection_access,
    list_accessible_database_connections,
    list_connection_member_grants,
    revoke_connection_access,
    set_connection_access_restricted,
    update_database_connection,
)
from sql_assistant.platform.metadata.database_connection_test_service import (
    check_database_connection,
)
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    try_discover_database_routines,
    try_discover_database_schema,
)
from sql_assistant.platform.metadata.routine_snapshot_service import (
    create_database_routine_snapshot,
    delete_database_routine_snapshots,
    deserialize_database_routines_metadata,
    get_latest_database_routine_snapshot,
)
from sql_assistant.platform.metadata.schema_snapshot_service import (
    create_database_schema_snapshot,
    delete_database_schema_snapshots,
    deserialize_database_schema_metadata,
    get_latest_database_schema_snapshot,
)
from sql_assistant.platform.models import (
    DataAccessPolicyRule,
    DatabaseConnection,
    DatabaseConnectionMemberAccess,
    User,
    Workspace,
    WorkspaceRole,
)
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import (
    DataAccessPolicyRuleCreateRequest,
    DataAccessPolicyRuleResponse,
    DataAccessPolicyRulesResponse,
    DatabaseConnectionAccessGrantRequest,
    DatabaseConnectionAccessGrantResponse,
    DatabaseConnectionAccessResponse,
    DatabaseConnectionAccessUpdateRequest,
    DatabaseConnectionCreateRequest,
    DatabaseConnectionResponse,
    DatabaseConnectionSelectorResponse,
    DatabaseConnectionTestResponse,
    DatabaseConnectionUpdateRequest,
    DatabaseRoutinesMetadataResponse,
    DatabaseSchemaMetadataResponse,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["database connections"])


def to_database_connection_response(connection: DatabaseConnection) -> DatabaseConnectionResponse:
    """Convert a database connection ORM model into a public response model."""

    return DatabaseConnectionResponse(
        id=connection.id,
        workspace_id=connection.workspace_id,
        name=connection.name,
        provider_type=connection.provider_type,
        database_name=connection.database_name,
        host=connection.host,
        port=connection.port,
        username=connection.username,
        ssl_mode=connection.ssl_mode,
        connection_options=connection.connection_options_json,
        is_active=connection.is_active,
        access_restricted=connection.access_restricted,
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


def to_database_connection_access_grant_response(
    grant: DatabaseConnectionMemberAccess,
) -> DatabaseConnectionAccessGrantResponse:
    """Convert an access grant ORM row into a public response model."""

    return DatabaseConnectionAccessGrantResponse(
        user_id=grant.user_id,
        email=grant.user.email,
        full_name=grant.user.full_name,
        granted_at=grant.created_at,
    )


def to_database_connection_access_response(
    connection: DatabaseConnection,
    grants: list[DatabaseConnectionMemberAccess],
) -> DatabaseConnectionAccessResponse:
    """Convert a connection and its grants into an access configuration model."""

    return DatabaseConnectionAccessResponse(
        database_connection_id=connection.id,
        access_restricted=connection.access_restricted,
        grants=[to_database_connection_access_grant_response(grant) for grant in grants],
    )


def to_database_connection_selector_response(
    connection: DatabaseConnection,
) -> DatabaseConnectionSelectorResponse:
    """Convert a database connection into member-safe chat selector fields."""

    return DatabaseConnectionSelectorResponse(
        id=connection.id,
        name=connection.name,
        provider_type=connection.provider_type,
        is_active=connection.is_active,
    )


def to_database_schema_metadata_response(
    schema: DatabaseSchemaMetadata,
    *,
    snapshot_source: str | None = None,
    schema_hash: str | None = None,
) -> DatabaseSchemaMetadataResponse:
    """Convert discovered database schema metadata into a public response model."""

    response = DatabaseSchemaMetadataResponse.model_validate(schema, from_attributes=True)
    response.snapshot_source = snapshot_source
    response.schema_hash = schema_hash
    return response


def to_database_routines_metadata_response(
    routines: DatabaseRoutinesMetadata,
    *,
    snapshot_source: str | None = None,
    routine_hash: str | None = None,
) -> DatabaseRoutinesMetadataResponse:
    """Convert discovered database routine metadata into a public response model."""

    response = DatabaseRoutinesMetadataResponse.model_validate(routines, from_attributes=True)
    response.snapshot_source = snapshot_source
    response.routine_hash = routine_hash
    return response


@router.post(
    "/{workspace_id}/database-connections",
    response_model=DatabaseConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_database_connection_endpoint(
    workspace_id: UUID,
    payload: DatabaseConnectionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DatabaseConnectionResponse:
    """Create an encrypted database connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
        connection = create_database_connection(
            session,
            workspace=workspace,
            settings=settings,
            name=payload.name,
            provider_type=payload.provider_type,
            database_name=payload.database_name,
            host=payload.host,
            port=payload.port,
            username=payload.username,
            password=payload.password,
            ssl_mode=payload.ssl_mode,
            connection_options=payload.connection_options,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    except (UnsupportedDatabaseProviderError, SQLiteDatabasePathError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateDatabaseConnectionNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A database connection with this name already exists.",
        ) from error

    create_audit_log(
        session,
        event_type="database_connection.created",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
        },
    )
    session.commit()
    session.refresh(connection)
    return to_database_connection_response(connection)


@router.get(
    "/{workspace_id}/database-connections",
    response_model=list[DatabaseConnectionResponse | DatabaseConnectionSelectorResponse],
)
def list_database_connections_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[DatabaseConnectionResponse | DatabaseConnectionSelectorResponse]:
    """List active database connections inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        membership = require_workspace_role(
            session,
            current_user,
            workspace,
            WorkspaceRole.MEMBER,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connections = list_accessible_database_connections(
        session,
        user=current_user,
        workspace=workspace,
        membership=membership,
    )
    if membership.role == WorkspaceRole.MEMBER:
        return [
            to_database_connection_selector_response(connection)
            for connection in connections
        ]
    return [to_database_connection_response(connection) for connection in connections]


@router.patch(
    "/{workspace_id}/database-connections/{database_connection_id}",
    response_model=DatabaseConnectionResponse,
)
def update_database_connection_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    payload: DatabaseConnectionUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DatabaseConnectionResponse:
    """Update a stored database connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    try:
        update_database_connection(
            session,
            connection=connection,
            workspace=workspace,
            settings=settings,
            name=payload.name,
            provider_type=payload.provider_type,
            database_name=payload.database_name,
            host=payload.host,
            port=payload.port,
            username=payload.username,
            password=payload.password,
            ssl_mode=payload.ssl_mode,
            connection_options=payload.connection_options,
        )
    except (UnsupportedDatabaseProviderError, SQLiteDatabasePathError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateDatabaseConnectionNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A database connection with this name already exists.",
        ) from error
    deleted_schema_snapshot_count = delete_database_schema_snapshots(session, workspace, connection)
    deleted_routine_snapshot_count = delete_database_routine_snapshots(
        session,
        workspace,
        connection,
    )

    create_audit_log(
        session,
        event_type="database_connection.updated",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
            "password_updated": payload.password is not None,
            "schema_snapshots_deleted": deleted_schema_snapshot_count,
            "routine_snapshots_deleted": deleted_routine_snapshot_count,
        },
    )
    session.commit()
    session.refresh(connection)
    return to_database_connection_response(connection)


@router.delete(
    "/{workspace_id}/database-connections/{database_connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_database_connection_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a stored database connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    create_audit_log(
        session,
        event_type="database_connection.deleted",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
        },
    )
    delete_database_connection(session, connection)
    session.commit()


@router.post(
    "/{workspace_id}/database-connections/{database_connection_id}/test",
    response_model=DatabaseConnectionTestResponse,
)
def test_database_connection_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DatabaseConnectionTestResponse:
    """Test a stored database connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    result = check_database_connection(connection, settings)
    create_audit_log(
        session,
        event_type="database_connection.tested",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "is_successful": result.is_successful,
        },
    )
    session.commit()
    return DatabaseConnectionTestResponse(
        is_successful=result.is_successful,
        message=result.message,
    )


@router.get(
    "/{workspace_id}/database-connections/{database_connection_id}/schema",
    response_model=DatabaseSchemaMetadataResponse,
)
def discover_database_schema_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    refresh: bool = False,
    cache_only: bool = False,
) -> DatabaseSchemaMetadataResponse:
    """Return cached schema metadata, optionally refreshing from the database."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    snapshot = None
    if not refresh:
        snapshot = get_latest_database_schema_snapshot(session, workspace, connection)
    if snapshot is not None:
        return to_database_schema_metadata_response(
            deserialize_database_schema_metadata(snapshot.schema_json),
            snapshot_source="snapshot",
            schema_hash=snapshot.schema_hash,
        )
    if cache_only:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database schema snapshot was not found.",
        )

    schema, error_message = try_discover_database_schema(connection, settings)
    if schema is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_message or "Database schema discovery failed.",
        )
    snapshot = create_database_schema_snapshot(session, workspace, connection, schema)

    create_audit_log(
        session,
        event_type="database_connection.schema_discovered",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "schema_snapshot_id": str(snapshot.id),
            "schema_hash": snapshot.schema_hash,
            "table_count": len(schema.tables),
        },
    )
    session.commit()
    return to_database_schema_metadata_response(
        schema,
        snapshot_source="live",
        schema_hash=snapshot.schema_hash,
    )


@router.get(
    "/{workspace_id}/database-connections/{database_connection_id}/routines",
    response_model=DatabaseRoutinesMetadataResponse,
)
def discover_database_routines_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    refresh: bool = False,
    cache_only: bool = False,
) -> DatabaseRoutinesMetadataResponse:
    """Return cached routine metadata, optionally refreshing from the database."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    snapshot = None
    if not refresh:
        snapshot = get_latest_database_routine_snapshot(session, workspace, connection)
    if snapshot is not None:
        return to_database_routines_metadata_response(
            deserialize_database_routines_metadata(snapshot.routines_json),
            snapshot_source="snapshot",
            routine_hash=snapshot.routine_hash,
        )
    if cache_only:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database routine snapshot was not found.",
        )

    routines, error_message = try_discover_database_routines(connection, settings)
    if routines is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_message or "Database routine discovery failed.",
        )
    snapshot = create_database_routine_snapshot(session, workspace, connection, routines)

    create_audit_log(
        session,
        event_type="database_connection.routines_discovered",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "routine_snapshot_id": str(snapshot.id),
            "routine_hash": snapshot.routine_hash,
            "routine_count": len(routines.routines),
        },
    )
    session.commit()
    return to_database_routines_metadata_response(
        routines,
        snapshot_source="live",
        routine_hash=snapshot.routine_hash,
    )


def _require_admin_connection_or_404(
    session: Session,
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: User,
) -> tuple[DatabaseConnection, Workspace]:
    """Resolve a connection for an owner/admin, raising the standard errors.

    Managing access is an admin action, so this mirrors the update/delete
    endpoints: 404 when the workspace or connection is absent, 403 when the
    caller is a plain member.
    """

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )
    return connection, workspace


@router.get(
    "/{workspace_id}/database-connections/{database_connection_id}/access",
    response_model=DatabaseConnectionAccessResponse,
)
def get_database_connection_access_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DatabaseConnectionAccessResponse:
    """Return a connection's access restriction state and member grants."""

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    grants = list_connection_member_grants(session, connection)
    return to_database_connection_access_response(connection, grants)


@router.put(
    "/{workspace_id}/database-connections/{database_connection_id}/access",
    response_model=DatabaseConnectionAccessResponse,
)
def update_database_connection_access_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    payload: DatabaseConnectionAccessUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DatabaseConnectionAccessResponse:
    """Restrict or unrestrict a connection's access."""

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    was_restricted = connection.access_restricted
    set_connection_access_restricted(
        session,
        connection,
        access_restricted=payload.access_restricted,
    )
    if was_restricted != payload.access_restricted:
        create_audit_log(
            session,
            event_type=(
                "database_connection.access_restricted"
                if payload.access_restricted
                else "database_connection.access_unrestricted"
            ),
            user=current_user,
            workspace=workspace,
            metadata={"database_connection_id": str(connection.id)},
        )
    session.commit()
    session.refresh(connection)
    grants = list_connection_member_grants(session, connection)
    return to_database_connection_access_response(connection, grants)


@router.post(
    "/{workspace_id}/database-connections/{database_connection_id}/access/grants",
    response_model=DatabaseConnectionAccessResponse,
    status_code=status.HTTP_201_CREATED,
)
def grant_database_connection_access_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    payload: DatabaseConnectionAccessGrantRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DatabaseConnectionAccessResponse:
    """Grant a workspace member access to a connection."""

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    try:
        grant_connection_access(
            session,
            workspace=workspace,
            connection=connection,
            member_user_id=payload.user_id,
        )
    except ConnectionAccessMemberNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="database_connection.access_granted",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "member_user_id": str(payload.user_id),
        },
    )
    session.commit()
    session.refresh(connection)
    grants = list_connection_member_grants(session, connection)
    return to_database_connection_access_response(connection, grants)


@router.delete(
    "/{workspace_id}/database-connections/{database_connection_id}/access/grants/{member_user_id}",
    response_model=DatabaseConnectionAccessResponse,
)
def revoke_database_connection_access_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    member_user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DatabaseConnectionAccessResponse:
    """Revoke a workspace member's access grant to a connection."""

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    try:
        revoke_connection_access(
            session,
            connection=connection,
            member_user_id=member_user_id,
        )
    except ConnectionAccessGrantNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="database_connection.access_revoked",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "member_user_id": str(member_user_id),
        },
    )
    session.commit()
    session.refresh(connection)
    grants = list_connection_member_grants(session, connection)
    return to_database_connection_access_response(connection, grants)


def to_data_access_policy_rule_response(
    rule: DataAccessPolicyRule,
) -> DataAccessPolicyRuleResponse:
    """Convert a policy rule ORM row into a public response model."""

    return DataAccessPolicyRuleResponse(
        id=rule.id,
        rule_type=rule.rule_type,
        table_name=rule.table_name,
        column_name=rule.column_name,
        created_at=rule.created_at,
    )


def to_data_access_policy_rules_response(
    connection: DatabaseConnection,
    rules: list[DataAccessPolicyRule],
) -> DataAccessPolicyRulesResponse:
    """Convert a connection and its policy rules into a policy response model."""

    return DataAccessPolicyRulesResponse(
        database_connection_id=connection.id,
        rules=[to_data_access_policy_rule_response(rule) for rule in rules],
    )


def _policy_rule_audit_metadata(
    connection: DatabaseConnection,
    rule: DataAccessPolicyRule,
) -> dict[str, object]:
    """Build secretless audit metadata describing one policy rule."""

    return {
        "database_connection_id": str(connection.id),
        "policy_rule_id": str(rule.id),
        "rule_type": rule.rule_type.value,
        "table_name": rule.table_name,
        "column_name": rule.column_name,
    }


@router.get(
    "/{workspace_id}/database-connections/{database_connection_id}/policy-rules",
    response_model=DataAccessPolicyRulesResponse,
)
def list_data_access_policy_rules_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DataAccessPolicyRulesResponse:
    """Return a connection's data access policy rules."""

    connection, _workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    rules = list_data_access_policy_rules(session, connection)
    return to_data_access_policy_rules_response(connection, rules)


@router.post(
    "/{workspace_id}/database-connections/{database_connection_id}/policy-rules",
    response_model=DataAccessPolicyRulesResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_data_access_policy_rule_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    payload: DataAccessPolicyRuleCreateRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DataAccessPolicyRulesResponse:
    """Add one deny rule to a connection's data access policy.

    Identifiers are normalized to lowercase before storage. Creation is
    idempotent, mirroring the access grants endpoint: re-posting an already
    existing rule returns 200 with the unchanged rule set (a fresh rule
    returns 201), and only real creations write an audit log entry.
    """

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    try:
        rule, created = create_data_access_policy_rule(
            session,
            workspace=workspace,
            database_connection=connection,
            rule_type=payload.rule_type,
            table_name=payload.table_name,
            column_name=payload.column_name,
        )
    except DataAccessPolicyRuleValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    if created:
        create_audit_log(
            session,
            event_type="database_connection.policy_rule_created",
            user=current_user,
            workspace=workspace,
            metadata=_policy_rule_audit_metadata(connection, rule),
        )
    else:
        response.status_code = status.HTTP_200_OK
    session.commit()
    rules = list_data_access_policy_rules(session, connection)
    return to_data_access_policy_rules_response(connection, rules)


@router.delete(
    "/{workspace_id}/database-connections/{database_connection_id}/policy-rules/{rule_id}",
    response_model=DataAccessPolicyRulesResponse,
)
def delete_data_access_policy_rule_endpoint(
    workspace_id: UUID,
    database_connection_id: UUID,
    rule_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DataAccessPolicyRulesResponse:
    """Remove one deny rule from a connection's data access policy."""

    connection, workspace = _require_admin_connection_or_404(
        session,
        workspace_id,
        database_connection_id,
        current_user,
    )
    try:
        rule = delete_data_access_policy_rule(
            session,
            database_connection=connection,
            rule_id=rule_id,
        )
    except DataAccessPolicyRuleNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="database_connection.policy_rule_deleted",
        user=current_user,
        workspace=workspace,
        metadata=_policy_rule_audit_metadata(connection, rule),
    )
    session.commit()
    rules = list_data_access_policy_rules(session, connection)
    return to_data_access_policy_rules_response(connection, rules)
