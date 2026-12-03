"""Сборка зависимостей для обработчиков (Dependency Injection через FastAPI Depends)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings
from app.core.database import Database
from app.repositories.interfaces import UnitOfWork, VehicleRepository
from app.services.rental_service import RentalService
from app.services.vehicle_service import VehicleService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_vehicle_repository(request: Request) -> VehicleRepository:
    return request.app.state.vehicle_repository


def get_vehicle_service(
    repository: Annotated[VehicleRepository, Depends(get_vehicle_repository)],
) -> VehicleService:
    return VehicleService(repository)


def get_rental_service(request: Request) -> RentalService:
    uow_factory: Callable[[], UnitOfWork] = request.app.state.uow_factory
    return RentalService(uow_factory)


SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]
VehicleServiceDep = Annotated[VehicleService, Depends(get_vehicle_service)]
RentalServiceDep = Annotated[RentalService, Depends(get_rental_service)]
