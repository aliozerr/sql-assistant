from fastapi.testclient import TestClient

from sql_assistant.api.app import create_app


def test_local_frontend_origin_can_preflight_auth_requests() -> None:
    client = TestClient(create_app())

    response = client.options(
        "/auth/register",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_local_frontend_origin_can_use_dynamic_vite_ports() -> None:
    client = TestClient(create_app())

    response = client.options(
        "/auth/register",
        headers={
            "Origin": "http://127.0.0.1:5174",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5174"


def test_unknown_origin_is_not_allowed_for_preflight() -> None:
    client = TestClient(create_app())

    response = client.options(
        "/auth/register",
        headers={
            "Origin": "http://malicious.example",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 400
