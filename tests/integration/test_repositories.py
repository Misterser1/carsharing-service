"""Интеграционные тесты репозиториев: CRUD, ошибки СУБД, пагинация, SQL-инъекция.

Запуск: TEST_DATABASE_URL=... pytest tests/integration -v
"""

from uuid import uuid4

import pytest

from app.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
)
from app.domain.rental import Rental
from app.domain.vehicle import VehicleStatus, utcnow
from app.schemas.user import UserResponse
from tests.integration.conftest import make_location, make_user, make_vehicle

# --- обязательные сценарии из задания ------------------------------------------------


def test_create_and_get_user(users):
    """Создание и чтение: id и дату создания заполняет СУБД."""
    user = make_user()
    assert user.id is None and user.created_at is None

    created = users.create(user)

    assert created.id is not None
    assert created.created_at is not None
    got = users.get_by_id(created.id)
    assert got.email == "driver1@example.com"
    assert got.password_hash == user.password_hash
    assert got.created_at == created.created_at


@pytest.mark.parametrize("repo_name", ["users", "vehicles", "rentals"])
def test_get_missing_is_not_found(request, repo_name):
    """Чтение несуществующей записи — NotFoundError (ErrNotFound)."""
    repo = request.getfixturevalue(repo_name)

    with pytest.raises(NotFoundError):
        repo.get_by_id(uuid4())


def test_missing_location_is_not_found(locations):
    with pytest.raises(NotFoundError, match="Парковка не найдена"):
        locations.get_by_id(999_999)


def test_duplicate_email_already_exists(users):
    """Повторное создание с тем же уникальным значением — AlreadyExistsError (23505)."""
    users.create(make_user(1))

    with pytest.raises(AlreadyExistsError) as exc:
        users.create(make_user(2, email="driver1@example.com"))

    assert exc.value.code == "USER_ALREADY_EXISTS"
    assert exc.value.details == {"constraint": "uq_users_email"}
    assert exc.value.message == "Пользователь с таким email уже зарегистрирован"


def test_duplicate_plate_already_exists(vehicles, model_id):
    vehicles.create(make_vehicle(model_id, 1))

    with pytest.raises(AlreadyExistsError, match="госномером"):
        vehicles.create(make_vehicle(model_id, 2, plate_number="A001AA777"))


def test_list_returns_at_most_limit_in_stable_order(vehicles, model_id):
    """Постраничная выборка: не больше limit записей, страницы не пересекаются."""
    created = {vehicles.create(make_vehicle(model_id, n)).id for n in range(1, 6)}

    pages = [vehicles.list(2, offset) for offset in (0, 2, 4)]

    assert [len(page) for page in pages] == [2, 2, 1]
    seen = [v.id for page in pages for v in page]
    assert len(seen) == len(set(seen)) == 5  # ни одна запись не повторилась
    assert set(seen) == created
    assert vehicles.list(2, 0) == pages[0]  # тот же запрос — тот же порядок


def test_list_limit_is_capped(users):
    for n in range(1, 4):
        users.create(make_user(n))

    assert len(users.list(1000, 0)) == 3  # limit=1000 урезан до 100, записей всего 3
    assert len(users.list(0, 0)) == 3  # некорректный limit заменён значением по умолчанию
    assert users.list(2, -5) == users.list(2, 0)  # отрицательный offset → 0


def test_delete_then_get_is_not_found(users):
    """Удаление и последующее чтение — NotFoundError."""
    user = users.create(make_user())

    users.delete(user.id)

    with pytest.raises(NotFoundError):
        users.get_by_id(user.id)
    with pytest.raises(NotFoundError):
        users.delete(user.id)  # 0 затронутых строк — тоже NotFoundError


def test_sql_injection_in_get_by_email(users):
    """Попытка SQL-инъекции — NotFoundError, данные не раскрываются."""
    users.create(make_user(1))
    users.create(make_user(2))

    for payload in ["' OR '1'='1", "' OR 1=1 --", "x'; DROP TABLE users; --"]:
        with pytest.raises(NotFoundError):
            users.get_by_email(payload)

    assert len(users.list(10, 0)) == 2  # таблица на месте, обе записи целы


# --- преобразование остальных ошибок СУБД ---------------------------------------------


def test_malformed_uuid_is_invalid_input(users):
    """22P02 invalid_text_representation — InvalidInputError (в API это 400, а не 500)."""
    with pytest.raises(InvalidInputError) as exc:
        users.get_by_id("abc")
    assert exc.value.code == "USER_INVALID_INPUT"


def test_check_violation_is_invalid_input(vehicles, model_id):
    """23514 check_violation — InvalidInputError с понятным сообщением."""
    with pytest.raises(InvalidInputError, match="Уровень топлива"):
        vehicles.create(make_vehicle(model_id, fuel_level_pct=150))


def test_foreign_key_violation_is_conflict(vehicles):
    """23503 foreign_key_violation — ConflictError: ссылка на несуществующую модель."""
    with pytest.raises(ConflictError) as exc:
        vehicles.create(make_vehicle(model_id=999_999))
    assert exc.value.message == "Модель автомобиля не найдена"


def test_delete_vehicle_with_rental_is_conflict(vehicles, users, rentals, model_id, tariff_id):
    """ON DELETE RESTRICT из ЛР5: автомобиль с историей аренд удалить нельзя."""
    vehicle = vehicles.create(make_vehicle(model_id))
    driver = users.create(make_user())
    rentals.create(
        Rental(
            driver_id=driver.id,
            vehicle_id=vehicle.id,
            tariff_id=tariff_id,
            reservation_expires_at=utcnow().replace(year=2100),
        )
    )

    with pytest.raises(ConflictError, match="есть аренды"):
        vehicles.delete(vehicle.id)
    assert vehicles.get_by_id(vehicle.id).id == vehicle.id  # автомобиль на месте


# --- Update, связи, конфиденциальные поля ----------------------------------------------


def test_update_vehicle(vehicles, model_id):
    vehicle = vehicles.create(make_vehicle(model_id))
    created_updated_at = vehicle.updated_at

    vehicle.status = VehicleStatus.MAINTENANCE
    vehicle.odometer_km = 1500
    vehicles.update(vehicle)

    got = vehicles.get_by_id(vehicle.id)
    assert got.status == VehicleStatus.MAINTENANCE
    assert got.odometer_km == 1500
    assert got.updated_at >= created_updated_at


def test_update_missing_vehicle_is_not_found(vehicles, model_id):
    ghost = make_vehicle(model_id)
    ghost.id = uuid4()

    with pytest.raises(NotFoundError):
        vehicles.update(ghost)  # rowcount == 0


def test_vehicle_features_are_saved(vehicles, model_id):
    vehicle = vehicles.create(make_vehicle(model_id, feature_ids=[2, 1]))

    assert vehicles.get_by_id(vehicle.id).feature_ids == [1, 2]


def test_unknown_feature_rolls_back_vehicle(vehicles, model_id):
    """Автомобиль и опции сохраняются в одной транзакции: ошибка в опциях отменяет всё."""
    with pytest.raises(ConflictError, match="Опция оснащения не найдена"):
        vehicles.create(make_vehicle(model_id, feature_ids=[999]))

    assert vehicles.count() == 0


def test_list_filters(vehicles, locations, model_id):
    parking = locations.create(make_location())
    vehicles.create(make_vehicle(model_id, 1, location_id=parking.id))
    vehicles.create(make_vehicle(model_id, 2, status=VehicleStatus.MAINTENANCE))

    assert vehicles.count() == 2
    assert vehicles.count(status=VehicleStatus.MAINTENANCE) == 1
    assert [v.plate_number for v in vehicles.list(10, 0, location_id=parking.id)] == ["A001AA777"]


def test_delete_location_keeps_vehicle(vehicles, locations, model_id):
    """ON DELETE SET NULL: парковку удалили, автомобиль остался без парковки."""
    parking = locations.create(make_location())
    vehicle = vehicles.create(make_vehicle(model_id, location_id=parking.id))

    locations.delete(parking.id)

    assert vehicles.get_by_id(vehicle.id).location_id is None


def test_password_hash_is_not_serialized(users):
    user = users.create(make_user())

    as_json = UserResponse.model_validate(user).model_dump_json()

    assert "password" not in as_json
    assert user.password_hash not in as_json
    assert user.password_hash not in repr(user)
