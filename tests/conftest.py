import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.vehicle_service import VehicleService
from tests.fakes import FakeDatabase, FakeUnitOfWork, InMemoryVehicleRepository

DB_ENV = {
    "db_host": "localhost",
    "db_user": "test_user",
    "db_password": "test_password",
    "db_name": "test_db",
}


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: тесты не зависят от локального .env
    return Settings(_env_file=None, app_env="test", **DB_ENV)


@pytest.fixture
def database() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(settings: Settings, database: FakeDatabase, uow: FakeUnitOfWork) -> TestClient:
    # API-тесты без PostgreSQL: репозитории в памяти с теми же интерфейсами
    app = create_app(
        settings,
        database=database,
        vehicle_repository=uow.vehicles,
        uow_factory=lambda: uow,
    )
    return TestClient(app)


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
