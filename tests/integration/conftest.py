"""Интеграционные тесты репозиториев на настоящей PostgreSQL.

Нужна отдельная тестовая БД с применёнными миграциями (scripts/prepare_test_db.sh)
и переменная TEST_DATABASE_URL. Без неё тесты пропускаются.
"""

import os
from collections.abc import Iterator
from decimal import Decimal

import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from app.domain.location import Location
from app.domain.user import User
from app.domain.vehicle import Vehicle
from app.repositories.postgres import (
    PostgresLocationRepository,
    PostgresRentalRepository,
    PostgresUserRepository,
    PostgresVehicleRepository,
)

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "")

# Рабочие таблицы; справочники (классы, модели, опции из миграции 000002) не трогаем
TABLES = (
    "incidents, maintenance_records, payments, deposit_holds, vehicle_readings, rentals, "
    "tariffs, vehicle_features, vehicles, locations, driver_profiles, users"
)


@pytest.fixture(scope="session")
def pool() -> Iterator[ConnectionPool]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL не задан (см. scripts/prepare_test_db.sh)")
    dbname = conninfo_to_dict(TEST_DATABASE_URL).get("dbname", "")
    if not dbname.endswith("_test"):
        # тесты очищают таблицы — рабочую базу сюда подставлять нельзя
        pytest.exit(f"TEST_DATABASE_URL указывает на базу {dbname!r}, а не на *_test")
    with ConnectionPool(TEST_DATABASE_URL, min_size=1, max_size=5) as pool:
        yield pool


@pytest.fixture(autouse=True)
def clean_tables(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        # в текст запроса подставляется только константа TABLES, а не внешние данные
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")


@pytest.fixture
def users(pool: ConnectionPool) -> PostgresUserRepository:
    return PostgresUserRepository(pool)


@pytest.fixture
def locations(pool: ConnectionPool) -> PostgresLocationRepository:
    return PostgresLocationRepository(pool)


@pytest.fixture
def vehicles(pool: ConnectionPool) -> PostgresVehicleRepository:
    return PostgresVehicleRepository(pool)


@pytest.fixture
def rentals(pool: ConnectionPool) -> PostgresRentalRepository:
    return PostgresRentalRepository(pool)


@pytest.fixture
def model_id(pool: ConnectionPool) -> int:
    """Kia Rio из справочника, который добавляет миграция 000002."""
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT id FROM vehicle_models WHERE brand = %s AND model = %s", ("Kia", "Rio")
        ).fetchone()
    return row[0]


@pytest.fixture
def tariff_id(pool: ConnectionPool) -> int:
    with pool.connection() as conn:
        row = conn.execute(
            """
            INSERT INTO tariffs (class_id, name, price_per_minute, price_per_km,
                                 price_per_day, deposit_amount)
            SELECT id, 'Эконом базовый', 9.90, 12.00, 2990.00, 5000.00
            FROM vehicle_classes WHERE code = 'ECONOMY'
            RETURNING id
            """
        ).fetchone()
    return row[0]


def make_user(n: int = 1, **overrides) -> User:
    data = {
        "email": f"driver{n}@example.com",
        "phone": f"+7900000000{n}",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA",
        "full_name": f"Водитель {n}",
    }
    return User(**{**data, **overrides})


def make_vehicle(model_id: int, n: int = 1, **overrides) -> Vehicle:
    data = {
        "model_id": model_id,
        "plate_number": f"A{n:03d}AA777",
        "vin": f"XW8ZZZ61ZJG{n:06d}",
        "year": 2023,
        "color": "белый",
    }
    return Vehicle(**{**data, **overrides})


def make_location(n: int = 1, **overrides) -> Location:
    data = {
        "name": f"Парковка {n}",
        "address": f"ул. Тверская, {n}",
        "latitude": Decimal("55.757600"),
        "longitude": Decimal("37.613100"),
        "capacity": 20,
    }
    return Location(**{**data, **overrides})
