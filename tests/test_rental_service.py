"""Модульные тесты RentalService: заглушки репозиториев в памяти, без БД и веб-сервера.

Время передаётся в сервис как зависимость, поэтому правило «истёкшую бронь отменить нельзя»
проверяется при фиксированном времени, без ожидания и без реальных часов.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
)
from app.domain.rental import RentalStatus
from app.domain.user import Actor, User, UserRole, UserStatus
from app.domain.vehicle import Vehicle, VehicleStatus
from app.services.rental_service import RentalService
from tests.fakes import FakeUnitOfWork

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
TARIFF_ID = 1


class Clock:
    """Управляемые часы: тест сам решает, который сейчас час."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def clock() -> Clock:
    return Clock(NOW)


@pytest.fixture
def service(uow, clock) -> RentalService:
    return RentalService(lambda: uow, clock=clock)


def add_driver(uow, n=1, status=UserStatus.ACTIVE) -> User:
    return uow.users.create(
        User(
            email=f"d{n}@example.com",
            phone=f"+7{n}",
            password_hash="hash",
            full_name="Водитель",
            status=status,
        )
    )


def add_vehicle(uow, n=1, location_id=10, status=VehicleStatus.AVAILABLE) -> Vehicle:
    return uow.vehicles.create(
        Vehicle(
            model_id=1,
            plate_number=f"A{n:03d}AA777",
            vin=f"XW8ZZZ61ZJG{n:06d}",
            year=2023,
            color="белый",
            location_id=location_id,
            status=status,
        )
    )


def as_actor(user: User) -> Actor:
    return Actor(user_id=user.id, role=user.role)


def reserve(service, driver, vehicle, **overrides):
    params = {
        "driver_id": driver.id,
        "vehicle_id": vehicle.id,
        "tariff_id": TARIFF_ID,
        "start_location_id": vehicle.location_id,
    }
    return service.reserve(**{**params, **overrides})


# --- успешный сценарий ------------------------------------------------------------------


def test_reserve_success(service, uow):
    driver, vehicle = add_driver(uow), add_vehicle(uow)

    rental = reserve(service, driver, vehicle, reservation_minutes=15)

    assert rental.status == RentalStatus.RESERVED
    assert rental.reservation_expires_at == NOW + timedelta(minutes=15)  # время — из clock
    assert uow.vehicles.get_by_id(vehicle.id).status == VehicleStatus.RESERVED
    assert uow.committed == 1


# --- нарушения бизнес-правил ---------------------------------------------------------------


def test_reserve_busy_vehicle_is_conflict(service, uow):
    """R4: занятый автомобиль — ConflictError, аренда не создаётся."""
    driver = add_driver(uow)
    vehicle = add_vehicle(uow, status=VehicleStatus.MAINTENANCE)

    with pytest.raises(ConflictError) as exc:
        reserve(service, driver, vehicle)

    assert exc.value.code == "VEHICLE_NOT_AVAILABLE"
    assert uow.rentals.list(10, 0) == []
    assert uow.rolled_back == 1


def test_reserve_at_wrong_location_is_invalid_input(service, uow):
    """R5: автомобиль на другой парковке — InvalidInputError (400)."""
    driver, vehicle = add_driver(uow), add_vehicle(uow, location_id=10)

    with pytest.raises(InvalidInputError) as exc:
        reserve(service, driver, vehicle, start_location_id=99)

    assert exc.value.code == "VEHICLE_NOT_AT_LOCATION"
    assert uow.vehicles.get_by_id(vehicle.id).status == VehicleStatus.AVAILABLE


def test_reserve_by_unknown_driver_is_not_found(service, uow):
    """R1: бронировать может только существующий водитель."""
    vehicle = add_vehicle(uow)
    ghost = User(email="x@example.com", phone="+70", password_hash="h", full_name="?")
    ghost.id = vehicle.id  # заведомо несуществующий id пользователя

    with pytest.raises(NotFoundError):
        reserve(service, ghost, vehicle)


def test_blocked_driver_is_conflict(service, uow):
    """R2: заблокированный водитель не может бронировать."""
    driver = add_driver(uow, status=UserStatus.BLOCKED)

    with pytest.raises(ConflictError) as exc:
        reserve(service, driver, add_vehicle(uow))

    assert exc.value.code == "DRIVER_BLOCKED"


def test_second_open_rental_of_driver_is_rejected(service, uow):
    """R6: у водителя уже есть незавершённая аренда."""
    driver = add_driver(uow)
    reserve(service, driver, add_vehicle(uow, 1))

    with pytest.raises(AlreadyExistsError):
        reserve(service, driver, add_vehicle(uow, 2))


# --- операция изменения состояния: отмена ------------------------------------------------


def test_cancel_frees_vehicle_and_repeat_is_conflict(service, uow):
    """R7: отмена переводит бронь в CANCELLED и освобождает автомобиль; повтор — 409."""
    driver, vehicle = add_driver(uow), add_vehicle(uow)
    rental = reserve(service, driver, vehicle)

    cancelled = service.cancel(rental.id, as_actor(driver))

    assert cancelled.status == RentalStatus.CANCELLED
    assert uow.vehicles.get_by_id(vehicle.id).status == VehicleStatus.AVAILABLE
    with pytest.raises(ConflictError) as exc:
        service.cancel(rental.id, as_actor(driver))
    assert exc.value.code == "RENTAL_NOT_CANCELLABLE"


def test_cancel_after_expiry_is_conflict(service, uow, clock):
    """R8: правило зависит от времени — часы переводятся, а не ждут 20 минут."""
    driver, vehicle = add_driver(uow), add_vehicle(uow)
    rental = reserve(service, driver, vehicle, reservation_minutes=20)

    clock.now = NOW + timedelta(minutes=21)

    with pytest.raises(ConflictError) as exc:
        service.cancel(rental.id, as_actor(driver))
    assert exc.value.code == "RESERVATION_EXPIRED"
    assert uow.rentals.get_by_id(rental.id).status == RentalStatus.RESERVED  # ничего не изменилось


# --- ЛР9: владение ресурсом (R9) -------------------------------------------------------------


def test_other_driver_cannot_see_or_cancel_rental(service, uow):
    """Чужая аренда: ForbiddenError (403), бронь не меняется."""
    owner, stranger = add_driver(uow, 1), add_driver(uow, 2)
    rental = reserve(service, owner, add_vehicle(uow))

    with pytest.raises(ForbiddenError):
        service.get(rental.id, as_actor(stranger))
    with pytest.raises(ForbiddenError) as exc:
        service.cancel(rental.id, as_actor(stranger))

    assert exc.value.code == "RENTAL_FORBIDDEN"
    assert uow.rentals.get_by_id(rental.id).status == RentalStatus.RESERVED


@pytest.mark.parametrize("role", [UserRole.OPERATOR, UserRole.ADMIN])
def test_staff_can_cancel_any_rental(service, uow, role):
    rental = reserve(service, add_driver(uow), add_vehicle(uow))
    staff = Actor(user_id=uuid4(), role=role)

    assert service.get(rental.id, staff).id == rental.id
    assert service.cancel(rental.id, staff).status == RentalStatus.CANCELLED
