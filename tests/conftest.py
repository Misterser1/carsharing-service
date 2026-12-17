from collections.abc import Callable
from itertools import count

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import create_access_token
from app.domain.user import User, UserRole
from app.main import create_app
from app.services.vehicle_service import VehicleService
from tests.fakes import FakeDatabase, FakeUnitOfWork, InMemoryVehicleRepository

DB_ENV = {
    "db_host": "localhost",
    "db_user": "test_user",
    "db_password": "test_password",
    "db_name": "test_db",
    "jwt_secret": "test-jwt-secret-0123456789abcdef0123",
}


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: тесты не зависят от локального .env
    return Settings(_env_file=None, app_env="test", **DB_ENV)


@pytest.fixture
def database() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def app(settings: Settings, database: FakeDatabase, uow: FakeUnitOfWork) -> FastAPI:
    # API-тесты без PostgreSQL: репозитории в памяти с теми же интерфейсами
    return create_app(
        settings,
        database=database,
        vehicle_repository=uow.vehicles,
        uow_factory=lambda: uow,
        user_repository=uow.users,
    )


@pytest.fixture
def make_user(settings: Settings, uow: FakeUnitOfWork) -> Callable[..., tuple[User, dict]]:
    """Создаёт пользователя с ролью и возвращает его вместе с заголовком Authorization."""
    numbers = count(1)

    def factory(role: UserRole = UserRole.DRIVER) -> tuple[User, dict]:
        n = next(numbers)
        user = uow.users.create(
            User(
                email=f"{role.lower()}{n}@example.com",
                phone=f"+7900000000{n}",
                password_hash="not-used",
                full_name=f"{role} {n}",
                role=role,
            )
        )
        token = create_access_token(
            user.id, user.role, secret=settings.jwt_secret.get_secret_value(), ttl_seconds=600
        )
        return user, {"Authorization": f"Bearer {token}"}

    return factory


@pytest.fixture
def anon_client(app: FastAPI) -> TestClient:
    """Клиент без токена."""
    return TestClient(app)


@pytest.fixture
def client(app: FastAPI, make_user) -> TestClient:
    """Клиент администратора: проверки автопарка из ЛР2–ЛР8 идут под ролью ADMIN."""
    _, headers = make_user(UserRole.ADMIN)
    return TestClient(app, headers=headers)


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def service() -> VehicleService:
    return VehicleService(InMemoryVehicleRepository())


@pytest.fixture
def vehicle_payload() -> dict:
    return {
        "model_id": 1,
        "location_id": 10,
        "plate_number": "A123BC777",
        "vin": "XW8ZZZ61ZJG000001",
        "year": 2022,
        "color": "белый",
        "feature_ids": [1, 2],
    }
