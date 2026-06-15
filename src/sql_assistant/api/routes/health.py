from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    # Intentionally minimal: no app name / environment, so an unauthenticated
    # caller cannot use it for reconnaissance.
    return HealthResponse(status="ok")
