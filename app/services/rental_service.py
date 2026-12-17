"""Бизнес-логика аренды: бронирование автомобиля и отмена брони.

Бизнес-правила (ошибка предметной области → код ответа выбирает API-слой):
  R1  водитель существует                                  NotFoundError      404
  R2  водитель не заблокирован                             ConflictError      409
  R3  автомобиль существует                                NotFoundError      404
  R4  автомобиль свободен (статус AVAILABLE)               ConflictError      409
  R5  автомобиль стоит на парковке, указанной в запросе    InvalidInputError  400
  R6  у водителя нет другой незавершённой аренды           AlreadyExistsError 409 (индекс в БД)
  R7  отменить можно только бронь в статусе RESERVED       ConflictError      409
  R8  истёкшую бронь отменить нельзя (по текущему времени) ConflictError      409
  R9  смотреть и отменять аренду может только её водитель  ForbiddenError     403
      или персонал (OPERATOR, ADMIN) — проверка владения ресурсом

Каждая операция — одна транзакция (UnitOfWork): строки блокируются SELECT ... FOR UPDATE,
при ошибке все изменения откатываются. Сервис не знает ни про HTTP, ни про SQL.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.errors import ConflictError, ForbiddenError, InvalidInputError
from app.domain.rental import Rental, RentalStatus
from app.domain.user import Actor, UserStatus
from app.domain.vehicle import VehicleStatus, utcnow
from app.repositories.interfaces import UnitOfWork

DEFAULT_RESERVATION_MINUTES = 20


class RentalService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        # источник времени передаётся извне: в тестах — фиксированное время
        self._uow_factory = uow_factory
        self._clock = clock

    def reserve(
        self,
        *,
        driver_id: UUID,
        vehicle_id: UUID,
        tariff_id: int,
        start_location_id: int | None = None,
        reservation_minutes: int = DEFAULT_RESERVATION_MINUTES,
    ) -> Rental:
        with self._uow_factory() as uow:
            driver = uow.users.get_by_id(driver_id)  # R1
            if driver.status == UserStatus.BLOCKED:  # R2
                raise ConflictError(
                    "DRIVER_BLOCKED", "Водитель заблокирован", {"driver_id": str(driver_id)}
                )

            # R3; FOR UPDATE — параллельное бронирование той же машины ждёт эту транзакцию
            vehicle = uow.vehicles.get_for_update(vehicle_id)
            if vehicle.status != VehicleStatus.AVAILABLE:  # R4
                raise ConflictError(
                    "VEHICLE_NOT_AVAILABLE",
                    "Автомобиль недоступен для бронирования",
                    {"vehicle_id": str(vehicle_id), "status": vehicle.status},
                )
            if start_location_id is not None and start_location_id != vehicle.location_id:  # R5
                raise InvalidInputError(
                    "VEHICLE_NOT_AT_LOCATION",
                    "Автомобиль находится на другой парковке",
                    {"requested": start_location_id, "actual": vehicle.location_id},
                )

            rental = uow.rentals.create(  # R6 проверяет уникальный индекс ux_rentals_driver_open
                Rental(
                    driver_id=driver_id,
                    vehicle_id=vehicle_id,
                    tariff_id=tariff_id,
                    start_location_id=vehicle.location_id,
                    reservation_expires_at=self._clock() + timedelta(minutes=reservation_minutes),
                )
            )
            vehicle.status = VehicleStatus.RESERVED
            uow.vehicles.update(vehicle)
            return rental

    def get(self, rental_id: UUID, actor: Actor) -> Rental:
        with self._uow_factory() as uow:
            rental = uow.rentals.get_by_id(rental_id)
            _check_access(rental, actor)  # R9
            return rental

    def cancel(self, rental_id: UUID, actor: Actor) -> Rental:
        with self._uow_factory() as uow:
            rental = uow.rentals.get_for_update(rental_id)
            _check_access(rental, actor)  # R9 — до любых изменений
            if rental.status != RentalStatus.RESERVED:  # R7
                raise ConflictError(
                    "RENTAL_NOT_CANCELLABLE",
                    f"Отменить можно только бронь в статусе RESERVED, сейчас — {rental.status}",
                    {"status": rental.status},
                )
            if self._clock() >= rental.reservation_expires_at:  # R8
                raise ConflictError(
                    "RESERVATION_EXPIRED",
                    "Срок брони истёк",
                    {"reservation_expires_at": rental.reservation_expires_at.isoformat()},
                )

            rental.status = RentalStatus.CANCELLED
            uow.rentals.update(rental)
            # автомобиль снова свободен — в той же транзакции, что и отмена брони
            vehicle = uow.vehicles.get_for_update(rental.vehicle_id)
            if vehicle.status == VehicleStatus.RESERVED:
                vehicle.status = VehicleStatus.AVAILABLE
                uow.vehicles.update(vehicle)
            return rental


def _check_access(rental: Rental, actor: Actor) -> None:
    # Роль проверяет API-слой, а владение — только сервис: нужна сама запись из БД
    if not actor.is_staff and rental.driver_id != actor.user_id:
        raise ForbiddenError(
            "RENTAL_FORBIDDEN",
            "Нет доступа к чужой аренде",
            {"rental_id": str(rental.id)},
        )
