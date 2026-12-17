from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import InMemoryVehicleRepository


@pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
def test_health(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    body = response.json()
    assert body["status"] == "pass"
    assert body["app_name"] == "Carsharing Rental API"
    assert body["version"] == "1.0.0"
    assert body["environment"] == "test"
    assert body["uptime_seconds"] >= 0
    assert body["db"] == "up"
    UUID(response.headers["X-Request-ID"])


@pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
def test_health_is_503_when_db_is_down(client, database, path):
    database.up = False

    response = client.get(path)

    assert response.status_code == 503
    assert response.json()["status"] == "fail"
    assert response.json()["db"] == "down"


def test_vehicle_crud(client, vehicle_payload):
    created = client.post("/api/v1/vehicles", json=vehicle_payload)
    assert created.status_code == 201
    vehicle = created.json()
    assert vehicle["status"] == "AVAILABLE"

    got = client.get(f"/api/v1/vehicles/{vehicle['id']}")
    assert got.status_code == 200
    assert got.json()["plate_number"] == "A123BC777"

    patched = client.patch(f"/api/v1/vehicles/{vehicle['id']}", json={"status": "MAINTENANCE"})
    assert patched.status_code == 200
    assert patched.json()["status"] == "MAINTENANCE"

    deleted = client.delete(f"/api/v1/vehicles/{vehicle['id']}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(f"/api/v1/vehicles/{vehicle['id']}").json()["status"] == "DECOMMISSIONED"


def test_list_with_filter_and_pagination(client, vehicle_payload):
    for i in range(3):
        client.post(
            "/api/v1/vehicles",
            json={**vehicle_payload, "plate_number": f"A{i}00BC777", "vin": f"XW8ZZZ61ZJG00000{i}"},
        )
    first_id = client.get("/api/v1/vehicles").json()["items"][0]["id"]
    client.patch(f"/api/v1/vehicles/{first_id}", json={"status": "MAINTENANCE"})

    page = client.get("/api/v1/vehicles", params={"page": 1, "page_size": 2}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2

    available = client.get("/api/v1/vehicles", params={"status": "AVAILABLE"}).json()
    assert available["total"] == 2


def test_not_found_uses_error_response(client):
    response = client.get(f"/api/v1/vehicles/{uuid4()}")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "Автомобиль не найден"
    assert body["error"]["requestId"] == response.headers["X-Request-ID"]


def test_validation_error_is_400(client, vehicle_payload):
    response = client.post("/api/v1/vehicles", json={**vehicle_payload, "vin": "short"})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["details"][0]["field"] == "vin"


def test_empty_patch_is_400(client, vehicle_payload):
    vehicle_id = client.post("/api/v1/vehicles", json=vehicle_payload).json()["id"]

    assert client.patch(f"/api/v1/vehicles/{vehicle_id}", json={}).status_code == 400
    assert client.patch(f"/api/v1/vehicles/{vehicle_id}", json={"color": None}).status_code == 400


def test_duplicate_is_409(client, vehicle_payload):
    client.post("/api/v1/vehicles", json=vehicle_payload)
    response = client.post("/api/v1/vehicles", json=vehicle_payload)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"
    assert "госномером" in response.json()["error"]["message"]


def test_unknown_route_uses_error_response(client):
    response = client.get("/api/v1/unknown")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_docs_disabled_in_prod(settings, database):
    prod_settings = settings.model_copy(update={"app_env": "production"})
    prod = TestClient(
        create_app(prod_settings, database=database, vehicle_repository=InMemoryVehicleRepository())
    )

    assert prod.get("/docs").status_code == 404
    assert prod.get("/", follow_redirects=False).headers["location"] == "/api/v1/health"


def test_root_redirects_to_docs(client):
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


# --- ЛР7: PUT, Location, аренды ------------------------------------------------------------


def test_create_returns_location(client, vehicle_payload):
    response = client.post("/api/v1/vehicles", json=vehicle_payload)

    assert response.status_code == 201
    assert response.headers["location"] == f"/api/v1/vehicles/{response.json()['id']}"


def test_put_replaces_vehicle(client, vehicle_payload):
    vehicle_id = client.post("/api/v1/vehicles", json=vehicle_payload).json()["id"]
    body = {
        "location_id": None,
        "color": "чёрный",
        "status": "MAINTENANCE",
        "odometer_km": 120,
        "fuel_level_pct": 80,
    }

    response = client.put(f"/api/v1/vehicles/{vehicle_id}", json=body)

    assert response.status_code == 200
    assert {k: response.json()[k] for k in body} == body
    # PUT — полная замена: без обязательного поля это ошибка, а не частичное изменение
    partial = client.put(f"/api/v1/vehicles/{vehicle_id}", json={"color": "синий"})
    assert partial.status_code == 400


def test_rental_flow(client, make_user, vehicle_payload):
    driver, auth = make_user()  # водитель — из токена, а не из тела запроса
    vehicle = client.post("/api/v1/vehicles", json=vehicle_payload).json()
    body = {
        "vehicle_id": vehicle["id"],
        "tariff_id": 1,
        "start_location_id": vehicle["location_id"],
    }

    wrong_place = client.post(
        "/api/v1/rentals", json={**body, "start_location_id": 99}, headers=auth
    )
    created = client.post("/api/v1/rentals", json=body, headers=auth)
    rental_id = created.json()["id"]
    busy = client.post("/api/v1/rentals", json=body, headers=auth)

    assert wrong_place.status_code == 400
    assert wrong_place.json()["error"]["code"] == "INVALID_INPUT"
    assert wrong_place.json()["error"]["message"] == "Автомобиль находится на другой парковке"
    assert created.status_code == 201
    assert created.headers["location"] == f"/api/v1/rentals/{rental_id}"
    assert created.json()["driver_id"] == str(driver.id)
    assert "password" not in created.text
    assert busy.status_code == 409
    assert client.get(f"/api/v1/rentals/{rental_id}", headers=auth).json()["status"] == "RESERVED"
    assert client.post(f"/api/v1/rentals/{rental_id}/cancel", headers=auth).status_code == 200
    assert client.post(f"/api/v1/rentals/{rental_id}/cancel", headers=auth).status_code == 409
    assert client.get(f"/api/v1/rentals/{uuid4()}", headers=auth).status_code == 404


def test_list_with_limit_and_offset(client, vehicle_payload):
    for i in range(3):
        client.post(
            "/api/v1/vehicles",
            json={**vehicle_payload, "plate_number": f"C{i}00CC777", "vin": f"XW8ZZZ61ZJG10000{i}"},
        )

    first = client.get("/api/v1/vehicles", params={"limit": 2}).json()
    rest = client.get("/api/v1/vehicles", params={"limit": 2, "offset": 2}).json()

    assert len(first["items"]) == 2 and first["total"] == 3
    assert len(rest["items"]) == 1
    assert {v["id"] for v in first["items"]}.isdisjoint(v["id"] for v in rest["items"])
