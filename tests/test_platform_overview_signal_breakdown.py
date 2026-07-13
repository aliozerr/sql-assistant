"""Signal-count coverage on the platform overview endpoint.

Complements ``test_platform_admin_routes.test_overview_aggregates_counts_and_usage``
by asserting the new ``signal_breakdown`` field: recent product signals are
counted per type over the last 30 days and zero-filled for unused types.
"""

from __future__ import annotations

from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.auth.service import get_user_by_email
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import PlatformRole, ProductSignalType
from sql_assistant.platform.observability.product_signal_service import (
    record_chart_override,
    record_followup_chip_click,
    record_policy_denial,
    record_repair_pair,
)
from sql_assistant.platform.workspace.service import get_workspace_by_id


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
def settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
    )


@pytest.fixture
def client(session: Session, settings: Settings) -> Generator[TestClient]:
    app = create_app()

    def override_db_session() -> Generator[Session]:
        yield session

    def override_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = override_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _register(client: TestClient, email: str) -> str:
    register_response = client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    assert register_response.status_code == 201, register_response.text
    verification_code = register_response.json()["email_verification_code"]
    verify_response = client.post(
        "/auth/verify-email",
        json={"email": email, "code": verification_code},
    )
    return str(verify_response.json()["access_token"])


def _bootstrap_admin(client: TestClient, session: Session, email: str) -> str:
    token = _register(client, email)
    user = get_user_by_email(session, email)
    assert user is not None
    user.platform_role = PlatformRole.ADMIN
    session.commit()
    return token


def test_overview_returns_signal_breakdown_counts(
    client: TestClient, session: Session
) -> None:
    admin_token = _bootstrap_admin(client, session, "admin@example.com")
    workspace_body = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()
    workspace = get_workspace_by_id(session, UUID(str(workspace_body["id"])))
    assert workspace is not None
    admin_user = get_user_by_email(session, "admin@example.com")
    assert admin_user is not None

    # Two chart overrides, one repair pair, one policy denial, zero of the rest.
    record_chart_override(
        session,
        workspace=workspace,
        user=admin_user,
        context={
            "source_message_id": "m1",
            "planned_chart_type": "bar",
            "chosen_view": "table",
        },
    )
    record_chart_override(
        session,
        workspace=workspace,
        user=admin_user,
        context={
            "source_message_id": "m2",
            "planned_chart_type": "line",
            "chosen_view": "table",
        },
    )
    record_repair_pair(
        session,
        workspace=workspace,
        user=admin_user,
        failed_sql="SELECT * FROM missing",
        failed_sql_hash="h1",
        error_class="ReadOnlyQueryExecutionError",
        repaired_sql="SELECT * FROM existing",
        repaired_sql_hash="h2",
        succeeded=True,
    )
    record_policy_denial(
        session,
        workspace=workspace,
        user=admin_user,
        surface="chat_pipeline",
        rule_count=2,
        violation_count=1,
    )
    record_followup_chip_click(
        session,
        workspace=workspace,
        user=admin_user,
        context={
            "source_message_id": "m1",
            "suggestion_index": 0,
            "suggestion_length": 30,
        },
    )
    session.commit()

    response = client.get(
        "/platform/overview",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["signal_window_days"] == 30
    breakdown = {item["signal_type"]: item["count"] for item in body["signal_breakdown"]}
    # Every signal type appears exactly once — including the un-triggered ones.
    assert set(breakdown) == {value.value for value in ProductSignalType}
    assert breakdown["chart_override"] == 2
    assert breakdown["repair_pair"] == 1
    assert breakdown["policy_denial"] == 1
    assert breakdown["followup_chip_click"] == 1
    assert breakdown["sql_edit_pair"] == 0
    assert breakdown["clarification_outcome"] == 0
