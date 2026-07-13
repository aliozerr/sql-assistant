from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import ProductSignal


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


def _register_and_verify(client: TestClient, email: str) -> str:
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_workspace(client: TestClient, token: str, name: str) -> str:
    response = client.post("/workspaces", json={"name": name}, headers=_auth(token))
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_endpoint_records_followup_chip_click(
    client: TestClient, session: Session
) -> None:
    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={
            "signal_type": "followup_chip_click",
            "context": {
                "source_message_id": "msg-1",
                "suggestion_index": 0,
                "suggestion_length": 42,
            },
        },
        headers=_auth(token),
    )
    assert response.status_code == 202, response.text
    assert response.json() == {"accepted": True}

    signals = list(session.execute(select(ProductSignal)).scalars().all())
    assert len(signals) == 1
    assert signals[0].signal_type.value == "followup_chip_click"
    assert signals[0].payload_json == {
        "source_message_id": "msg-1",
        "suggestion_index": 0,
        "suggestion_length": 42,
    }


def test_endpoint_records_chart_override(client: TestClient, session: Session) -> None:
    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={
            "signal_type": "chart_override",
            "context": {
                "source_message_id": "msg-1",
                "planned_chart_type": "bar",
                "chosen_view": "table",
            },
        },
        headers=_auth(token),
    )
    assert response.status_code == 202
    signals = list(session.execute(select(ProductSignal)).scalars().all())
    assert len(signals) == 1
    assert signals[0].payload_json["chosen_view"] == "table"


def test_endpoint_rejects_backend_only_signal_type(client: TestClient) -> None:
    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    for banned in (
        "sql_edit_pair",
        "clarification_outcome",
        "repair_pair",
        "policy_denial",
    ):
        response = client.post(
            f"/workspaces/{workspace_id}/product-signals",
            json={"signal_type": banned, "context": {}},
            headers=_auth(token),
        )
        assert response.status_code == 422, response.text


def test_endpoint_rejects_unknown_signal_type(client: TestClient) -> None:
    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={"signal_type": "made_up_signal", "context": {}},
        headers=_auth(token),
    )
    assert response.status_code == 422


def test_endpoint_rejects_extra_context_fields(client: TestClient, session: Session) -> None:
    """Unknown fields in ``context`` are dropped by the service; no signal is written."""

    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={
            "signal_type": "followup_chip_click",
            "context": {
                "source_message_id": "msg-1",
                "suggestion_index": 0,
                "suggestion_length": 42,
                "extra_field": "leaks",
            },
        },
        headers=_auth(token),
    )
    # HTTP 202 (the endpoint fire-and-forgets validation failures too), but no
    # row lands in the database.
    assert response.status_code == 202
    assert list(session.execute(select(ProductSignal)).scalars().all()) == []


def test_endpoint_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/product-signals",
        json={
            "signal_type": "chart_override",
            "context": {
                "source_message_id": "m",
                "planned_chart_type": "bar",
                "chosen_view": "table",
            },
        },
    )
    assert response.status_code == 401


def test_endpoint_returns_404_for_non_member(
    client: TestClient, session: Session
) -> None:
    owner_token = _register_and_verify(client, "owner@example.com")
    workspace_id = _create_workspace(client, owner_token, "Ada Analytics")
    other_token = _register_and_verify(client, "stranger@example.com")

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={
            "signal_type": "chart_override",
            "context": {
                "source_message_id": "m",
                "planned_chart_type": "bar",
                "chosen_view": "table",
            },
        },
        headers=_auth(other_token),
    )
    assert response.status_code == 404


def test_endpoint_noop_when_workspace_flag_is_off(
    client: TestClient, session: Session
) -> None:
    token = _register_and_verify(client, "ada@example.com")
    workspace_id = _create_workspace(client, token, "Ada Analytics")

    disable = client.patch(
        f"/workspaces/{workspace_id}",
        json={"improvement_telemetry_enabled": False},
        headers=_auth(token),
    )
    assert disable.status_code == 200
    assert disable.json()["improvement_telemetry_enabled"] is False

    response = client.post(
        f"/workspaces/{workspace_id}/product-signals",
        json={
            "signal_type": "chart_override",
            "context": {
                "source_message_id": "m",
                "planned_chart_type": "bar",
                "chosen_view": "table",
            },
        },
        headers=_auth(token),
    )
    assert response.status_code == 202
    assert list(session.execute(select(ProductSignal)).scalars().all()) == []
