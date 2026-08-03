from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.metadata.llm_provider_service import (
    DuplicateLLMProviderConnectionNameError,
    LLMProviderCredentialReplacementRequiredError,
    UnsupportedLLMProviderBaseURLError,
    create_llm_provider_connection,
    delete_llm_provider_connection,
    get_llm_provider_connection,
    list_llm_provider_connections,
    update_llm_provider_connection,
)
from sql_assistant.platform.metadata.llm_provider_test_service import check_llm_provider_connection
from sql_assistant.platform.models import LLMProviderConnection, User, WorkspaceRole
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import (
    LLMProviderConnectionCreateRequest,
    LLMProviderConnectionResponse,
    LLMProviderConnectionSelectorResponse,
    LLMProviderConnectionTestResponse,
    LLMProviderConnectionUpdateRequest,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["llm providers"])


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


def to_llm_provider_connection_selector_response(
    connection: LLMProviderConnection,
) -> LLMProviderConnectionSelectorResponse:
    """Convert a provider connection into member-safe chat selector fields."""

    return LLMProviderConnectionSelectorResponse(
        id=connection.id,
        name=connection.name,
        provider_type=connection.provider_type,
        is_active=connection.is_active,
    )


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

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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
    except UnsupportedLLMProviderBaseURLError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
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
    response_model=list[LLMProviderConnectionResponse | LLMProviderConnectionSelectorResponse],
)
def list_llm_provider_connections_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[LLMProviderConnectionResponse | LLMProviderConnectionSelectorResponse]:
    """List active LLM provider connections inside a workspace."""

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

    connections = list_llm_provider_connections(session, workspace)
    if membership.role == WorkspaceRole.MEMBER:
        return [
            to_llm_provider_connection_selector_response(connection)
            for connection in connections
        ]
    return [to_llm_provider_connection_response(connection) for connection in connections]


@router.patch(
    "/{workspace_id}/llm-providers/{llm_provider_connection_id}",
    response_model=LLMProviderConnectionResponse,
)
def update_llm_provider_connection_endpoint(
    workspace_id: UUID,
    llm_provider_connection_id: UUID,
    payload: LLMProviderConnectionUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LLMProviderConnectionResponse:
    """Update a stored LLM provider connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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

    try:
        update_llm_provider_connection(
            session,
            connection=connection,
            workspace=workspace,
            settings=settings,
            name=payload.name,
            provider_type=payload.provider_type,
            api_key=payload.api_key,
            base_url=payload.base_url,
            default_model=payload.default_model,
        )
    except DuplicateLLMProviderConnectionNameError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An LLM provider connection with this name already exists.",
        ) from error
    except UnsupportedLLMProviderBaseURLError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except LLMProviderCredentialReplacementRequiredError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    create_audit_log(
        session,
        event_type="llm_provider_connection.updated",
        user=current_user,
        workspace=workspace,
        metadata={
            "llm_provider_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
            "api_key_updated": payload.api_key is not None,
        },
    )
    session.commit()
    session.refresh(connection)
    return to_llm_provider_connection_response(connection)


@router.delete(
    "/{workspace_id}/llm-providers/{llm_provider_connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_llm_provider_connection_endpoint(
    workspace_id: UUID,
    llm_provider_connection_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a stored LLM provider connection inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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

    create_audit_log(
        session,
        event_type="llm_provider_connection.deleted",
        user=current_user,
        workspace=workspace,
        metadata={
            "llm_provider_connection_id": str(connection.id),
            "provider_type": connection.provider_type.value,
        },
    )
    delete_llm_provider_connection(session, connection)
    session.commit()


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

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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
