"""Реализации репозиториев для PostgreSQL (psycopg 3, только параметризованные запросы)."""

from app.repositories.postgres.db import DBTX, Tx, map_error
from app.repositories.postgres.locations import PostgresLocationRepository
from app.repositories.postgres.rentals import PostgresRentalRepository
from app.repositories.postgres.unit_of_work import PostgresUnitOfWork
from app.repositories.postgres.users import PostgresUserRepository
from app.repositories.postgres.vehicles import PostgresVehicleRepository

__all__ = [
    "DBTX",
    "PostgresLocationRepository",
    "PostgresRentalRepository",
    "PostgresUnitOfWork",
    "PostgresUserRepository",
    "PostgresVehicleRepository",
    "Tx",
    "map_error",
]
