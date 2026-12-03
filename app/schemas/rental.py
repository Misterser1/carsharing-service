"""DTO запросов и ответов /api/v1/rentals (RentalCreateRequest и Rental в openapi.yaml)."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.rental import RentalStatus


class RentalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # до появления аутентификации (JWT) водитель передаётся в теле запроса
    driver_id: UUID
    vehicle_id: UUID
    tariff_id: int = Field(ge=1)
    start_location_id: int = Field(ge=1)
    reservation_minutes: int = Field(default=20, ge=1, le=60)


class RentalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    driver_id: UUID
    vehicle_id: UUID
    tariff_id: int
    start_location_id: int | None
    end_location_id: int | None
    status: RentalStatus
    reserved_at: datetime
    reservation_expires_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    start_odometer_km: int | None
    end_odometer_km: int | None
    start_fuel_pct: int | None
    end_fuel_pct: int | None
    total_amount: Decimal | None
