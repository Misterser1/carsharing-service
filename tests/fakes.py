"""Подставные реализации для модульных тестов: без PostgreSQL и без сети.

InMemoryVehicleRepository реализует тот же интерфейс VehicleRepository, что и
PostgresVehicleRepository, и так же сообщает об ошибках — сервис не видит разницы.
"""

import copy
import threading
from uuid import UUID, uuid4

from app.domain.errors import AlreadyExistsError, NotFoundError
from app.domain.rental import OPEN_RENTAL_STATUSES, Rental
from app.domain.user import User
from app.domain.vehicle import Vehicle, VehicleStatus, utcnow
from app.repositories.interfaces import (
    RentalRepository,
    UnitOfWork,
    UserRepository,
    VehicleRepository,
    normalize_page,
)
from app.repositories.postgres.rentals import MESSAGES as RENTAL_MESSAGES
from app.repositories.postgres.users import MESSAGES as USER_MESSAGES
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


class InMemoryUserRepository(UserRepository):
    def __init__(self) -> None:
        self._items: dict[UUID, User] = {}

    def create(self, user: User) -> User:
        # как uq_users_email и uq_users_phone в PostgreSQL
        for other in self._items.values():
            if other.email == user.email:
                raise AlreadyExistsError("USER_ALREADY_EXISTS", USER_MESSAGES["uq_users_email"])
            if other.phone == user.phone:
                raise AlreadyExistsError("USER_ALREADY_EXISTS", USER_MESSAGES["uq_users_phone"])
        user.id = uuid4()
        user.created_at = user.updated_at = utcnow()
        self._items[user.id] = copy.deepcopy(user)
        return user

    def get_by_id(self, user_id: UUID) -> User:
        if user_id not in self._items:
            raise NotFoundError("USER_NOT_FOUND", "Пользователь не найден")
        return copy.deepcopy(self._items[user_id])

    def get_by_email(self, email: str) -> User:
        for user in self._items.values():
            if user.email == email:
                return copy.deepcopy(user)
        raise NotFoundError("USER_NOT_FOUND", "Пользователь не найден")

    # объявлен до метода list(): ниже имя list в классе указывает уже на метод
    def _all(self) -> list[User]:
        return [copy.deepcopy(u) for u in self._items.values()]

    def list(self, limit: int, offset: int) -> list[User]:
        limit, offset = normalize_page(limit, offset)
        return self._all()[offset : offset + limit]

    def delete(self, user_id: UUID) -> None:
        if self._items.pop(user_id, None) is None:
            raise NotFoundError("USER_NOT_FOUND", "Пользователь не найден")


class InMemoryRentalRepository(RentalRepository):
    """Как в PostgreSQL: у водителя одна незавершённая аренда (ux_rentals_driver_open)."""

    def __init__(self) -> None:
        self._items: dict[UUID, Rental] = {}

    def create(self, rental: Rental) -> Rental:
        if any(
            r.driver_id == rental.driver_id and r.status in OPEN_RENTAL_STATUSES
            for r in self._items.values()
        ):
            raise AlreadyExistsError(
                "RENTAL_ALREADY_EXISTS",
                RENTAL_MESSAGES["ux_rentals_driver_open"],
                {"constraint": "ux_rentals_driver_open"},
            )
        rental.id = uuid4()
        rental.reserved_at = utcnow()
        self._items[rental.id] = copy.deepcopy(rental)
        return rental

    def get_by_id(self, rental_id: UUID) -> Rental:
        if rental_id not in self._items:
            raise NotFoundError("RENTAL_NOT_FOUND", "Аренда не найдена")
        return copy.deepcopy(self._items[rental_id])

    def get_for_update(self, rental_id: UUID) -> Rental:
        return self.get_by_id(rental_id)

    def _all(self) -> list[Rental]:
        return [copy.deepcopy(r) for r in self._items.values()]

    def list(self, limit: int, offset: int) -> list[Rental]:
        limit, offset = normalize_page(limit, offset)
        return self._all()[offset : offset + limit]

    def update(self, rental: Rental) -> Rental:
        if rental.id not in self._items:
            raise NotFoundError("RENTAL_NOT_FOUND", "Аренда не найдена")
        self._items[rental.id] = copy.deepcopy(rental)
        return rental

    def delete(self, rental_id: UUID) -> None:
        if self._items.pop(rental_id, None) is None:
            raise NotFoundError("RENTAL_NOT_FOUND", "Аренда не найдена")


class FakeUnitOfWork(UnitOfWork):
    """Репозитории в памяти вместо транзакции PostgreSQL; фиксирует, как завершился блок."""

    def __init__(self) -> None:
        self.users = InMemoryUserRepository()
        self.locations = None  # сервису аренд не нужен
        self.vehicles = InMemoryVehicleRepository()
        self.rentals = InMemoryRentalRepository()
        self.committed = 0
        self.rolled_back = 0

    def __enter__(self) -> "FakeUnitOfWork":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.committed += 1
        else:
            self.rolled_back += 1
