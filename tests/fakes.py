"""Подставные реализации для модульных тестов: без PostgreSQL и без сети.

InMemoryVehicleRepository реализует тот же интерфейс VehicleRepository, что и
PostgresVehicleRepository, и так же сообщает об ошибках — сервис не видит разницы.
"""

import copy
import threading
from uuid import UUID, uuid4

from app.domain.errors import AlreadyExistsError, NotFoundError
from app.domain.vehicle import Vehicle, VehicleStatus, utcnow
from app.repositories.interfaces import VehicleRepository, normalize_page
from app.repositories.postgres.vehicles import MESSAGES


class FakeDatabase:
    """Подменяет PostgreSQL в тестах API: доступность задаётся флагом."""

    def __init__(self, up: bool = True) -> None:
        self.up = up
        self.closed = False

    def ping(self, timeout: float = 2.0) -> bool:
        return self.up

    def close(self) -> None:
        self.closed = True


class InMemoryVehicleRepository(VehicleRepository):
    def __init__(self) -> None:
        self._items: dict[UUID, Vehicle] = {}
        self._lock = threading.Lock()

    # объявлен до метода list(): ниже имя list в классе указывает уже на метод
    def _filter(self, status: VehicleStatus | None, location_id: int | None) -> list[Vehicle]:
        with self._lock:
            return [
                v
                for v in self._items.values()
                if (status is None or v.status == status)
                and (location_id is None or v.location_id == location_id)
            ]

    # Наружу отдаём копии, чтобы изменения сохранялись только через update().
    def create(self, vehicle: Vehicle) -> Vehicle:
        with self._lock:
            for constraint, field_name in [
                ("uq_vehicles_plate_number", "plate_number"),
                ("uq_vehicles_vin", "vin"),
            ]:
                value = getattr(vehicle, field_name)
                if any(getattr(v, field_name) == value for v in self._items.values()):
                    raise AlreadyExistsError(
                        "VEHICLE_ALREADY_EXISTS", MESSAGES[constraint], {"constraint": constraint}
                    )
            vehicle.id = uuid4()
            vehicle.created_at = vehicle.updated_at = utcnow()
            self._items[vehicle.id] = copy.deepcopy(vehicle)
        return vehicle

    def get_by_id(self, vehicle_id: UUID) -> Vehicle:
        with self._lock:
            if vehicle_id not in self._items:
                raise _not_found(vehicle_id)
            return copy.deepcopy(self._items[vehicle_id])

    def get_for_update(self, vehicle_id: UUID) -> Vehicle:
        return self.get_by_id(vehicle_id)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        status: VehicleStatus | None = None,
        location_id: int | None = None,
    ) -> list[Vehicle]:
        limit, offset = normalize_page(limit, offset)
        found = sorted(self._filter(status, location_id), key=lambda v: str(v.id))
        found.sort(key=lambda v: v.created_at, reverse=True)  # как ORDER BY created_at DESC, id
        return [copy.deepcopy(v) for v in found[offset : offset + limit]]

    def count(self, *, status: VehicleStatus | None = None, location_id: int | None = None) -> int:
        return len(self._filter(status, location_id))

    def update(self, vehicle: Vehicle) -> Vehicle:
        with self._lock:
            if vehicle.id not in self._items:
                raise _not_found(vehicle.id)
            vehicle.updated_at = utcnow()
            self._items[vehicle.id] = copy.deepcopy(vehicle)
        return vehicle

    def delete(self, vehicle_id: UUID) -> None:
        with self._lock:
            if self._items.pop(vehicle_id, None) is None:
                raise _not_found(vehicle_id)


def _not_found(vehicle_id: UUID | None) -> NotFoundError:
    return NotFoundError(
        "VEHICLE_NOT_FOUND", "Автомобиль не найден", {"vehicle_id": str(vehicle_id)}
    )
