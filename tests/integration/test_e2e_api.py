"""ЛР10: сквозной сценарий через HTTP на настоящей PostgreSQL (End-to-End API).

Приложение собирается целиком — create_app() сам подключается к тестовой БД, все слои
настоящие: HTTP → JWT → сервисы → репозитории → PostgreSQL. Заглушек нет.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from app.core.config import Settings
from app.domain.user import UserRole
from app.main import create_app
from app.repositories.postgres import PostgresUserRepository
from app.services.auth_service import AuthService
from tests.integration.conftest import TEST_DATABASE_URL, make_location

JWT_SECRET = "e2e-test-secret-0123456789abcdef0123456789"
ADMIN = {"email": "admin@example.com", "password": "admin-pass-2026"}
DRIVER = {
    "email": "anna@example.com",
    "phone": "+79161112233",
    "password": "anna-pass-2026",
    "full_name": "Анна Водитель",
}


@pytest.fixture
def api(pool) -> Iterator[TestClient]:
    url = conninfo_to_dict(TEST_DATABASE_URL)
    settings = Settings(
        _env_file=None,
        app_env="test",
        db_host=url["host"],
        db_port=int(url.get("port", 5432)),
        db_user=url["user"],
        db_password=url["password"],
        db_name=url["dbname"],
        db_max_conns=3,
        jwt_secret=JWT_SECRET,
    )
    with TestClient(create_app(settings)) as client:  # with — запускает lifespan (подключение)
        yield client


@pytest.fixture
def admin(pool) -> None:
    # персонал создаётся командой python -m app.cli create-user — она вызывает тот же сервис
    service = AuthService(PostgresUserRepository(pool), jwt_secret=JWT_SECRET, jwt_ttl=600)
    service.register(
        email=ADMIN["email"],
        phone="+79990000001",
        password=ADMIN["password"],
        full_name="Администратор",
        role=UserRole.ADMIN,
    )


@pytest.fixture
def location_id(locations) -> int:
    return locations.create(make_location()).id


def bearer(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_full_rental_lifecycle(api, admin, model_id, tariff_id, location_id):
    # 0. сервис и БД доступны
    health = api.get("/api/v1/health")
    assert health.status_code == 200
    assert (health.json()["status"], health.json()["db"]) == ("UP", "UP")

    # 1. регистрация и вход водителя
    registered = api.post("/api/v1/auth/register", json=DRIVER)
    assert registered.status_code == 201
    assert "password" not in registered.text
    assert api.post("/api/v1/auth/register", json=DRIVER).status_code == 409
    wrong = api.post(
        "/api/v1/auth/login", json={"email": DRIVER["email"], "password": "wrong-password"}
    )
    assert wrong.status_code == 401
    driver = bearer(api, DRIVER["email"], DRIVER["password"])
    staff = bearer(api, ADMIN["email"], ADMIN["password"])
    assert api.get("/api/v1/me", headers=driver).json()["email"] == DRIVER["email"]

    # 2. автомобиль добавляет только персонал
    car = {
        "model_id": model_id,
        "location_id": location_id,
        "plate_number": "A777AA777",
        "vin": "XW8ZZZ61ZJG777777",
        "year": 2024,
        "color": "белый",
    }
    assert api.post("/api/v1/vehicles", json=car).status_code == 401
    assert api.post("/api/v1/vehicles", json=car, headers=driver).status_code == 403
    created = api.post("/api/v1/vehicles", json=car, headers=staff)
    assert created.status_code == 201
    vehicle_id = created.json()["id"]
    assert created.headers["location"] == f"/api/v1/vehicles/{vehicle_id}"
    assert api.post("/api/v1/vehicles", json=car, headers=staff).status_code == 409  # дубликат

    # 3. список и карточка — для любой роли
    listed = api.get("/api/v1/vehicles", params={"status": "AVAILABLE"}, headers=driver).json()
    assert [v["id"] for v in listed["items"]] == [vehicle_id]
    assert api.get(f"/api/v1/vehicles/{vehicle_id}", headers=driver).status_code == 200

    # 4. бронирование: водитель — из токена, автомобиль становится RESERVED
    booking = {"vehicle_id": vehicle_id, "tariff_id": tariff_id, "start_location_id": location_id}
    rental = api.post("/api/v1/rentals", json=booking, headers=driver)
    assert rental.status_code == 201, rental.text
    rental_id = rental.json()["id"]
    assert rental.json()["driver_id"] == registered.json()["id"]
    assert rental.json()["status"] == "RESERVED"
    card = api.get(f"/api/v1/vehicles/{vehicle_id}", headers=driver).json()
    assert card["status"] == "RESERVED"

    # 5. конфликты бизнес-логики
    again = api.post("/api/v1/rentals", json=booking, headers=driver)
    assert again.status_code == 409 and again.json()["error"]["code"] == "CONFLICT"
    busy = api.delete(f"/api/v1/vehicles/{vehicle_id}", headers=staff)
    assert busy.status_code == 409  # забронированный автомобиль списать нельзя
    other = bearer(api, *_register_other(api))
    assert api.get(f"/api/v1/rentals/{rental_id}", headers=other).status_code == 403

    # 6. отмена брони и удаление (списание) автомобиля
    cancelled = api.post(f"/api/v1/rentals/{rental_id}/cancel", headers=driver)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert api.post(f"/api/v1/rentals/{rental_id}/cancel", headers=driver).status_code == 409
    assert api.delete(f"/api/v1/vehicles/{vehicle_id}", headers=staff).status_code == 204
    final = api.get(f"/api/v1/vehicles/{vehicle_id}", headers=staff).json()
    assert final["status"] == "DECOMMISSIONED" and final["location_id"] is None

    # в каждом ответе — идентификатор запроса для поиска в журнале
    assert len(cancelled.headers["X-Request-ID"]) == 36


def _register_other(api: TestClient) -> tuple[str, str]:
    other = {**DRIVER, "email": "boris@example.com", "phone": "+79161112244"}
    assert api.post("/api/v1/auth/register", json=other).status_code == 201
    return other["email"], other["password"]
