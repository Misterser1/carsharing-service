"""Схемы запросов и ответов /api/v1/vehicles (соответствуют openapi.yaml)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.domain.vehicle import VehicleStatus

# Правила не слабее ограничений БД (миграция 000001): ck_vehicles_year, ck_vehicles_fuel, ...
VIN_PATTERN = r"^[A-HJ-NPR-Za-hj-npr-z0-9]{17}$"  # 17 символов, без I, O, Q
PLATE_PATTERN = r"^[A-Za-zА-Яа-яЁё0-9]{6,12}$"
Latitude = Field(default=None, ge=-90, le=90, validate_default=True)
Longitude = Field(default=None, ge=-180, le=180, validate_default=True)


def coordinates_together(longitude: float | None, info: ValidationInfo) -> float | None:
    """Проверка связи двух полей: широта и долгота передаются только вместе."""
    if (info.data.get("latitude") is None) != (longitude is None):
        raise ValueError("latitude и longitude передаются только вместе")
    return longitude


class VehicleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: int = Field(ge=1)
    location_id: int | None = Field(default=None, ge=1)
    plate_number: str = Field(pattern=PLATE_PATTERN, examples=["A123BC777"])
    vin: str = Field(pattern=VIN_PATTERN, examples=["XW8ZZZ61ZJG000001"])
    year: int = Field(ge=2000, le=2100)
    color: str = Field(min_length=1, max_length=30)
    feature_ids: list[int] = Field(default=[], max_length=20)

    @field_validator("feature_ids")
    @classmethod
    def positive_ids(cls, ids: list[int]) -> list[int]:
        if any(i < 1 for i in ids):
            raise ValueError("идентификаторы опций должны быть положительными")
        return ids


class VehicleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_id: int | None = Field(default=None, ge=1)
    color: str | None = Field(default=None, min_length=1, max_length=30)
    status: VehicleStatus | None = None
    odometer_km: int | None = Field(default=None, ge=0)
    fuel_level_pct: int | None = Field(default=None, ge=0, le=100)
    latitude: float | None = Latitude
    longitude: float | None = Longitude

    _coordinates = field_validator("longitude")(coordinates_together)

    @model_validator(mode="after")
    def at_least_one_field(self) -> "VehicleUpdateRequest":
        # minProperties: 1 из спецификации
        if not self.model_fields_set:
            raise ValueError("Нужно передать хотя бы одно поле")
        # null допустим только для парковки (авто сняли с парковки) и координат
        for name in self.model_fields_set - {"location_id", "latitude", "longitude"}:
            if getattr(self, name) is None:
                raise ValueError(f"Поле {name} не может быть null")
        return self


class VehicleReplaceRequest(BaseModel):
    """PUT: полное изменение — передаются все изменяемые поля (location_id может быть null)."""

    model_config = ConfigDict(extra="forbid")

    location_id: int | None = Field(ge=1)
    color: str = Field(min_length=1, max_length=30)
    status: VehicleStatus
    odometer_km: int = Field(ge=0)
    fuel_level_pct: int = Field(ge=0, le=100)
    latitude: float | None = Latitude
    longitude: float | None = Longitude

    _coordinates = field_validator("longitude")(coordinates_together)


class VehicleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_id: int
    location_id: int | None
    plate_number: str
    vin: str
    year: int
    color: str
    feature_ids: list[int]
    status: VehicleStatus
    odometer_km: int
    fuel_level_pct: int
    latitude: float | None
    longitude: float | None
    created_at: datetime
    updated_at: datetime


class VehicleListResponse(BaseModel):
    items: list[VehicleResponse]
    page: int
    page_size: int
    total: int
