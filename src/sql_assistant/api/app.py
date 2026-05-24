from __future__ import annotations

from fastapi import FastAPI

from sql_assistant.api.routes.auth import router as auth_router
from sql_assistant.api.routes.health import router as health_router
from sql_assistant.api.routes.workspaces import router as workspaces_router
from sql_assistant.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
    )
    app.include_router(auth_router)
    app.include_router(workspaces_router)
    app.include_router(health_router)
    return app
