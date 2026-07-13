"""Narrow HTTP surface for frontend-originated product improvement signals.

Only two signal types can be ingested over HTTP:
``followup_chip_click`` and ``chart_override``. Backend-originated types
(``sql_edit_pair``, ``clarification_outcome``, ``repair_pair``,
``policy_denial``) are captured server-side and never accepted through this
endpoint — the request enum below restricts the accepted values and 422s any
other type before it reaches the service, so a client cannot forge them.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import get_workspace_for_member_or_404
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import ProductSignalType, User
from sql_assistant.platform.observability.product_signal_service import (
    record_signal_via_http,
)
from sql_assistant.platform.observability.rate_limit_service import enforce_chat_rate_limit

router = APIRouter(prefix="/workspaces", tags=["product signals"])


class HttpProductSignalType(StrEnum):
    """The subset of signal types accepted through the HTTP ingest surface.

    Any other :class:`ProductSignalType` value would be rejected with a 422 by
    Pydantic before the request reaches the handler, which is how the ingest
    endpoint keeps backend-only types unforgeable.
    """

    FOLLOWUP_CHIP_CLICK = ProductSignalType.FOLLOWUP_CHIP_CLICK.value
    CHART_OVERRIDE = ProductSignalType.CHART_OVERRIDE.value


class ProductSignalIngestRequest(BaseModel):
    """One HTTP-safe product signal reported by the frontend."""

    signal_type: HttpProductSignalType
    # The service's per-type builders reject unexpected fields — Pydantic can
    # accept an open ``dict`` here because it is validated one layer down.
    context: dict[str, object] = Field(default_factory=dict)


class ProductSignalAcceptedResponse(BaseModel):
    """Acknowledgement returned after a successful ingest.

    The response is deliberately minimal — the client fires and forgets and
    never renders the payload, so exposing the row id would just leak an
    internal identifier for no benefit.
    """

    accepted: bool


@router.post(
    "/{workspace_id}/product-signals",
    response_model=ProductSignalAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def record_product_signal_endpoint(
    workspace_id: UUID,
    payload: ProductSignalIngestRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProductSignalAcceptedResponse:
    """Record a whitelisted frontend product signal in the current workspace."""

    enforce_chat_rate_limit(current_user.id, settings)
    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    resolved_type = ProductSignalType(payload.signal_type.value)
    record_signal_via_http(
        session,
        workspace=workspace,
        user=current_user,
        signal_type=resolved_type,
        context=dict(payload.context),
    )
    session.commit()
    return ProductSignalAcceptedResponse(accepted=True)
