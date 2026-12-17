"""Валидация и централизованная обработка ошибок на уровне HTTP (без БД).

Все ответы об ошибках имеют формат {"error": {code, message, details?, requestId, timestamp}}.
"""

import logging
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import FakeUnitOfWork, InMemoryVehicleRepository


def error_of(response) -> dict:
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["requestId"] == response.headers["X-Request-ID"]
    assert error["timestamp"].endswith("Z")
    return error


def fields(error: dict) -> set[str | None]:
    return {d["field"] for d in error.get("details", [])}


def test_validation_error_lists_all_fields(client):
    """П1: несколько ошибочных полей — 400 VALIDATION_ERROR, в details все поля."""
    response = client.post(
        "/api/v1/vehicles",
        json={"model_id": 0, "plate_number": "", "vin": "SHORT", "year": 1999, "color": ""},
    )

    assert response.status_code == 400
    error = error_of(response)
    assert error["code"] == "VALIDATION_ERROR"
    assert fields(error) == {"model_id", "plate_number", "vin", "year", "color"}


def test_related_fields_rule(client, vehicle_payload):
    """П2: проверка связи полей — широта без долготы."""
    vehicle_id = client.post("/api/v1/vehicles", json=vehicle_payload).json()["id"]

    response = client.patch(f"/api/v1/vehicles/{vehicle_id}", json={"latitude": 55.75})

    error = error_of(response)
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert fields(error) == {"longitude"}


def test_unknown_field_is_malformed_json(client, vehicle_payload):
    """П3: массовое присваивание — неизвестное поле отклоняется."""
    response = client.post("/api/v1/vehicles", json={**vehicle_payload, "role": "admin"})

    error = error_of(response)
    assert response.status_code == 400
    assert error["code"] == "MALFORMED_JSON"
    assert fields(error) == {"role"}


def test_broken_json_is_malformed_json(client):
    """П4: синтаксически неверный JSON."""
    response = client.post(
        "/api/v1/vehicles", content='{"model_id":', headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert error_of(response)["code"] == "MALFORMED_JSON"


def test_wrong_value_type_is_malformed_json(client, vehicle_payload):
    response = client.post("/api/v1/vehicles", json={**vehicle_payload, "year": "две тысячи"})

    assert response.status_code == 400
    assert error_of(response)["code"] == "MALFORMED_JSON"


@pytest.mark.parametrize(
    ("params", "field"),
    [({"limit": 1000}, "limit"), ({"limit": 0}, "limit"), ({"offset": -1}, "offset")],
)
def test_query_params_are_validated(client, params, field):
    """П5: limit от 1 до 100, offset не меньше 0."""
    response = client.get("/api/v1/vehicles", params=params)

    error = error_of(response)
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert fields(error) == {field}


def test_path_id_format_is_validated(client):
    """П6: id не в формате UUID — 400, а не 500 и не 404."""
    response = client.get("/api/v1/vehicles/abc")

    error = error_of(response)
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert fields(error) == {"vehicle_id"}


@pytest.mark.parametrize("path", [f"/api/v1/vehicles/{uuid4()}", "/api/v1/no-such-path"])
def test_not_found(client, path):
    """П8: ресурс не найден или неизвестный путь — 404 NOT_FOUND."""
    response = client.get(path)

    assert response.status_code == 404
    assert error_of(response)["code"] == "NOT_FOUND"


def test_method_not_allowed(client):
    response = client.delete("/api/v1/vehicles")

    assert response.status_code == 405
    assert error_of(response)["code"] == "METHOD_NOT_ALLOWED"


class BrokenRepository(InMemoryVehicleRepository):
    """Имитирует сбой хранилища с текстом, который клиенту показывать нельзя."""

    def get_by_id(self, vehicle_id):
        raise RuntimeError('relation "vehicles" does not exist (password=secret)')


def test_internal_error_is_hidden_but_logged(settings, database, make_user, caplog):
    """П9: 500 — клиенту только общее сообщение; текст и стек — в журнале с тем же requestId."""
    _, auth = make_user()
    app = create_app(
        settings,
        database=database,
        vehicle_repository=BrokenRepository(),
        uow_factory=FakeUnitOfWork,
    )
    client = TestClient(app, raise_server_exceptions=False, headers=auth)
    caplog.set_level(logging.ERROR)

    response = client.get(f"/api/v1/vehicles/{uuid4()}")

    error = error_of(response)
    assert response.status_code == 500
    assert error["code"] == "INTERNAL_ERROR"
    assert error["message"] == "Внутренняя ошибка сервера"
    assert "relation" not in response.text and "secret" not in response.text
    logged = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert logged[0].request_id == error["requestId"]  # та же строка журнала
    assert "relation" in caplog.text and "Traceback" in caplog.text


def test_request_id_in_every_response(client, vehicle_payload):
    ok = client.post("/api/v1/vehicles", json=vehicle_payload)
    failed = client.get("/api/v1/vehicles/abc")
    own_id = str(uuid4())
    echoed = client.get("/api/v1/health", headers={"X-Request-ID": own_id})

    UUID(ok.headers["X-Request-ID"])
    assert failed.headers["X-Request-ID"] == failed.json()["error"]["requestId"]
    assert echoed.headers["X-Request-ID"] == own_id  # id от клиента/балансировщика сохраняется
