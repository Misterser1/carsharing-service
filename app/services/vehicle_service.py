"""Бизнес-логика автопарка.

Здесь живут правила предметной области: допустимые переходы статусов, пробег не уменьшается,
нельзя списать автомобиль в аренде. Уникальность госномера и VIN гарантирует хранилище
(ограничения UNIQUE): репозиторий сообщает о нарушении через AlreadyExistsError.
Сервис не знает ни про HTTP, ни про то, где хранятся данные.
"""

from typing import Any
from uuid import UUID

from app.domain.errors import ConflictError
from app.domain.vehicle import Vehicle, VehicleStatus
from app.repositories.interfaces import VehicleRepository

# Статусы, которые оператор может выставить вручную через PATCH.
# RESERVED и RENTED ставит только сценарий аренды, DECOMMISSIONED — только списание (DELETE).
MANUAL_TRANSITIONS: dict[VehicleStatus, set[VehicleStatus]] = {
    VehicleStatus.AVAILABLE: {VehicleStatus.MAINTENANCE},
    VehicleStatus.MAINTENANCE: {VehicleStatus.AVAILABLE},
}

IN_USE = {VehicleStatus.RESERVED, VehicleStatus.RENTED}


class VehicleService:
    def __init__(self, repository: VehicleRepository) -> None:
        self._repository = repository

    def list_vehicles(
        self,
        *,
        status: VehicleStatus | None = None,
        location_id: int | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Vehicle], int]:
        items = self._repository.list(
            page_size, (page - 1) * page_size, status=status, location_id=location_id
        )
        total = self._repository.count(status=status, location_id=location_id)
        return items, total

    def get_vehicle(self, vehicle_id: UUID) -> Vehicle:
        return self._repository.get_by_id(vehicle_id)

    def create_vehicle(
        self,
        *,
        model_id: int,
        plate_number: str,
        vin: str,
        year: int,
        color: str,
        location_id: int | None = None,
        feature_ids: list[int] | None = None,
    ) -> Vehicle:
        vehicle = Vehicle(
            model_id=model_id,
            plate_number=plate_number.strip().upper(),
            vin=vin.strip().upper(),
            year=year,
            color=color,
            location_id=location_id,
            feature_ids=list(dict.fromkeys(feature_ids or [])),
        )
        return self._repository.create(vehicle)

    def update_vehicle(self, vehicle_id: UUID, changes: dict[str, Any]) -> Vehicle:
        vehicle = self.get_vehicle(vehicle_id)

        if vehicle.status == VehicleStatus.DECOMMISSIONED:
            raise ConflictError("VEHICLE_DECOMMISSIONED", "Списанный автомобиль нельзя изменить")

        new_status = changes.get("status")
        if new_status is not None and new_status != vehicle.status:
            allowed = MANUAL_TRANSITIONS.get(vehicle.status, set())
            if new_status not in allowed:
                raise ConflictError(
                    "INVALID_STATUS_TRANSITION",
                    f"Нельзя перевести автомобиль из {vehicle.status} в {new_status}",
                    {"from": vehicle.status, "to": new_status},
                )

        new_odometer = changes.get("odometer_km")
        if new_odometer is not None and new_odometer < vehicle.odometer_km:
            raise ConflictError(
                "ODOMETER_DECREASE",
                "Пробег не может уменьшиться",
                {"current": vehicle.odometer_km, "requested": new_odometer},
            )

        for field_name, value in changes.items():
            setattr(vehicle, field_name, value)
        return self._repository.update(vehicle)

    def decommission_vehicle(self, vehicle_id: UUID) -> None:
        vehicle = self.get_vehicle(vehicle_id)

        if vehicle.status == VehicleStatus.DECOMMISSIONED:
            return  # повторное списание ничего не меняет: DELETE идемпотентен
        if vehicle.status in IN_USE:
            raise ConflictError(
                "VEHICLE_IN_USE",
                "Нельзя списать автомобиль, который забронирован или в аренде",
                {"status": vehicle.status},
            )

        vehicle.status = VehicleStatus.DECOMMISSIONED
        vehicle.location_id = None
        self._repository.update(vehicle)
