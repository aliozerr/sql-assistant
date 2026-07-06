from __future__ import annotations

from fastapi import APIRouter

from sql_assistant.platform.metadata.capabilities import (
    get_database_provider_capabilities,
    get_llm_provider_capabilities,
)
from sql_assistant.platform.schemas import ProviderCapabilitiesResponse

router = APIRouter(prefix="/capabilities", tags=["capabilities"])


@router.get("/providers", response_model=ProviderCapabilitiesResponse)
def get_provider_capabilities_endpoint() -> ProviderCapabilitiesResponse:
    """Return supported LLM and database provider options for clients."""

    return ProviderCapabilitiesResponse(
        llm_providers=get_llm_provider_capabilities(),
        database_providers=get_database_provider_capabilities(),
    )
