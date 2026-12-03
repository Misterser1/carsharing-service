# Лабораторная работа № 6

**Реализация слоя доступа к данным (паттерн Repository)**

| | |
|---|---|
| Дисциплина | «Разработка серверных приложений» |
| Вариант | 5 — Сервис аренды автомобилей (Carsharing / Rental API) |
| Студент | ___________________ |
| Группа | ___________ |
| Репозиторий | https://github.com/Misterser1/carsharing-service |

## 1. Цель работы

Освоить паттерн Repository для изоляции кода работы с базой данных от бизнес-логики; научиться реализовывать CRUD-операции с помощью параметризованных запросов, исключающих SQL-инъекции, корректно преобразовывать ошибки СУБД в ошибки предметной области и проверять слой доступа к данным интеграционными тестами.

## 2. Что сделано

Стек — Python: драйвер psycopg 3 и пул psycopg_pool из ЛР5, тесты — pytest.

| Требование | Где в проекте |
|---|---|
| Доменные модели и доменные ошибки в отдельном пакете | [app/domain/](../app/domain/): `User`, `Location`, `Vehicle`, `Rental`; [errors.py](../app/domain/errors.py): `NotFoundError`, `AlreadyExistsError`, `ConflictError`, `InvalidInputError` |
| Интерфейсы репозиториев отдельно от реализаций | [app/repositories/interfaces.py](../app/repositories/interfaces.py) |
| Реализации для PostgreSQL — 4 сущности | [app/repositories/postgres/](../app/repositories/postgres/): пользователи, парковки, автомобили, аренды |
| `Create` (`INSERT … RETURNING`), `GetByID`, `List(limit, offset)`, `Delete` | у всех четырёх |
| `Update` | автомобили |
| `GetByEmail` | пользователи |
| Только параметризованные запросы, явный список столбцов, однозначная сортировка, ограничение `limit` | все запросы; `limit` приводится к 1…100 |
| Проверка числа затронутых строк в `Update` / `Delete` | `rowcount == 0` → `NotFoundError` |
| Преобразование ошибок СУБД в доменные | [postgres/db.py](../app/repositories/postgres/db.py): по коду SQLSTATE |
| Репозитории создаются с пулом из ЛР5 и передаются в сервисы | [app/main.py](../app/main.py): `PostgresVehicleRepository(pool)` → `VehicleService` через `Depends` |
| Интеграционные тесты (≥ 5 сценариев) | [tests/integration/](../tests/integration/): 27 тестов на тестовой БД |
| Дополнительное задание: транзакционное бронирование с `SELECT … FOR UPDATE` | [app/services/rental_service.py](../app/services/rental_service.py), [unit_of_work.py](../app/repositories/postgres/unit_of_work.py) |

Названия ошибок по Python-соглашению (PEP 8) оканчиваются на `Error`: `NotFoundError` соответствует `ErrNotFound` из задания, `AlreadyExistsError` — `ErrAlreadyExists` и т. д.

Дополнительно добавлена миграция `000002_reference_data`: справочники классов автомобилей, опций и моделей. Без неё API не мог бы создать ни одного автомобиля: `vehicles.model_id` ссылается на модель.

### Структура

```
app/
├── domain/                       # доменные модели и ошибки — без зависимостей от БД и HTTP
│   ├── errors.py
│   ├── user.py, location.py, vehicle.py, rental.py
├── repositories/
│   ├── interfaces.py             # интерфейсы репозиториев и Unit of Work
│   └── postgres/
│       ├── db.py                 # DBTX (пул или транзакция), перевод ошибок СУБД
│       ├── users.py, locations.py, vehicles.py, rentals.py
│       └── unit_of_work.py       # несколько репозиториев в одной транзакции
├── services/
│   ├── vehicle_service.py        # получает VehicleRepository через конструктор
│   └── rental_service.py         # бронирование в одной транзакции
└── schemas/user.py               # модель ответа без хеша пароля
tests/
├── fakes.py                      # репозиторий в памяти для модульных тестов сервиса
└── integration/                  # тесты репозиториев на настоящей PostgreSQL
scripts/prepare_test_db.sh        # создаёт carsharing_test и применяет к ней миграции
```

### Доменные модели

Поля моделей соответствуют столбцам таблиц. Поля, которые назначает СУБД (`id`, `created_at`), до сохранения равны `None`, а `create` заполняет их значениями из `RETURNING`. Денежные суммы и координаты (`NUMERIC`) — `Decimal`, а не `float`.

Хеш пароля не попадает в JSON двумя способами. В доменной модели `User` поле объявлено `field(repr=False)` и не выводится в логи. В ответы API пользователь отдаётся через отдельную модель [UserResponse](../app/schemas/user.py), в которой поля `password_hash` нет совсем. Это проверяет тест `test_password_hash_is_not_serialized`.

## 3. Листинг интерфейсов репозиториев

`app/repositories/interfaces.py`:

```python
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
    def list(self, limit: int, offset: int) -> list[Rental]: ...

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
```

## 4. Листинг реализации репозитория

### Общий код: `app/repositories/postgres/db.py`

```python
"""Общий код репозиториев PostgreSQL: «исполнитель запросов» и перевод ошибок СУБД."""

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Protocol

import psycopg

from app.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    DomainError,
    InvalidInputError,
)


class DBTX(Protocol):
    """Источник соединения для репозитория: пул соединений или открытая транзакция.

    ConnectionPool подходит как есть: его connection() выдаёт соединение из пула,
    фиксирует транзакцию при выходе из блока и откатывает её при исключении.
    Tx выдаёт одно и то же соединение уже начатой транзакции — так несколько
    репозиториев работают в одной транзакции (см. PostgresUnitOfWork).
    """

    def connection(self) -> AbstractContextManager[psycopg.Connection]: ...


class Tx:
    """Открытая транзакция: фиксирует или откатывает её тот, кто её начал."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        yield self._conn


# SQLSTATE → доменная ошибка (Appendix A документации PostgreSQL)
_SQLSTATE_ERRORS: dict[str, tuple[type[DomainError], str, str]] = {
    "23505": (AlreadyExistsError, "ALREADY_EXISTS", "Запись с таким значением уже существует"),
    "23503": (ConflictError, "CONFLICT", "Нарушена связь с другой записью"),
    "23514": (InvalidInputError, "INVALID_INPUT", "Значение не прошло проверку"),
    "23502": (InvalidInputError, "INVALID_INPUT", "Не заполнено обязательное поле"),
    "22P02": (InvalidInputError, "INVALID_INPUT", "Неверный формат значения"),
    "22001": (InvalidInputError, "INVALID_INPUT", "Слишком длинное значение"),
    "22003": (InvalidInputError, "INVALID_INPUT", "Число вне допустимого диапазона"),
}


def map_error(exc: psycopg.Error, entity: str, messages: dict[str, str] | None = None) -> Exception:
    """Переводит ошибку драйвера в доменную; неизвестные ошибки возвращает как есть.

    entity — префикс кода ошибки (VEHICLE → VEHICLE_ALREADY_EXISTS),
    messages — понятные сообщения для известных ограничений схемы.
    """
    known = _SQLSTATE_ERRORS.get(exc.sqlstate or "")
    if known is None:
        return exc  # сеть, таймаут и прочее — останется 500, исходная ошибка сохраняется
    error_class, kind, default_message = known
    constraint = exc.diag.constraint_name
    message = (messages or {}).get(constraint or "", default_message)
    details = {"constraint": constraint} if constraint else {}
    return error_class(f"{entity}_{kind}", message, details)


@contextmanager
def translate_errors(entity: str, messages: dict[str, str] | None = None) -> Iterator[None]:
    """Блок, в котором ошибки psycopg превращаются в доменные (исходная — в __cause__)."""
    try:
        yield
    except psycopg.Error as exc:
        mapped = map_error(exc, entity, messages)
        if mapped is exc:
            raise
        raise mapped from exc
```

### Репозиторий автомобилей: `app/repositories/postgres/vehicles.py`

```python
from uuid import UUID

from psycopg.rows import class_row

from app.domain.errors import NotFoundError
from app.domain.vehicle import Vehicle, VehicleStatus
from app.repositories.interfaces import VehicleRepository, normalize_page
from app.repositories.postgres.db import DBTX, translate_errors

ENTITY = "VEHICLE"
MESSAGES = {
    "uq_vehicles_plate_number": "Автомобиль с таким госномером уже зарегистрирован",
    "uq_vehicles_vin": "Автомобиль с таким VIN уже зарегистрирован",
    "pk_vehicle_features": "Опция указана дважды",
    "vehicles_model_id_fkey": "Модель автомобиля не найдена",
    "vehicles_location_id_fkey": "Парковка не найдена",
    "vehicle_features_feature_id_fkey": "Опция оснащения не найдена",
    "rentals_vehicle_id_fkey": "По автомобилю есть аренды — его нельзя удалить, только списать",
    "ck_vehicles_plate_upper": "Госномер должен быть записан заглавными буквами",
    "ck_vehicles_year": "Год выпуска должен быть от 2000 до 2100",
    "ck_vehicles_odometer": "Пробег не может быть отрицательным",
    "ck_vehicles_fuel": "Уровень топлива должен быть от 0 до 100",
}

# Явный список столбцов вместо SELECT *; опции собираются из таблицы связи N:M.
# Запросы ниже склеиваются только из этих констант — значения всегда передаются параметрами.
SELECT_VEHICLE = """
    SELECT v.id, v.model_id, v.location_id, v.plate_number, v.vin, v.year, v.color,
           v.status, v.odometer_km, v.fuel_level_pct, v.latitude, v.longitude,
           v.created_at, v.updated_at,
           ARRAY(SELECT vf.feature_id FROM vehicle_features vf
                 WHERE vf.vehicle_id = v.id ORDER BY vf.feature_id) AS feature_ids
    FROM vehicles v
"""
# NULL в параметре фильтра означает «без фильтра»: текст запроса один на все случаи
FILTER = """
    WHERE (%(status)s::vehicle_status IS NULL OR v.status = %(status)s::vehicle_status)
      AND (%(location_id)s::int IS NULL OR v.location_id = %(location_id)s::int)
"""


class PostgresVehicleRepository(VehicleRepository):
    def __init__(self, db: DBTX) -> None:
        self._db = db

    def create(self, vehicle: Vehicle) -> Vehicle:
        insert_vehicle = """
            INSERT INTO vehicles (model_id, location_id, plate_number, vin, year, color,
                                  status, odometer_km, fuel_level_pct, latitude, longitude)
            VALUES (%(model_id)s, %(location_id)s, %(plate_number)s, %(vin)s, %(year)s,
                    %(color)s, %(status)s, %(odometer_km)s, %(fuel_level_pct)s,
                    %(latitude)s, %(longitude)s)
            RETURNING id, created_at, updated_at
        """
        insert_features = """
            INSERT INTO vehicle_features (vehicle_id, feature_id)
            SELECT %(vehicle_id)s, unnest(%(feature_ids)s::smallint[])
        """
        params = {
            "model_id": vehicle.model_id,
            "location_id": vehicle.location_id,
            "plate_number": vehicle.plate_number,
            "vin": vehicle.vin,
            "year": vehicle.year,
            "color": vehicle.color,
            "status": vehicle.status,
            "odometer_km": vehicle.odometer_km,
            "fuel_level_pct": vehicle.fuel_level_pct,
            "latitude": vehicle.latitude,
            "longitude": vehicle.longitude,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            # автомобиль и его опции сохраняются вместе или не сохраняются вовсе
            with conn.transaction():
                row = conn.execute(insert_vehicle, params).fetchone()
                vehicle.id, vehicle.created_at, vehicle.updated_at = row
                if vehicle.feature_ids:
                    conn.execute(
                        insert_features,
                        {"vehicle_id": vehicle.id, "feature_ids": vehicle.feature_ids},
                    )
        return vehicle

    def get_by_id(self, vehicle_id: UUID) -> Vehicle:
        return self._fetch_one(SELECT_VEHICLE + "WHERE v.id = %(id)s", vehicle_id)

    def get_for_update(self, vehicle_id: UUID) -> Vehicle:
        # FOR UPDATE OF v: строка автомобиля заблокирована до конца транзакции —
        # параллельная транзакция с тем же запросом будет ждать её COMMIT/ROLLBACK
        return self._fetch_one(SELECT_VEHICLE + "WHERE v.id = %(id)s FOR UPDATE OF v", vehicle_id)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        status: VehicleStatus | None = None,
        location_id: int | None = None,
    ) -> list[Vehicle]:
        limit, offset = normalize_page(limit, offset)
        # id в ORDER BY делает порядок однозначным при одинаковом created_at
        query = (
            SELECT_VEHICLE
            + FILTER
            + """
            ORDER BY v.created_at DESC, v.id
            LIMIT %(limit)s OFFSET %(offset)s
        """
        )
        params = {"status": status, "location_id": location_id, "limit": limit, "offset": offset}
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            return conn.cursor(row_factory=class_row(Vehicle)).execute(query, params).fetchall()

    def count(self, *, status: VehicleStatus | None = None, location_id: int | None = None) -> int:
        query = "SELECT count(*) FROM vehicles v" + FILTER
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            row = conn.execute(query, {"status": status, "location_id": location_id}).fetchone()
        return row[0]

    def update(self, vehicle: Vehicle) -> Vehicle:
        query = """
            UPDATE vehicles
            SET location_id = %(location_id)s, color = %(color)s, status = %(status)s,
                odometer_km = %(odometer_km)s, fuel_level_pct = %(fuel_level_pct)s,
                latitude = %(latitude)s, longitude = %(longitude)s, updated_at = now()
            WHERE id = %(id)s
            RETURNING updated_at
        """
        params = {
            "id": vehicle.id,
            "location_id": vehicle.location_id,
            "color": vehicle.color,
            "status": vehicle.status,
            "odometer_km": vehicle.odometer_km,
            "fuel_level_pct": vehicle.fuel_level_pct,
            "latitude": vehicle.latitude,
            "longitude": vehicle.longitude,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute(query, params)
            if cur.rowcount == 0:  # такого id нет — изменять нечего
                raise _not_found(vehicle.id)
            (vehicle.updated_at,) = cur.fetchone()
        return vehicle

    def delete(self, vehicle_id: UUID) -> None:
        # опции и журнал показаний удалятся каскадом, а если есть аренды — RESTRICT, ConflictError
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute("DELETE FROM vehicles WHERE id = %(id)s", {"id": vehicle_id})
            if cur.rowcount == 0:
                raise _not_found(vehicle_id)

    def _fetch_one(self, query: str, vehicle_id: UUID) -> Vehicle:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Vehicle))
            vehicle = cur.execute(query, {"id": vehicle_id}).fetchone()
        if vehicle is None:
            raise _not_found(vehicle_id)
        return vehicle


def _not_found(vehicle_id: UUID | None) -> NotFoundError:
    return NotFoundError(
        f"{ENTITY}_NOT_FOUND", "Автомобиль не найден", {"vehicle_id": str(vehicle_id)}
    )
```

## 5. Соответствие ошибок СУБД, доменных ошибок и HTTP-статусов

Репозиторий переводит ошибку СУБД в доменную по коду SQLSTATE и подставляет понятное сообщение по имени нарушенного ограничения. В HTTP-статус доменную ошибку переводит только API-слой ([app/api/errors.py](../app/api/errors.py)).

| Ситуация | Признак в PostgreSQL / psycopg | Доменная ошибка | HTTP | Пример в системе |
|---|---|---|---|---|
| Запись не найдена | `fetchone()` вернул `None`; `rowcount == 0` в `UPDATE` / `DELETE` | `NotFoundError` | 404 | `GET /api/v1/vehicles/{id}` с несуществующим id → `VEHICLE_NOT_FOUND` |
| Нарушение уникальности | SQLSTATE `23505` unique_violation | `AlreadyExistsError` | 409 | тот же госномер → «Автомобиль с таким госномером уже зарегистрирован»; вторая открытая аренда водителя (`ux_rentals_driver_open`) |
| Нарушение внешнего ключа | `23503` foreign_key_violation | `ConflictError` | 409 | несуществующая модель → «Модель автомобиля не найдена»; удаление автомобиля с арендами (RESTRICT) |
| Нарушение `CHECK`, неверный формат | `23514` check_violation, `22P02` invalid_text_representation, `23502`, `22001`, `22003` | `InvalidInputError` | 400 | уровень топлива 150 % → «Уровень топлива должен быть от 0 до 100»; id `abc` вместо UUID |
| Бизнес-правило сервиса | — | `ConflictError` | 409 | бронь занятого автомобиля → `VEHICLE_NOT_AVAILABLE` |
| Прочие ошибки (сеть, таймаут) | любые другие | исходное исключение сохраняется | 500 | — |

Проверка через API (Docker Compose, рабочая БД):

```
$ curl -X POST .../vehicles   # Kia Rio (model_id=2), опции 1 и 2
201 {"id": "3e938d32-1ecc-4256-bb5e-76392d77ab56", "plate_number": "A777AA77", "model_id": 2, "status": "AVAILABLE", "feature_ids": [1, 2], "created_at": "2026-12-03T09:25:18.198054Z"}

$ curl -X POST ...   # тот же госномер
409 {"code": "VEHICLE_ALREADY_EXISTS", "message": "Автомобиль с таким госномером уже зарегистрирован"}

$ curl -X POST ...   # несуществующая модель
409 {"code": "VEHICLE_CONFLICT", "message": "Модель автомобиля не найдена"}

$ curl .../vehicles/<id>
200 {"id": "3e938d32-1ecc-4256-bb5e-76392d77ab56", "plate_number": "A777AA77", "model_id": 2, "status": "AVAILABLE", "feature_ids": [1, 2], "created_at": "2026-12-03T09:25:18.198054Z"}

$ curl -X PATCH .../vehicles/<id>   # {"status":"MAINTENANCE"}
200 {"id": "3e938d32-1ecc-4256-bb5e-76392d77ab56", "plate_number": "A777AA77", "model_id": 2, "status": "MAINTENANCE", "feature_ids": [1, 2], "created_at": "2026-12-03T09:25:18.198054Z"}

$ curl .../vehicles?status=MAINTENANCE
{"total": 1, "plates": ["A777AA77"]}

$ curl .../vehicles/<несуществующий id>
404 {"code": "VEHICLE_NOT_FOUND", "message": "Автомобиль не найден"}
```

После перезапуска контейнера приложения автомобиль на месте: данные теперь хранятся в PostgreSQL, а не в памяти процесса, как в ЛР3–ЛР5.

```
$ docker compose restart app
 Container carsharing-app-1  Restarting
 Container carsharing-app-1  Started

$ curl .../vehicles/<id>   # после перезапуска приложения
200 {"id": "3e938d32-1ecc-4256-bb5e-76392d77ab56", "plate_number": "A777AA77", "status": "MAINTENANCE"}
```

## 6. Интеграционные тесты

Тесты работают на отдельной базе `carsharing_test` в том же контейнере PostgreSQL. Перед каждым тестом рабочие таблицы очищаются; справочники из миграции `000002` остаются. Фикстура отказывается работать, если имя базы не заканчивается на `_test`, чтобы случайно не очистить рабочую базу.

```bash
bash scripts/prepare_test_db.sh        # создаёт carsharing_test и применяет миграции
export TEST_DATABASE_URL=...           # строка из вывода скрипта
pytest tests/integration -v
```

Обязательные сценарии задания и тесты, которые их проверяют:

| Сценарий из задания | Тест |
|---|---|
| Создание и чтение; id и дату создания заполняет СУБД | `test_create_and_get_user` |
| Чтение несуществующей записи → `ErrNotFound` | `test_get_missing_is_not_found[users/vehicles/rentals]`, `test_missing_location_is_not_found` |
| Повторное создание с тем же уникальным значением → `ErrAlreadyExists` | `test_duplicate_email_already_exists`, `test_duplicate_plate_already_exists` |
| Постраничная выборка возвращает не больше `limit` | `test_list_returns_at_most_limit_in_stable_order`, `test_list_limit_is_capped` |
| Удаление и последующее чтение → `ErrNotFound` | `test_delete_then_get_is_not_found` |
| SQL-инъекция в `GetByEmail` → `ErrNotFound`, данные не раскрыты | `test_sql_injection_in_get_by_email` |

Сверх обязательных проверяются остальные ошибки СУБД (`22P02`, `23514`, `23503`), правила `ON DELETE` из ЛР5, `Update` и проверка числа затронутых строк, связь N:M автомобиль ↔ опции в одной транзакции, фильтры и отсутствие хеша пароля в JSON.

Результат (`pytest tests/integration -v`):

```
tests/integration/test_rental_reservation.py::test_reserve_vehicle PASSED
tests/integration/test_rental_reservation.py::test_reserved_vehicle_is_rejected PASSED
tests/integration/test_rental_reservation.py::test_failed_reservation_is_rolled_back PASSED
tests/integration/test_rental_reservation.py::test_second_reservation_waits_for_row_lock PASSED
tests/integration/test_rental_reservation.py::test_concurrent_reservations_no_double_booking PASSED
tests/integration/test_repositories.py::test_create_and_get_user PASSED
tests/integration/test_repositories.py::test_get_missing_is_not_found[users] PASSED
tests/integration/test_repositories.py::test_get_missing_is_not_found[vehicles] PASSED
tests/integration/test_repositories.py::test_get_missing_is_not_found[rentals] PASSED
tests/integration/test_repositories.py::test_missing_location_is_not_found PASSED
tests/integration/test_repositories.py::test_duplicate_email_already_exists PASSED
tests/integration/test_repositories.py::test_duplicate_plate_already_exists PASSED
tests/integration/test_repositories.py::test_list_returns_at_most_limit_in_stable_order PASSED
tests/integration/test_repositories.py::test_list_limit_is_capped PASSED
tests/integration/test_repositories.py::test_delete_then_get_is_not_found PASSED
tests/integration/test_repositories.py::test_sql_injection_in_get_by_email PASSED
tests/integration/test_repositories.py::test_malformed_uuid_is_invalid_input PASSED
tests/integration/test_repositories.py::test_check_violation_is_invalid_input PASSED
tests/integration/test_repositories.py::test_foreign_key_violation_is_conflict PASSED
tests/integration/test_repositories.py::test_delete_vehicle_with_rental_is_conflict PASSED
tests/integration/test_repositories.py::test_update_vehicle PASSED
tests/integration/test_repositories.py::test_update_missing_vehicle_is_not_found PASSED
tests/integration/test_repositories.py::test_vehicle_features_are_saved PASSED
tests/integration/test_repositories.py::test_unknown_feature_rolls_back_vehicle PASSED
tests/integration/test_repositories.py::test_list_filters PASSED
tests/integration/test_repositories.py::test_delete_location_keeps_vehicle PASSED
tests/integration/test_repositories.py::test_password_hash_is_not_serialized PASSED
======================== 27 passed, 1 warning in 9.93s =========================
```

Весь набор тестов проекта: `67 passed, 1 warning in 11.16s` (модульные тесты сервиса и API работают без БД на репозитории в памяти, интеграционные — на PostgreSQL).

## 7. Дополнительное задание: бронирование в одной транзакции

Бронирование автомобиля ([RentalService.reserve](../app/services/rental_service.py)) выполняется через Unit of Work — одну транзакцию, общую для нескольких репозиториев:

1. `SELECT … FROM vehicles … FOR UPDATE OF v` — строка автомобиля блокируется до конца транзакции;
2. проверка, что автомобиль `AVAILABLE`, иначе `ConflictError("VEHICLE_NOT_AVAILABLE")`;
3. `INSERT` аренды в статусе `RESERVED`;
4. `UPDATE` статуса автомобиля на `RESERVED`;
5. `COMMIT`; при любой ошибке — `ROLLBACK` всех шагов.

Защита от двойного бронирования двухуровневая, как спроектировано в ЛР1: блокировка строки в приложении и частичный уникальный индекс `ux_rentals_vehicle_open` в СУБД («не больше одной открытой аренды на автомобиль»), который сработает, даже если в коде будет ошибка.

Тесты:

- `test_reserve_vehicle` — бронирование создаёт аренду и меняет статус автомобиля;
- `test_reserved_vehicle_is_rejected` — пересекающееся бронирование занятого автомобиля отклоняется;
- `test_failed_reservation_is_rolled_back` — атомарность: если вставка аренды упала (у водителя уже есть открытая аренда), статус второго автомобиля не меняется;
- `test_second_reservation_waits_for_row_lock` — транзакция A блокирует строку и держит её 1 с; бронирование B **ждёт** окончания A и получает «автомобиль недоступен». Порядок событий задан явно, без гонки. Контрольный эксперимент: если заменить `get_for_update` обычным чтением без `FOR UPDATE`, этот тест падает (`DID NOT RAISE ConflictError`) — значит, он действительно проверяет блокировку;
- `test_concurrent_reservations_no_double_booking` — два потока бронируют одну машину одновременно; аренда создаётся ровно одна.

## 8. Ответы на контрольные вопросы

### 8.1 Что такое паттерн Repository? Чем он отличается от выполнения SQL-запросов непосредственно в HTTP-обработчиках?

Репозиторий — посредник между предметной областью и хранилищем. Для бизнес-логики он выглядит как коллекция объектов: «добавить», «найти по id», «найти по email», «получить страницу», «удалить». Как именно хранятся данные — SQL, ORM, внешний API или память — скрыто внутри реализации.

Если писать SQL прямо в обработчиках:

- **один и тот же запрос дублируется** в нескольких обработчиках, и исправлять его приходится везде;
- **обработчик знает всё сразу**: HTTP, бизнес-правила, SQL и ошибки драйвера, — его трудно читать и менять;
- **нельзя протестировать логику без БД**: каждый тест требует поднятой PostgreSQL;
- **сложно проверить безопасность**: запросы разбросаны по проекту, а не собраны в одном месте.

В проекте все запросы к автомобилям — в `PostgresVehicleRepository`, обработчик вызывает сервис, сервис — методы интерфейса `VehicleRepository`. Близкий паттерн DAO обычно отражает одну таблицу, а репозиторий оперирует объектами предметной области: например, `create` автомобиля сохраняет и строку в `vehicles`, и связи в `vehicle_features`.

### 8.2 Что такое SQL-инъекция? Почему параметризованные запросы защищают от неё? Какие части запроса нельзя параметризовать и как обеспечить их безопасность?

SQL-инъекция — уязвимость, при которой данные пользователя, вклеенные в текст SQL-запроса, СУБД выполняет как часть команды. Например, если собрать `"... WHERE email = '" + email + "'"`, то ввод `' OR '1'='1` превратит условие в «всегда истина», и запрос вернёт всех пользователей.

В параметризованном запросе текст SQL и значения передаются в СУБД **раздельно**: в psycopg — `conn.execute("... WHERE email = %(email)s", {"email": email})`. Запрос разбирается до подстановки значений, поэтому любое значение — даже с кавычками и словами SQL — остаётся просто строкой для сравнения. Тест `test_sql_injection_in_get_by_email` передаёт `' OR '1'='1` и `x'; DROP TABLE users; --` и получает `NotFoundError`, а таблица остаётся целой. Важно: `%s` в psycopg — не форматирование строк Python; подстановка через `%` или f-строку снова создаёт уязвимость.

Параметризовать можно только **значения**. Имена таблиц и столбцов, направление сортировки (`ASC`/`DESC`), ключевые слова параметрами быть не могут. Если, например, поле сортировки приходит от клиента, его сверяют с **белым списком** допустимых значений и подставляют значение из списка, а не ввод клиента; в psycopg для имён есть `psycopg.sql.Identifier`, который правильно экранирует идентификатор. В проекте в текст запросов подставляются только константы (список столбцов, условие фильтра) — значения фильтров, `limit` и `offset` всегда идут параметрами.

### 8.3 Зачем репозиторий преобразует специфичные ошибки драйвера (`pgx.ErrNoRows`, SQLSTATE 23505, `psycopg.errors.UniqueViolation`) в доменные ошибки (`ErrNotFound`, `ErrAlreadyExists`)? Какой слой преобразует доменную ошибку в HTTP-статус?

Чтобы выше репозитория никто не зависел от драйвера и СУБД. Если сервис или обработчик ловит `psycopg.errors.UniqueViolation`, то смена драйвера (psycopg → asyncpg) или хранилища потребует переписать бизнес-логику и обработчики. Доменные ошибки описывают смысл — «не найдено», «уже существует», «нарушена связь», «неверные данные» — одинаково для любого хранилища. Поэтому, например, репозиторий в памяти из модульных тестов бросает тот же `AlreadyExistsError`, что и PostgreSQL-репозиторий, и сервис не видит разницы.

Заодно репозиторий превращает технические детали в понятные сообщения: по имени ограничения `uq_vehicles_plate_number` — «Автомобиль с таким госномером уже зарегистрирован». Без преобразования клиент получил бы `500 Internal Server Error` там, где на самом деле `409` или `400`.

В HTTP-статус доменную ошибку переводит **слой API** (HTTP-обработчики) — в проекте это `app/api/errors.py` с таблицей `DOMAIN_STATUS`. Репозиторий и сервис о протоколе HTTP ничего не знают.

### 8.4 Чем различаются работа через «сырой» SQL, Query Builder (Squirrel, Knex, Kysely) и ORM (GORM, SQLAlchemy, Hibernate)? Каковы их достоинства и недостатки?

| Подход | Как выглядит | Достоинства | Недостатки |
|---|---|---|---|
| «Сырой» SQL через драйвер (psycopg, pgx, JDBC) | запрос пишется текстом, значения — параметрами | полный контроль над запросом, предсказуемая производительность, доступны все возможности СУБД (`FOR UPDATE`, частичные индексы, `RETURNING`) | много однотипного кода сопоставления столбцов и полей; ошибки в SQL видны только при выполнении |
| Query Builder (Squirrel, Knex, SQLAlchemy Core) | запрос собирается вызовами методов | удобно строить динамические запросы (фильтры), параметризация автоматически | ещё одна абстракция над SQL; сложные запросы читаются хуже |
| ORM (SQLAlchemy ORM, Django ORM, Hibernate, GORM) | работа с объектами, SQL генерируется | быстрая разработка CRUD, работа со связями, часто встроенные миграции | неочевидные запросы (проблема N+1 — по запросу на каждый связанный объект), сложнее оптимизировать и контролировать блокировки |

В проекте выбран «сырой» SQL через psycopg: запросов немного, нужен точный контроль (`FOR UPDATE`, `RETURNING`, частичные уникальные индексы), а однотипный код сопоставления сокращает `class_row` — строка результата сразу превращается в доменный объект. Требования к безопасности и обработке ошибок не зависят от подхода: параметризация и перевод ошибок нужны везде.

### 8.5 Что такое транзакция и что означают свойства ACID? Как передать транзакцию через слой репозиториев, если нужно выполнить несколько связанных операций?

Транзакция — группа операций, которая выполняется как единое целое. Свойства ACID:

- **Atomicity (атомарность)** — выполняются все операции или ни одна. При бронировании не бывает аренды без забронированного автомобиля;
- **Consistency (согласованность)** — БД переходит из одного корректного состояния в другое, все ограничения (`CHECK`, `UNIQUE`, FK) соблюдены;
- **Isolation (изолированность)** — параллельные транзакции не мешают друг другу; при необходимости строки блокируют (`SELECT … FOR UPDATE`);
- **Durability (долговечность)** — после `COMMIT` изменения не теряются даже при сбое сервера.

Границы транзакции задаёт бизнес-операция, то есть сервис, а SQL выполняют репозитории. Чтобы несколько репозиториев работали в одной транзакции, они получают не пул, а общий «исполнитель запросов». В проекте это протокол `DBTX` (по аналогии с заданием): его реализуют и пул соединений, и `Tx` — открытая транзакция на одном соединении. `PostgresUnitOfWork` берёт соединение из пула, открывает транзакцию и создаёт все репозитории с одним `Tx`:

```python
with self._uow_factory() as uow:                     # BEGIN
    vehicle = uow.vehicles.get_for_update(vehicle_id) # SELECT ... FOR UPDATE
    rental = uow.rentals.create(Rental(...))          # INSERT
    uow.vehicles.update(vehicle)                      # UPDATE
                                                      # COMMIT или ROLLBACK при исключении
```

Сервис зависит только от абстрактного `UnitOfWork`, поэтому его можно тестировать с подставной реализацией. Альтернативы — передача транзакции через контекст (`@Transactional` в Spring, сессия SQLAlchemy).

### 8.6 Почему постраничная выборка с `LIMIT/OFFSET` требует `ORDER BY` с уникальным столбцом? В чём недостаток `OFFSET` на больших таблицах?

Без `ORDER BY` СУБД не гарантирует порядок строк: он может меняться от запроса к запросу (после обновлений, при параллельном сканировании). Тогда при переходе между страницами записи повторяются или пропадают. Сортировки по неуникальному полю тоже мало: у нескольких записей может быть одинаковый `created_at` (например, вставленных в одной транзакции), и их взаимный порядок снова не определён. Поэтому к основному полю добавляют уникальный столбец: в проекте `ORDER BY created_at DESC, id`. Тест `test_list_returns_at_most_limit_in_stable_order` проверяет, что три страницы по 2 записи не пересекаются и вместе дают все 5 записей.

Недостаток `OFFSET`: СУБД всё равно читает и отбрасывает все пропускаемые строки, поэтому страница 10 000 читается намного дольше первой. Кроме того, если между запросами страниц добавились записи, страницы «съезжают». На больших таблицах применяют курсорную (keyset) пагинацию: клиент передаёт значения последней записи, и запрос начинается сразу с нужного места по индексу — `WHERE (created_at, id) < (%s, %s) ORDER BY created_at DESC, id DESC LIMIT %s`.

### 8.7 Как выделение интерфейса репозитория упрощает модульное тестирование слоя сервисов?

Сервис зависит от интерфейса `VehicleRepository`, а не от PostgreSQL. Значит, в тесте ему можно передать любую реализацию с тем же интерфейсом — подставную (fake, mock). В проекте модульные тесты сервиса ([tests/test_vehicle_service.py](../tests/test_vehicle_service.py)) и API используют `InMemoryVehicleRepository` из [tests/fakes.py](../tests/fakes.py): он хранит автомобили в словаре и бросает те же доменные ошибки, что и PostgreSQL-репозиторий.

Что это даёт:

- **скорость** — 39 модульных тестов выполняются меньше чем за секунду, без Docker и сети;
- **изоляция** — проверяются только правила сервиса (переходы статусов, пробег не уменьшается, нельзя списать авто в аренде), а не SQL;
- **любые ситуации легко воспроизвести** — например, автомобиль в статусе `RENTED`, который через API так просто не получить;
- **разделение ответственности тестов** — модульные тесты проверяют бизнес-логику, интеграционные — SQL и ошибки СУБД на настоящей базе.

## 9. Выводы

- Слой доступа к данным выделен в репозитории: сервисы работают с интерфейсами и доменными моделями, весь SQL собран в `app/repositories/postgres/`, а замена хранилища не затрагивает бизнес-логику — это показывает репозиторий в памяти в модульных тестах.
- Все запросы параметризованы и используют явный список столбцов; попытка SQL-инъекции через `get_by_email` возвращает «не найдено» и не раскрывает данные.
- Ошибки СУБД переводятся в доменные по коду SQLSTATE и имени ограничения: клиент получает `409 «Автомобиль с таким госномером уже зарегистрирован»` вместо `500`, а ограничения схемы из ЛР5 (`UNIQUE`, `CHECK`, FK с `RESTRICT`/`SET NULL`) стали частью поведения API.
- Бронирование выполняется в одной транзакции с блокировкой строки `SELECT … FOR UPDATE`; частичный уникальный индекс остаётся последним рубежом против двойного бронирования.
- 27 интеграционных тестов на отдельной тестовой базе подтверждают CRUD, пагинацию, обработку ошибок и транзакционное поведение.
