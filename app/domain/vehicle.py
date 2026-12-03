"""Доменная сущность «Автомобиль» (таблицы vehicles и vehicle_features)."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID


class VehicleStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    RENTED = "RENTED"
    MAINTENANCE = "MAINTENANCE"
    DECOMMISSIONED = "DECOMMISSIONED"


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Vehicle:
    model_id: int
    plate_number: str
    vin: str
    year: int
    color: str
    location_id: int | None = None
    feature_ids: list[int] = field(default_factory=list)  # связь N:M через vehicle_features
    status: VehicleStatus = VehicleStatus.AVAILABLE
    odometer_km: int = 0
    fuel_level_pct: int = 100
    latitude: float | None = None
    longitude: float | None = None
    # Заполняются хранилищем при создании (в PostgreSQL — DEFAULT gen_random_uuid() и now())
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        # СУБД возвращает ENUM строкой — приводим к доменному типу
        self.status = VehicleStatus(self.status)
