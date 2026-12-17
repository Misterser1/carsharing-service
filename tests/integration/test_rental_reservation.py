"""Дополнительное задание: бронирование в одной транзакции с SELECT ... FOR UPDATE."""

import threading
import time

import pytest

from app.domain.errors import AlreadyExistsError, ConflictError, DomainError
from app.domain.rental import RentalStatus
from app.domain.user import Actor
from app.domain.vehicle import VehicleStatus
from app.repositories.postgres import PostgresUnitOfWork
from app.services.rental_service import RentalService
from tests.integration.conftest import make_user, make_vehicle


@pytest.fixture
def service(pool) -> RentalService:
    return RentalService(lambda: PostgresUnitOfWork(pool))


def test_reserve_vehicle(service, users, vehicles, rentals, model_id, tariff_id):
    driver = users.create(make_user())
    vehicle = vehicles.create(make_vehicle(model_id))

    rental = service.reserve(driver_id=driver.id, vehicle_id=vehicle.id, tariff_id=tariff_id)

    assert rentals.get_by_id(rental.id).status == RentalStatus.RESERVED
    assert vehicles.get_by_id(vehicle.id).status == VehicleStatus.RESERVED


def test_reserved_vehicle_is_rejected(service, users, vehicles, model_id, tariff_id):
    """Пересекающееся бронирование: автомобиль уже занят — ConflictError."""
    first, second = users.create(make_user(1)), users.create(make_user(2))
    vehicle = vehicles.create(make_vehicle(model_id))
    service.reserve(driver_id=first.id, vehicle_id=vehicle.id, tariff_id=tariff_id)

    with pytest.raises(ConflictError) as exc:
        service.reserve(driver_id=second.id, vehicle_id=vehicle.id, tariff_id=tariff_id)

    assert exc.value.code == "VEHICLE_NOT_AVAILABLE"


def test_failed_reservation_is_rolled_back(service, users, vehicles, model_id, tariff_id):
    """Атомарность: если вставка аренды упала, статус автомобиля не меняется."""
    driver = users.create(make_user())
    car_a = vehicles.create(make_vehicle(model_id, 1))
    car_b = vehicles.create(make_vehicle(model_id, 2))
    service.reserve(driver_id=driver.id, vehicle_id=car_a.id, tariff_id=tariff_id)

    # у водителя уже есть незавершённая аренда — частичный уникальный индекс из ЛР5
    with pytest.raises(AlreadyExistsError, match="У водителя уже есть незавершённая аренда"):
        service.reserve(driver_id=driver.id, vehicle_id=car_b.id, tariff_id=tariff_id)

    assert vehicles.get_by_id(car_b.id).status == VehicleStatus.AVAILABLE


def test_second_reservation_waits_for_row_lock(pool, service, users, vehicles, model_id, tariff_id):
    """SELECT ... FOR UPDATE: пока транзакция A держит строку автомобиля, бронирование B ждёт,
    а после COMMIT видит уже занятый автомобиль. Порядок событий задан явно — без гонки."""
    first, second = users.create(make_user(1)), users.create(make_user(2))
    vehicle = vehicles.create(make_vehicle(model_id))
    locked = threading.Event()
    hold_seconds = 1.0

    class SlowUnitOfWork(PostgresUnitOfWork):
        """Транзакция A: после блокировки строки задерживается, прежде чем продолжить."""

        def __enter__(self):
            uow = super().__enter__()
            get_for_update = uow.vehicles.get_for_update

            def locking_then_waiting(vehicle_id):
                result = get_for_update(vehicle_id)
                locked.set()
                time.sleep(hold_seconds)
                return result

            uow.vehicles.get_for_update = locking_then_waiting
            return uow

    slow_service = RentalService(lambda: SlowUnitOfWork(pool))
    holder = threading.Thread(
        target=slow_service.reserve,
        kwargs={"driver_id": first.id, "vehicle_id": vehicle.id, "tariff_id": tariff_id},
    )
    holder.start()
    assert locked.wait(timeout=10)  # A заблокировал строку

    started = time.monotonic()
    with pytest.raises(ConflictError) as exc:
        service.reserve(driver_id=second.id, vehicle_id=vehicle.id, tariff_id=tariff_id)
    waited = time.monotonic() - started
    holder.join(timeout=10)

    assert waited >= hold_seconds * 0.8  # B ждал, пока A не завершит транзакцию
    assert exc.value.code == "VEHICLE_NOT_AVAILABLE"  # и увидел статус после COMMIT A


def test_concurrent_reservations_no_double_booking(
    service, users, vehicles, rentals, model_id, tariff_id
):
    """Два водителя бронируют одну машину одновременно: аренда создаётся ровно одна.

    Второго останавливает блокировка строки (ConflictError) или, как последний рубеж,
    частичный уникальный индекс ux_rentals_vehicle_open (AlreadyExistsError).
    """
    drivers = [users.create(make_user(n)) for n in (1, 2)]
    vehicle = vehicles.create(make_vehicle(model_id))
    start = threading.Barrier(len(drivers))
    results: list[object] = []

    def reserve(driver_id) -> None:
        start.wait()  # оба потока стартуют одновременно
        try:
            results.append(
                service.reserve(driver_id=driver_id, vehicle_id=vehicle.id, tariff_id=tariff_id)
            )
        except DomainError as exc:
            results.append(exc)

    threads = [threading.Thread(target=reserve, args=(d.id,)) for d in drivers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    errors = [r for r in results if isinstance(r, DomainError)]
    assert len(results) == 2
    assert len(errors) == 1
    assert isinstance(errors[0], ConflictError | AlreadyExistsError)
    assert len(rentals.list(10, 0)) == 1
    assert vehicles.get_by_id(vehicle.id).status == VehicleStatus.RESERVED


def test_cancel_reservation(service, users, vehicles, rentals, model_id, tariff_id):
    """Отмена в одной транзакции: бронь CANCELLED, автомобиль снова AVAILABLE; повтор — 409."""
    driver = users.create(make_user())
    vehicle = vehicles.create(make_vehicle(model_id))
    rental = service.reserve(driver_id=driver.id, vehicle_id=vehicle.id, tariff_id=tariff_id)

    owner = Actor(user_id=driver.id, role=driver.role)
    service.cancel(rental.id, owner)

    assert rentals.get_by_id(rental.id).status == RentalStatus.CANCELLED
    assert vehicles.get_by_id(vehicle.id).status == VehicleStatus.AVAILABLE
    with pytest.raises(ConflictError, match="RESERVED"):
        service.cancel(rental.id, owner)
