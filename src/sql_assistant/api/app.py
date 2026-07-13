from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from sql_assistant.api.routes.audit_logs import router as audit_logs_router
from sql_assistant.api.routes.auth import router as auth_router
from sql_assistant.api.routes.capabilities import router as capabilities_router
from sql_assistant.api.routes.chat_messages import router as chat_messages_router
from sql_assistant.api.routes.chat_sessions import router as chat_sessions_router
from sql_assistant.api.routes.dashboards import router as dashboards_router
from sql_assistant.api.routes.database_connections import router as database_connections_router
from sql_assistant.api.routes.health import router as health_router
from sql_assistant.api.routes.llm_providers import router as llm_providers_router
from sql_assistant.api.routes.metrics import router as metrics_router
from sql_assistant.api.routes.operations import router as operations_router
from sql_assistant.api.routes.platform_admin import router as platform_admin_router
from sql_assistant.api.routes.product_signals import router as product_signals_router
from sql_assistant.api.routes.query_memory import router as query_memory_router
from sql_assistant.api.routes.report_schedules import router as report_schedules_router
from sql_assistant.api.routes.saved_reports import router as saved_reports_router
from sql_assistant.api.routes.workspace_invitations import (
    router as workspace_invitations_router,
)
from sql_assistant.api.routes.workspaces import router as workspaces_router
from sql_assistant.core.config import LOCAL_APP_ENVS, Settings, get_settings
from sql_assistant.core.crypto import create_fernet
from sql_assistant.db.session import get_session_factory

# Documentation endpoints serve HTML that needs a different policy than the JSON
# API, so the strict API CSP is skipped for them (they are disabled in prod).
_DOCS_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})
_API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"


def _verify_runtime_dependencies(settings: Settings) -> None:
    """Fail fast at boot if the database or secret keys are unusable.

    Connections and the Fernet keychain are otherwise built lazily on first
    request, which lets a misconfigured process start "healthy" and only 500 on
    the first real call. Outside local/test we surface the failure at startup.
    """

    with get_session_factory()() as session:
        session.execute(text("SELECT 1"))
    fernet = create_fernet(settings)
    if fernet.decrypt(fernet.encrypt(b"startup-check")) != b"startup-check":
        raise RuntimeError("Fernet keychain failed an encrypt/decrypt round-trip.")


def _add_security_headers(app: FastAPI, settings: Settings) -> None:
    enforce_hsts = settings.app_env.lower() not in LOCAL_APP_ENVS

    @app.middleware("http")
    async def security_headers(request: Request, call_next: object) -> Response:
        response: Response = await call_next(request)  # type: ignore[operator]
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path not in _DOCS_PATHS:
            headers.setdefault("Content-Security-Policy", _API_CSP)
        if enforce_hsts:
            headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        return response


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.app_env.lower() not in LOCAL_APP_ENVS:
            _verify_runtime_dependencies(settings)
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_origin_regex=settings.cors_allowed_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    _add_security_headers(app, settings)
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
    app.include_router(platform_admin_router)
    app.include_router(product_signals_router)
    app.include_router(query_memory_router)
    app.include_router(saved_reports_router)
    app.include_router(report_schedules_router)
    app.include_router(dashboards_router)
    app.include_router(health_router)
    return app
