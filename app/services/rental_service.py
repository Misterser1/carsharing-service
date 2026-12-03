"""Бронирование автомобиля — операция из нескольких шагов в одной транзакции.

1. SELECT ... FOR UPDATE: строка автомобиля блокируется, параллельное бронирование
   того же автомобиля ждёт окончания этой транзакции;
2. проверка, что автомобиль свободен;
3. INSERT аренды в статусе RESERVED;
4. UPDATE статуса автомобиля на RESERVED.

Если любой шаг падает, транзакция откатывается целиком: не бывает аренды без
забронированного автомобиля или забронированного автомобиля без аренды.
"""

from collections.abc import Callable
from datetime import timedelta
from uuid import UUID

from app.domain.errors import ConflictError
from app.domain.rental import Rental
from app.domain.vehicle import VehicleStatus, utcnow
from app.repositories.interfaces import UnitOfWork

RESERVATION_TTL = timedelta(minutes=20)


class RentalService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory

    def reserve(self, *, driver_id: UUID, vehicle_id: UUID, tariff_id: int) -> Rental:
        with self._uow_factory() as uow:
            vehicle = uow.vehicles.get_for_update(vehicle_id)
            if vehicle.status != VehicleStatus.AVAILABLE:
                raise ConflictError(
                    "VEHICLE_NOT_AVAILABLE",
                    "Автомобиль недоступен для бронирования",
                    {"vehicle_id": str(vehicle_id), "status": vehicle.status},
                )

            rental = uow.rentals.create(
                Rental(
                    driver_id=driver_id,
                    vehicle_id=vehicle_id,
                    tariff_id=tariff_id,
                    start_location_id=vehicle.location_id,
                    reservation_expires_at=utcnow() + RESERVATION_TTL,
                )
            )

            vehicle.status = VehicleStatus.RESERVED
            uow.vehicles.update(vehicle)
            return rental
