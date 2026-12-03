"""Интерфейсы репозиториев — то, на что опирается слой сервисов.

Реализации для PostgreSQL лежат в app/repositories/postgres/, в тестах сервисов
подставляются реализации в памяти. Сервис не знает, какая из них ему передана.

Общие правила для всех реализаций:
- get_by_id / update / delete бросают NotFoundError, если записи нет;
- create заполняет у переданного объекта поля, которые назначает хранилище (id, created_at);
- list возвращает не больше limit записей (limit ограничен сверху MAX_LIMIT) в однозначном порядке.
"""

from abc import ABC, abstractmethod
from types import TracebackType
from uuid import UUID

from app.domain.location import Location
from app.domain.rental import Rental
from app.domain.user import User
from app.domain.vehicle import Vehicle, VehicleStatus

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def normalize_page(limit: int, offset: int) -> tuple[int, int]:
    """Клиент не может запросить всю таблицу: limit приводится к 1..MAX_LIMIT, offset >= 0."""
    if limit < 1:
        limit = DEFAULT_LIMIT
    return min(limit, MAX_LIMIT), max(offset, 0)


class UserRepository(ABC):
    @abstractmethod
    def create(self, user: User) -> User: ...

    @abstractmethod
    def get_by_id(self, user_id: UUID) -> User: ...

    @abstractmethod
    def get_by_email(self, email: str) -> User: ...

    @abstractmethod
    def list(self, limit: int, offset: int) -> list[User]: ...

    @abstractmethod
    def delete(self, user_id: UUID) -> None: ...


class LocationRepository(ABC):
    @abstractmethod
    def create(self, location: Location) -> Location: ...

    @abstractmethod
    def get_by_id(self, location_id: int) -> Location: ...

    @abstractmethod
    def list(self, limit: int, offset: int) -> list[Location]: ...

    @abstractmethod
    def delete(self, location_id: int) -> None: ...


class VehicleRepository(ABC):
    @abstractmethod
    def create(self, vehicle: Vehicle) -> Vehicle: ...

    @abstractmethod
    def get_by_id(self, vehicle_id: UUID) -> Vehicle: ...

    @abstractmethod
    def get_for_update(self, vehicle_id: UUID) -> Vehicle:
        """Читает автомобиль и блокирует его строку до конца текущей транзакции."""

    @abstractmethod
    def list(
        self,
        limit: int,
        offset: int,
        *,
        status: VehicleStatus | None = None,
        location_id: int | None = None,
    ) -> list[Vehicle]: ...

    @abstractmethod
    def count(
        self, *, status: VehicleStatus | None = None, location_id: int | None = None
    ) -> int: ...

    @abstractmethod
    def update(self, vehicle: Vehicle) -> Vehicle:
        """Сохраняет изменяемые поля: парковку, цвет, статус, пробег, топливо, координаты."""

    @abstractmethod
    def delete(self, vehicle_id: UUID) -> None: ...


class RentalRepository(ABC):
    @abstractmethod
    def create(self, rental: Rental) -> Rental: ...

    @abstractmethod
    def get_by_id(self, rental_id: UUID) -> Rental: ...

    @abstractmethod
    def get_for_update(self, rental_id: UUID) -> Rental:
        """Читает аренду и блокирует её строку до конца текущей транзакции."""

    @abstractmethod
    def list(self, limit: int, offset: int) -> list[Rental]: ...

    @abstractmethod
    def update(self, rental: Rental) -> Rental:
        """Сохраняет статус, время начала/окончания, показания и итоговую сумму."""

    @abstractmethod
    def delete(self, rental_id: UUID) -> None: ...


class UnitOfWork(ABC):
    """Несколько репозиториев в одной транзакции.

    with uow_factory() as uow:   # BEGIN
        ...                      # операции через uow.vehicles, uow.rentals и т. д.
                                 # COMMIT при выходе, ROLLBACK при исключении
    """

    users: UserRepository
    locations: LocationRepository
    vehicles: VehicleRepository
    rentals: RentalRepository

    @abstractmethod
    def __enter__(self) -> "UnitOfWork": ...

    @abstractmethod
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
