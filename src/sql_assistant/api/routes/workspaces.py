from __future__ import annotations

from typing import Annotated, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.database_connection_service import (
    DuplicateDatabaseConnectionNameError,
    create_database_connection,
    get_database_connection,
    list_database_connections,
)
from sql_assistant.platform.database_connection_test_service import check_database_connection
from sql_assistant.platform.database_metadata_service import (
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    try_discover_database_routines,
    try_discover_database_schema,
)
from sql_assistant.platform.llm_provider_service import (
    DuplicateLLMProviderConnectionNameError,
    create_llm_provider_connection,
    get_llm_provider_connection,
    list_llm_provider_connections,
)
from sql_assistant.platform.llm_provider_test_service import check_llm_provider_connection
from sql_assistant.platform.models import (
    ChatSession,
    DatabaseConnection,
    LLMProviderConnection,
    User,
    Workspace,
    WorkspaceRole,
)
from sql_assistant.platform.schemas import (
    ChatSessionCreateRequest,
    ChatSessionResponse,
    DatabaseConnectionCreateRequest,
    DatabaseConnectionResponse,
    DatabaseConnectionTestResponse,
    DatabaseRoutinesMetadataResponse,
    DatabaseSchemaMetadataResponse,
    LLMProviderConnectionCreateRequest,
    LLMProviderConnectionResponse,
    LLMProviderConnectionTestResponse,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from sql_assistant.platform.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    get_workspace_by_id,
    list_user_workspaces,
)
from sql_assistant.platform.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    create_chat_session,
    get_chat_session,
    list_chat_sessions,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def get_user_workspace_role(workspace: Workspace, user: User) -> WorkspaceRole:
    """Return the user's role in a workspace."""

    for member in workspace.members:
        if member.user_id == user.id:
            return member.role
    raise ValueError("User is not a member of this workspace.")


def to_workspace_response(workspace: Workspace, user: User) -> WorkspaceResponse:
    """Convert a workspace ORM model into a user-scoped response model."""

    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=get_user_workspace_role(workspace, user),
    )


def to_chat_session_response(chat_session: ChatSession) -> ChatSessionResponse:
    """Convert a chat session ORM model into a public response model."""

    return ChatSessionResponse(
        id=chat_session.id,
        workspace_id=chat_session.workspace_id,
        title=chat_session.title,
        created_at=chat_session.created_at,
        updated_at=chat_session.updated_at,
    )


def to_llm_provider_connection_response(
    connection: LLMProviderConnection,
) -> LLMProviderConnectionResponse:
    """Convert a provider connection ORM model into a public response model."""

    return LLMProviderConnectionResponse(
        id=connection.id,
        workspace_id=connection.workspace_id,
        name=connection.name,
        provider_type=connection.provider_type,
        base_url=connection.base_url,
        default_model=connection.default_model,
        is_active=connection.is_active,
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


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
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


def to_database_schema_metadata_response(
    schema: DatabaseSchemaMetadata,
) -> DatabaseSchemaMetadataResponse:
    """Convert discovered database schema metadata into a public response model."""

    return DatabaseSchemaMetadataResponse.model_validate(schema, from_attributes=True)


def to_database_routines_metadata_response(
    routines: DatabaseRoutinesMetadata,
) -> DatabaseRoutinesMetadataResponse:
    """Convert discovered database routine metadata into a public response model."""

    return DatabaseRoutinesMetadataResponse.model_validate(routines, from_attributes=True)


def get_workspace_or_404(session: Session, workspace_id: UUID) -> Workspace:
    """Return a workspace by id or raise a 404 HTTP error."""

    workspace = get_workspace_by_id(session, workspace_id)
    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace was not found.",
        )
    return workspace


def raise_workspace_forbidden_error(error: WorkspaceAccessError | WorkspaceRoleError) -> NoReturn:
    """Convert a workspace authorization error into an HTTP 403 response."""

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this workspace.",
    ) from error


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace_endpoint(
    payload: WorkspaceCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceResponse:
    """Create a workspace owned by the current user."""

    try:
        workspace = create_workspace(
            session,
            owner=current_user,
            name=payload.name,
            slug=payload.slug,
        )
    except DuplicateWorkspaceSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A workspace with this slug already exists.",
        ) from error

    create_audit_log(
        session,
        event_type="workspace.created",
        user=current_user,
        workspace=workspace,
        metadata={"slug": workspace.slug},
    )
    session.commit()
    session.refresh(workspace)
    return to_workspace_response(workspace, current_user)


@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[WorkspaceResponse]:
    """List workspaces where the current user has membership."""

    workspaces = list_user_workspaces(session, current_user)
    return [to_workspace_response(workspace, current_user) for workspace in workspaces]


@router.post(
    "/{workspace_id}/sessions",
    response_model=ChatSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_chat_session_endpoint(
    workspace_id: UUID,
    payload: ChatSessionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatSessionResponse:
    """Create a chat session inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_session = create_chat_session(
            session,
            user=current_user,
            workspace=workspace,
            title=payload.title,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    create_audit_log(
        session,
        event_type="chat_session.created",
        user=current_user,
        workspace=workspace,
        metadata={"chat_session_id": str(chat_session.id)},
    )
    session.commit()
    session.refresh(chat_session)
    return to_chat_session_response(chat_session)


@router.get("/{workspace_id}/sessions", response_model=list[ChatSessionResponse])
def list_chat_sessions_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[ChatSessionResponse]:
    """List chat sessions owned by the current user inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_sessions = list_chat_sessions(session, current_user, workspace)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    return [to_chat_session_response(chat_session) for chat_session in chat_sessions]


@router.post(
    "/{workspace_id}/llm-providers",
    response_model=LLMProviderConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_llm_provider_connection_endpoint(
    workspace_id: UUID,
    payload: LLMProviderConnectionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LLMProviderConnectionResponse:
    """Create an encrypted LLM provider connection inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
        connection = create_llm_provider_connection(
            session,
            workspace=workspace,
            settings=settings,
            name=payload.name,
            provider_type=payload.provider_type,
            api_key=payload.api_key,
            base_url=payload.base_url,
            default_model=payload.default_model,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    except DuplicateLLMProviderConnectionNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An LLM provider connection with this name already exists.",
        ) from error

    create_audit_log(
        session,
        event_type="llm_provider_connection.created",
        user=current_user,
        workspace=workspace,
        metadata={
            "llm_provider_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
        },
    )
    session.commit()
    session.refresh(connection)
    return to_llm_provider_connection_response(connection)


@router.get(
    "/{workspace_id}/llm-providers",
    response_model=list[LLMProviderConnectionResponse],
)
def list_llm_provider_connections_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[LLMProviderConnectionResponse]:
    """List active LLM provider connections inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connections = list_llm_provider_connections(session, workspace)
    return [to_llm_provider_connection_response(connection) for connection in connections]


@router.post(
    "/{workspace_id}/llm-providers/{llm_provider_connection_id}/test",
    response_model=LLMProviderConnectionTestResponse,
)
def test_llm_provider_connection_endpoint(
    workspace_id: UUID,
    llm_provider_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LLMProviderConnectionTestResponse:
    """Test a stored LLM provider connection inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connection = get_llm_provider_connection(session, workspace, llm_provider_connection_id)
    if connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="LLM provider connection was not found.",
        )

    result = check_llm_provider_connection(connection, settings)
    create_audit_log(
        session,
        event_type="llm_provider_connection.tested",
        user=current_user,
        workspace=workspace,
        metadata={
            "llm_provider_connection_id": str(connection.id),
            "is_successful": result.is_successful,
        },
    )
    session.commit()
    return LLMProviderConnectionTestResponse(
        is_successful=result.is_successful,
        message=result.message,
    )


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

    workspace = get_workspace_or_404(session, workspace_id)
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
    response_model=list[DatabaseConnectionResponse],
)
def list_database_connections_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[DatabaseConnectionResponse]:
    """List active database connections inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    connections = list_database_connections(session, workspace)
    return [to_database_connection_response(connection) for connection in connections]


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

    workspace = get_workspace_or_404(session, workspace_id)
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
) -> DatabaseSchemaMetadataResponse:
    """Discover schema metadata for a stored database connection."""

    workspace = get_workspace_or_404(session, workspace_id)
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

    schema, error_message = try_discover_database_schema(connection, settings)
    if schema is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_message or "Database schema discovery failed.",
        )

    create_audit_log(
        session,
        event_type="database_connection.schema_discovered",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "table_count": len(schema.tables),
        },
    )
    session.commit()
    return to_database_schema_metadata_response(schema)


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
) -> DatabaseRoutinesMetadataResponse:
    """Discover stored procedure and function metadata for a database connection."""

    workspace = get_workspace_or_404(session, workspace_id)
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

    routines, error_message = try_discover_database_routines(connection, settings)
    if routines is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_message or "Database routine discovery failed.",
        )

    create_audit_log(
        session,
        event_type="database_connection.routines_discovered",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": str(connection.id),
            "routine_count": len(routines.routines),
        },
    )
    session.commit()
    return to_database_routines_metadata_response(routines)


@router.get("/{workspace_id}/sessions/{chat_session_id}", response_model=ChatSessionResponse)
def get_chat_session_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatSessionResponse:
    """Return a single user-owned chat session inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_session = get_chat_session(session, current_user, workspace, chat_session_id)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session was not found.",
        )
    return to_chat_session_response(chat_session)
