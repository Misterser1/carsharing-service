"""ЛР10: наблюдаемость — журнал запросов (access log) и /api/v1/health."""

import logging

from app.core.logging import FORMAT, RequestIdFilter


def access_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "app.access"]


def test_every_request_is_logged_once(client, caplog):
    caplog.set_level(logging.INFO)

    response = client.get("/api/v1/vehicles", params={"limit": 5})

    [line] = access_lines(caplog)
    assert line.startswith("method=GET path=/api/v1/vehicles status=200 latency_ms=")
    assert "limit" not in line  # строка запроса не пишется, только путь
    assert "role=ADMIN" in line  # client в тестах — администратор
    assert response.status_code == 200


def test_access_log_has_request_id_and_user(client, make_user, caplog):
    caplog.set_level(logging.INFO)
    caplog.handler.addFilter(RequestIdFilter())
    caplog.handler.setFormatter(logging.Formatter(FORMAT))
    driver, auth = make_user()

    response = client.get("/api/v1/me", headers=auth)

    request_id = response.headers["X-Request-ID"]
    line = next(x for x in caplog.text.splitlines() if "app.access" in x)
    assert f"[request_id={request_id}]" in line
    assert f"user_id={driver.id} role=DRIVER" in line
    assert "status=200" in line


def test_secrets_are_not_logged(anon_client, make_user, caplog):
    caplog.set_level(logging.DEBUG)
    _, auth = make_user()
    token = auth["Authorization"].removeprefix("Bearer ")
    register = {
        "email": "vera@example.com",
        "phone": "+79165554433",
        "password": "very-secret-pass",
        "full_name": "Вера",
    }

    anon_client.post("/api/v1/auth/register", json=register)
    anon_client.post(
        "/api/v1/auth/login", json={"email": "vera@example.com", "password": "very-secret-pass"}
    )
    anon_client.get("/api/v1/vehicles", headers=auth)
    anon_client.get("/api/v1/vehicles", headers={"Authorization": "Bearer forged.token.value"})

    assert "very-secret-pass" not in caplog.text
    assert token not in caplog.text and "forged.token" not in caplog.text
    assert "Authorization" not in caplog.text
    statuses = [line.split("status=")[1].split()[0] for line in access_lines(caplog)]
    assert statuses == ["201", "200", "200", "401"]
    # неавторизованный запрос — без пользователя
    assert access_lines(caplog)[-1].endswith("user_id=- role=-")


def test_failed_request_is_logged_as_500(settings, database, make_user, caplog):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.test_errors import BrokenRepository

    _, auth = make_user()
    app = create_app(settings, database=database, vehicle_repository=BrokenRepository())
    client = TestClient(app, raise_server_exceptions=False, headers=auth)
    caplog.set_level(logging.INFO)

    response = client.get("/api/v1/vehicles/00000000-0000-0000-0000-000000000001")

    assert response.status_code == 500
    assert "status=500" in access_lines(caplog)[-1]


def test_health_reports_db_state(client, database):
    up = client.get("/api/v1/health")
    database.up = False
    down = client.get("/api/v1/health")

    assert (up.status_code, up.json()["status"], up.json()["db"]) == (200, "UP", "UP")
    assert (down.status_code, down.json()["status"], down.json()["db"]) == (503, "DOWN", "DOWN")
    assert down.json()["timestamp"].endswith("Z")
