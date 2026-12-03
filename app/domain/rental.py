"""Доменная сущность «Аренда» (таблица rentals)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID


class RentalStatus(StrEnum):
    RESERVED = "RESERVED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


OPEN_RENTAL_STATUSES = {RentalStatus.RESERVED, RentalStatus.ACTIVE}


@dataclass
class Rental:
    driver_id: UUID
    vehicle_id: UUID
    tariff_id: int
    reservation_expires_at: datetime
    start_location_id: int | None = None
    end_location_id: int | None = None
    status: RentalStatus = RentalStatus.RESERVED
    started_at: datetime | None = None
    ended_at: datetime | None = None
    start_odometer_km: int | None = None
    end_odometer_km: int | None = None
    start_fuel_pct: int | None = None
    end_fuel_pct: int | None = None
    total_amount: Decimal | None = None  # деньги — только Decimal
    id: UUID | None = None
    reserved_at: datetime | None = None

    def __post_init__(self) -> None:
        self.status = RentalStatus(self.status)
