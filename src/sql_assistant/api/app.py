from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sql_assistant.api.routes.audit_logs import router as audit_logs_router
from sql_assistant.api.routes.auth import router as auth_router
from sql_assistant.api.routes.capabilities import router as capabilities_router
from sql_assistant.api.routes.chat_messages import router as chat_messages_router
from sql_assistant.api.routes.chat_sessions import router as chat_sessions_router
from sql_assistant.api.routes.database_connections import router as database_connections_router
from sql_assistant.api.routes.health import router as health_router
from sql_assistant.api.routes.llm_providers import router as llm_providers_router
from sql_assistant.api.routes.metrics import router as metrics_router
from sql_assistant.api.routes.operations import router as operations_router
from sql_assistant.api.routes.query_memory import router as query_memory_router
from sql_assistant.api.routes.workspace_invitations import (
    router as workspace_invitations_router,
)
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
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_origin_regex=settings.cors_allowed_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth_router)
    app.include_router(capabilities_router)
    app.include_router(workspaces_router)
    app.include_router(workspace_invitations_router)
    app.include_router(chat_sessions_router)
    app.include_router(chat_messages_router)
    app.include_router(llm_providers_router)
    app.include_router(database_connections_router)
    app.include_router(audit_logs_router)
    app.include_router(metrics_router)
    app.include_router(operations_router)
    app.include_router(query_memory_router)
    app.include_router(health_router)
    return app
