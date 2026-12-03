# Лабораторная работа № 7

**Реализация слоя бизнес-логики (Service Layer) и CRUD-операций REST API**

| | |
|---|---|
| Дисциплина | «Разработка серверных приложений» |
| Вариант | 5 — Сервис аренды автомобилей (Carsharing / Rental API) |
| Студент | ___________________ |
| Группа | ___________ |
| Репозиторий | https://github.com/Misterser1/carsharing-service, тег `lab7` |

## 1. Цель работы

Научиться реализовывать слой бизнес-логики (сервисы), связывать его с HTTP-обработчиками и слоем доступа к данным и возвращать клиенту корректные коды состояния HTTP.

## 2. Что сделано

Первая сущность — **автомобиль** (полный CRUD), вторая, связанная с ней, — **аренда** (бронирование, чтение, отмена). Репозитории — из ЛР6, стек — Python 3.12, FastAPI, psycopg 3, PostgreSQL 16.

| Требование | Где в проекте |
|---|---|
| T1. Полный CRUD первой сущности: `POST`, `GET` по id, список с `limit`/`offset`, `PUT`, `DELETE` | [app/api/v1/vehicles.py](../app/api/v1/vehicles.py), [app/services/vehicle_service.py](../app/services/vehicle_service.py) |
| T2. Вторая сущность: создание, чтение по id, операция изменения состояния (отмена) | [app/api/v1/rentals.py](../app/api/v1/rentals.py) |
| T3. Не менее трёх бизнес-правил, в том числе зависящих от состояния системы и других сущностей | [app/services/rental_service.py](../app/services/rental_service.py): 8 правил R1–R8 |
| T4. Сервисы получают репозитории и источник времени извне; в обработчиках нет SQL и бизнес-правил; сервисы не обращаются к HTTP | конструктор `RentalService(uow_factory, clock)`; сборка в [app/main.py](../app/main.py) и [app/api/deps.py](../app/api/deps.py) |
| T5. Отдельные DTO запросов и ответов; конфиденциальные поля не попадают в ответы | [app/schemas/](../app/schemas/): `VehicleCreateRequest`, `VehicleReplaceRequest`, `VehicleResponse`, `RentalCreateRequest`, `RentalResponse`, `UserResponse` |
| T6. Ошибки предметной области → коды состояния в одном месте; `Location` при создании | [app/api/errors.py](../app/api/errors.py); `Location` у `POST /vehicles` и `POST /rentals` |
| T7. Не менее двух модульных тестов сервиса с заглушками репозиториев | [tests/test_rental_service.py](../tests/test_rental_service.py): 8 тестов, заглушки — [tests/fakes.py](../tests/fakes.py) |

Спецификация [openapi.yaml](../openapi.yaml) доработана в том же коммите: добавлены `PUT /api/v1/vehicles/{id}`, параметры списка `limit`/`offset`, заголовок `Location` в ответах 201 и поле `driver_id` в теле брони (пока нет аутентификации, водитель передаётся в запросе).

## 3. Бизнес-правила

| № | Правило | Ошибка предметной области | Код |
|---|---|---|---|
| R1 | Бронировать может только существующий водитель | `NotFoundError` (`USER_NOT_FOUND`) | 404 |
| R2 | Заблокированный водитель не может бронировать | `ConflictError` (`DRIVER_BLOCKED`) | 409 |
| R3 | Бронировать можно только существующий автомобиль | `NotFoundError` (`VEHICLE_NOT_FOUND`) | 404 |
| R4 | Автомобиль должен быть свободен — **зависит от состояния системы** | `ConflictError` (`VEHICLE_NOT_AVAILABLE`) | 409 |
| R5 | Автомобиль стоит на парковке, указанной в запросе — **зависит от другой сущности** | `InvalidInputError` (`VEHICLE_NOT_AT_LOCATION`) | 400 |
| R6 | У водителя не больше одной незавершённой аренды | `AlreadyExistsError` (`RENTAL_ALREADY_EXISTS`) | 409 |
| R7 | Отменить можно только бронь в статусе `RESERVED` (повторная отмена запрещена) | `ConflictError` (`RENTAL_NOT_CANCELLABLE`) | 409 |
| R8 | Истёкшую бронь отменить нельзя — **зависит от текущего времени** | `ConflictError` (`RESERVATION_EXPIRED`) | 409 |

Для автомобилей сервис проверяет допустимые переходы статусов, неубывание пробега и запрет списания автомобиля в аренде (`ConflictError`, 409); уникальность госномера и VIN — ограничения `UNIQUE` в БД (`AlreadyExistsError`, 409).

## 4. Перечень эндпоинтов

| Метод | Путь | Успешный код | Коды ошибок |
|---|---|---|---|
| POST | `/api/v1/vehicles` | 201 + `Location` | 400, 409 |
| GET | `/api/v1/vehicles?limit=&offset=` | 200 | 400 |
| GET | `/api/v1/vehicles/{id}` | 200 | 404 |
| PUT | `/api/v1/vehicles/{id}` | 200 | 400, 404, 409 |
| PATCH | `/api/v1/vehicles/{id}` | 200 | 400, 404, 409 |
| DELETE | `/api/v1/vehicles/{id}` (списание) | 204 | 404, 409 |
| POST | `/api/v1/rentals` | 201 + `Location` | 400, 404, 409 |
| GET | `/api/v1/rentals/{id}` | 200 | 404 |
| POST | `/api/v1/rentals/{id}/cancel` | 200 | 404, 409 |

## 5. Ключевые фрагменты кода

Сервис аренд ([app/services/rental_service.py](../app/services/rental_service.py)) получает фабрику транзакций (Unit of Work с репозиториями) и источник времени через конструктор. Каждая операция — одна транзакция: строки блокируются `SELECT … FOR UPDATE`, при ошибке изменения откатываются.

```python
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

    def get(self, rental_id: UUID) -> Rental:
        with self._uow_factory() as uow:
            return uow.rentals.get_by_id(rental_id)

    def cancel(self, rental_id: UUID) -> Rental:
        with self._uow_factory() as uow:
            rental = uow.rentals.get_for_update(rental_id)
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
```

Перевод ошибок предметной области в коды состояния — одно место в программе ([app/api/errors.py](../app/api/errors.py)):

```python
# Доменная ошибка → HTTP-статус: это решает API-слой, репозитории и сервисы про HTTP не знают
DOMAIN_STATUS: dict[type[DomainError], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    AlreadyExistsError: status.HTTP_409_CONFLICT,
    ConflictError: status.HTTP_409_CONFLICT,
    InvalidInputError: status.HTTP_400_BAD_REQUEST,
}
```

## 6. Тестирование

Модульные тесты сервисов работают на заглушках репозиториев в памяти и управляемых часах — без БД и веб-сервера. Правило R8 проверяется переводом часов вперёд, без ожидания 20 минут. Все тесты запускаются одной командой `pytest`.

```
$ pytest tests/test_rental_service.py -v
tests/test_rental_service.py::test_reserve_success PASSED
tests/test_rental_service.py::test_reserve_busy_vehicle_is_conflict PASSED
tests/test_rental_service.py::test_reserve_at_wrong_location_is_invalid_input PASSED
tests/test_rental_service.py::test_reserve_by_unknown_driver_is_not_found PASSED
tests/test_rental_service.py::test_blocked_driver_is_conflict PASSED
tests/test_rental_service.py::test_second_open_rental_of_driver_is_rejected PASSED
tests/test_rental_service.py::test_cancel_frees_vehicle_and_repeat_is_conflict PASSED
tests/test_rental_service.py::test_cancel_after_expiry_is_conflict PASSED
========================= 8 passed, 1 warning in 0.03s =========================
```

```
$ pytest
51 passed, 29 skipped, 1 warning in 1.10s
```

Пропущенные — интеграционные тесты репозиториев из ЛР6: они выполняются на тестовой БД при заданной переменной `TEST_DATABASE_URL` (тогда проходят все 80 тестов).

## 7. Приёмочные проверки

Приложение запущено командой `docker compose up --build -d`. Водитель, тариф и парковка созданы через `psql`: API для них появится в следующих работах. `API=http://localhost:8080/api/v1`.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | Создание ресурса первой сущности (`POST /vehicles`) | 201, заголовок `Location`, в теле — ресурс с `id` | 201 Created, `Location: /api/v1/vehicles/<id>`, в теле `id` |
| П2 | Список с `limit=2` | 200, не более двух элементов | 200 OK, элементов: 2 |
| П3 | Изменение (`PUT`) существующего ресурса | 200, в теле — изменённые данные | 200 OK, `color` = «серебристый», `status` = `MAINTENANCE` |
| П4 | Чтение ресурса с несуществующим `id` | 404 | 404 Not Found, `VEHICLE_NOT_FOUND` |
| П5 | Создание второй сущности (`POST /rentals`) | 201 | 201 Created, `Location: /api/v1/rentals/<id>` |
| П6 | Нарушение бизнес-правила: автомобиль на другой парковке (R5) | 400 | 400 Bad Request, `VEHICLE_NOT_AT_LOCATION` |
| П7 | Конфликт: бронь уже занятого автомобиля (R4) | 409 | 409 Conflict, `VEHICLE_NOT_AVAILABLE` |
| П8 | Отмена брони, затем повтор отмены (R7) | 200, затем 409 | 200 OK, затем 409 Conflict |
| П9 | Удаление (списание) автомобиля без связанных записей | 204, пустое тело | 204 No Content, тело пустое |

**П1. Создание автомобиля**

```
$ curl -i -X POST $API/vehicles -d '{"model_id":2,"location_id":3,"plate_number":"A100AA777","vin":"XW8ZZZ61ZJG700001","year":2023,"color":"белый","feature_ids":[1,2]}'
HTTP/1.1 201 Created
location: /api/v1/vehicles/1cd5170d-147e-4770-97d9-3815cac0f019
{"id": "1cd5170d-147e-4770-97d9-3815cac0f019", "model_id": 2, "location_id": 3, "plate_number": "A100AA777", "vin": "XW8ZZZ61ZJG700001", "year": 2023, "color": "белый", "feature_ids": [1, 2], "status": "AVAILABLE", "odometer_km": 0, "fuel_level_pct": 100, "latitude": null, "longitude": null, "created_at": "2026-12-03T09:43:18.050377Z", "updated_at": "2026-12-03T09:43:18.050377Z"}
```

**П2. Список с limit=2**

```
$ curl -i "$API/vehicles?limit=2"
HTTP/1.1 200 OK
{"items": [{"id": "6998c6f9-1cc6-4790-92b0-9fdf06b302e1", "model_id": 5, "location_id": 3, "plate_number": "B200BB777", "vin": "XW8ZZZ61ZJG700002", "year": 2024, "color": "чёрный", "feature_ids": [], "status": "AVAILABLE", "odometer_km": 0, "fuel_level_pct": 100, "latitude": null, "longitude": null, "created_at": "2026-12-03T09:43:18.148732Z", "updated_at": "2026-12-03T09:43:18.148732Z"}, {"id": "1cd5170d-147e-4770-97d9-3815cac0f019", "model_id": 2, "location_id": 3, "plate_number": "A100AA777", "vin": "XW8ZZZ61ZJG700001", "year": 2023, "color": "белый", "feature_ids": [1, 2], "status": "AVAILABLE", "odometer_km": 0, "fuel_level_pct": 100, "latitude": null, "longitude": null, "created_at": "2026-12-03T09:43:18.050377Z", "updated_at": "2026-12-03T09:43:18.050377Z"}], "page": 1, "page_size": 2, "total": 3}
```

**П3. Полное изменение (PUT)**

```
$ curl -i -X PUT $API/vehicles/1cd5170d-147e-4770-97d9-3815cac0f019 -d '{"location_id":3,"color":"серебристый","status":"MAINTENANCE","odometer_km":1500,"fuel_level_pct":75}'
HTTP/1.1 200 OK
{"id": "1cd5170d-147e-4770-97d9-3815cac0f019", "model_id": 2, "location_id": 3, "plate_number": "A100AA777", "vin": "XW8ZZZ61ZJG700001", "year": 2023, "color": "серебристый", "feature_ids": [1, 2], "status": "MAINTENANCE", "odometer_km": 1500, "fuel_level_pct": 75, "latitude": null, "longitude": null, "created_at": "2026-12-03T09:43:18.050377Z", "updated_at": "2026-12-03T09:43:18.311908Z"}
```

**П4. Несуществующий id**

```
$ curl -i $API/vehicles/00000000-0000-0000-0000-000000000000
HTTP/1.1 404 Not Found
{"code": "VEHICLE_NOT_FOUND", "message": "Автомобиль не найден", "details": {"vehicle_id": "00000000-0000-0000-0000-000000000000"}, "request_id": "c01ee2b2-8068-4481-a84f-2402bb56ac2b"}
```

**П5. Бронирование**

```
$ curl -i -X POST $API/rentals -d '{"driver_id":"4b48674e-5cef-4476-a8c3-b592c12fbd88","vehicle_id":"6998c6f9-1cc6-4790-92b0-9fdf06b302e1","tariff_id":1,"start_location_id":3}'
HTTP/1.1 201 Created
location: /api/v1/rentals/f85c6ed2-6ee2-4aa5-a648-87f2a12a16e4
{"id": "f85c6ed2-6ee2-4aa5-a648-87f2a12a16e4", "driver_id": "4b48674e-5cef-4476-a8c3-b592c12fbd88", "vehicle_id": "6998c6f9-1cc6-4790-92b0-9fdf06b302e1", "tariff_id": 1, "start_location_id": 3, "end_location_id": null, "status": "RESERVED", "reserved_at": "2026-12-03T09:43:29.715513Z", "reservation_expires_at": "2026-12-03T10:03:29.720917Z", "started_at": null, "ended_at": null, "start_odometer_km": null, "end_odometer_km": null, "start_fuel_pct": null, "end_fuel_pct": null, "total_amount": null}
```

**П6. Нарушение бизнес-правила**

```
$ curl -i -X POST $API/rentals -d '{"driver_id":"4b48674e-5cef-4476-a8c3-b592c12fbd88","vehicle_id":"6998c6f9-1cc6-4790-92b0-9fdf06b302e1","tariff_id":1,"start_location_id":999}'   # другая парковка
HTTP/1.1 400 Bad Request
{"code": "VEHICLE_NOT_AT_LOCATION", "message": "Автомобиль находится на другой парковке", "details": {"requested": 999, "actual": 3}, "request_id": "acb03ca0-a65e-41af-ada2-c4122f4124db"}
```

**П7. Конфликт**

```
$ curl -i -X POST $API/rentals -d '{"driver_id":"3fba6553-eca3-4be4-85d8-5ce247686ea8","vehicle_id":"6998c6f9-1cc6-4790-92b0-9fdf06b302e1","tariff_id":1,"start_location_id":3}'   # тот же автомобиль, другой водитель
HTTP/1.1 409 Conflict
{"code": "VEHICLE_NOT_AVAILABLE", "message": "Автомобиль недоступен для бронирования", "details": {"vehicle_id": "6998c6f9-1cc6-4790-92b0-9fdf06b302e1", "status": "RESERVED"}, "request_id": "a871895a-a7c1-4be6-80da-e2d6dc78e775"}
```

**П8. Отмена и повторная отмена**

```
$ curl -i -X POST $API/rentals/f85c6ed2-6ee2-4aa5-a648-87f2a12a16e4/cancel
HTTP/1.1 200 OK
{"id": "f85c6ed2-6ee2-4aa5-a648-87f2a12a16e4", "driver_id": "4b48674e-5cef-4476-a8c3-b592c12fbd88", "vehicle_id": "6998c6f9-1cc6-4790-92b0-9fdf06b302e1", "tariff_id": 1, "start_location_id": 3, "end_location_id": null, "status": "CANCELLED", "reserved_at": "2026-12-03T09:43:29.715513Z", "reservation_expires_at": "2026-12-03T10:03:29.720917Z", "started_at": null, "ended_at": null, "start_odometer_km": null, "end_odometer_km": null, "start_fuel_pct": null, "end_fuel_pct": null, "total_amount": null}
$ curl -i -X POST $API/rentals/f85c6ed2-6ee2-4aa5-a648-87f2a12a16e4/cancel   # повтор
HTTP/1.1 409 Conflict
{"code": "RENTAL_NOT_CANCELLABLE", "message": "Отменить можно только бронь в статусе RESERVED, сейчас — CANCELLED", "details": {"status": "CANCELLED"}, "request_id": "acad147c-f833-4c5d-b630-17b6fc6e64f3"}
```

**П9. Удаление**

```
$ curl -i -X DELETE $API/vehicles/1cd5170d-147e-4770-97d9-3815cac0f019
HTTP/1.1 204 No Content
(пустое тело)
```

## 8. Ответы на контрольные вопросы

### 8.1 Почему бизнес-логику не размещают в обработчиках HTTP?

Обработчик отвечает за транспорт: разобрать запрос в DTO, вызвать сервис, выбрать код ответа и сформировать JSON. Если положить туда правила («автомобиль должен быть свободен», «истёкшую бронь отменить нельзя»):

- **правила нельзя переиспользовать**: то же бронирование понадобится из фоновой задачи, консольной команды или очереди сообщений — логику придётся копировать;
- **правила трудно тестировать**: каждый тест требует поднять веб-сервер и слать HTTP-запросы;
- **обработчик знает всё сразу** — HTTP, правила, SQL — и его трудно читать и менять;
- **замена транспорта** (REST → gRPC) или формата JSON тянет за собой правку бизнес-логики.

В проекте обработчик `create_rental` занимает три строки: вызывает `service.reserve(...)`, ставит заголовок `Location` и возвращает DTO. Все восемь правил — в `RentalService`.

### 8.2 Что такое DTO и почему клиенту не отдают доменную модель напрямую?

DTO (Data Transfer Object) — структура, которая описывает формат JSON запроса или ответа. В проекте это Pydantic-модели: `RentalCreateRequest`, `RentalResponse`, `VehicleReplaceRequest` и т. д.

Доменную модель не отдают напрямую, потому что:

- **в ней бывают служебные и секретные поля**: у `User` есть `password_hash`, а в `UserResponse` его нет вообще — хеш не может утечь, даже если обработчик вернёт пользователя целиком;
- **контракт API должен быть стабильным**: он зафиксирован в OpenAPI. Переименование столбца или поля в БД не должно менять JSON для клиентов;
- **запрос и ответ отличаются**: клиент не присылает `id`, `status`, `created_at` — их назначает сервер. Отдельный DTO запроса (`extra="forbid"`) не даст клиенту подсунуть лишние поля;
- **DTO валидирует вход**: например, `reservation_minutes` от 1 до 60, `PUT` без обязательного поля — сразу `400`, до вызова сервиса.

### 8.3 Как внедрение зависимостей упрощает модульное тестирование сервиса?

Сервис не создаёт репозитории и часы сам, а получает их через конструктор: `RentalService(uow_factory, clock)`. В приложении передаются настоящие репозитории PostgreSQL и `utcnow`, а в тесте — заглушки:

```python
service = RentalService(lambda: FakeUnitOfWork(), clock=Clock(NOW))
```

Поэтому:

- тесты **не требуют БД и сети** и выполняются за сотые доли секунды (8 тестов сервиса аренд — 0,03 с);
- можно **воспроизвести любую ситуацию** — заблокированного водителя, автомобиль на обслуживании, истёкшую бронь — без подготовки данных в настоящей базе;
- проверяется **только бизнес-логика**: если тест упал, ошибка в сервисе, а не в SQL или сети;
- заглушка позволяет проверить и **побочные эффекты**: например, что при нарушении правила транзакция откатилась (`uow.rolled_back == 1`) и аренда не создана.

### 8.4 Почему сервис возвращает ошибки предметной области, а не коды состояния HTTP?

Сервис не должен знать, через что его вызвали. Ошибка «автомобиль недоступен» имеет смысл и в HTTP, и в фоновой задаче, и в консольной команде, а «409 Conflict» — только в HTTP. Если сервис будет возвращать коды HTTP:

- его нельзя будет вызывать из не-HTTP кода без «перевода обратно»;
- при смене транспорта (gRPC использует свои коды) придётся переписывать бизнес-логику;
- решение «какой код вернуть» размажется по всем сервисам, и одна и та же ситуация в разных местах получит разные коды.

Поэтому сервис бросает `ConflictError`, `NotFoundError`, `InvalidInputError`, `AlreadyExistsError`, а таблица соответствия «ошибка → код» существует в **одном месте** — `DOMAIN_STATUS` в `app/api/errors.py`. Там же формируется единый JSON ошибки (`code`, `message`, `details`, `request_id`).

### 8.5 Какие коды состояния возвращаются при создании, чтении, удалении ресурса и при конфликте? Зачем нужен заголовок `Location`?

| Ситуация | Код |
|---|---|
| Ресурс создан (`POST`) | `201 Created` + заголовок `Location` |
| Успешное чтение или изменение (`GET`, `PUT`, `PATCH`, операция `cancel`) | `200 OK` |
| Успешное удаление (`DELETE`) | `204 No Content`, тело пустое |
| Неверные данные, нарушено бизнес-правило о входных данных | `400 Bad Request` |
| Ресурс не найден | `404 Not Found` |
| Дубликат, ресурс занят, недопустимое состояние | `409 Conflict` |
| Непредвиденная ошибка | `500 Internal Server Error` |

`Location` сообщает адрес только что созданного ресурса, например `Location: /api/v1/rentals/f85c6ed2-…`. Клиенту не нужно самому собирать URL из `id` — он сразу знает, куда обращаться за ресурсом (`GET`) или его отменой. Это часть стандарта HTTP для `201 Created`.

### 8.6 Почему текущее время передают в сервис как зависимость?

Правила, которые зависят от времени («бронь действует 20 минут», «истёкшую бронь отменить нельзя»), иначе невозможно надёжно проверить:

- с реальными часами тест на истечение брони пришлось бы ждать 20 минут или подгонять данные в прошлое;
- результат зависел бы от момента запуска (полночь, смена часового пояса, медленная машина), и тесты «мигали» бы.

В проекте сервис получает `clock` — функцию, возвращающую текущее время; в приложении это `utcnow`, а в тестах — управляемые часы `Clock(NOW)`. Тест `test_cancel_after_expiry_is_conflict` просто «переводит часы» на 21 минуту вперёд (`clock.now = NOW + 21 мин`) и проверяет, что отмена отклонена. Заодно время брони в тесте точно известно: `reservation_expires_at == NOW + 15 минут`.

### 8.7 Как выполнить операцию, изменяющую несколько таблиц (например, списание баланса и создание заказа)? Какой слой определяет границы транзакции?

Такую операцию выполняют в **одной транзакции**: либо применяются все изменения, либо ни одного. Иначе при сбое между шагами данные окажутся несогласованными: например, заказ создан, а баланс не списан.

Границы транзакции определяет **слой сервисов**, потому что именно он знает, какие шаги составляют одну бизнес-операцию. SQL при этом остаётся в репозиториях. В проекте для этого используется Unit of Work: сервис открывает транзакцию, получает репозитории, привязанные к ней, и выполняет шаги:

```python
with self._uow_factory() as uow:                          # BEGIN
    rental = uow.rentals.get_for_update(rental_id)        # блокировка брони
    rental.status = RentalStatus.CANCELLED
    uow.rentals.update(rental)                            # таблица rentals
    vehicle = uow.vehicles.get_for_update(rental.vehicle_id)
    vehicle.status = VehicleStatus.AVAILABLE
    uow.vehicles.update(vehicle)                          # таблица vehicles
                                                          # COMMIT; при исключении — ROLLBACK
```

Отмена брони меняет две таблицы — `rentals` и `vehicles` — атомарно. Если правило R8 не выполнено, исключение откатывает транзакцию, и ничего не меняется (это проверяет тест). Альтернативы Unit of Work — передача транзакции через контекст (`@Transactional` в Spring, сессия SQLAlchemy).

### 8.8 Что такое состояние гонки «проверка — действие» и как от него защититься?

Это ошибка, когда программа сначала **проверяет** условие, а потом **действует**, а между этими шагами другой запрос успевает изменить данные. Пример: два водителя одновременно бронируют одну машину. Оба запроса проверяют «автомобиль свободен?», оба получают «да», и оба создают аренду — двойное бронирование.

Способы защиты:

1. **Блокировка строки** в транзакции: `SELECT … FOR UPDATE`. Второй запрос ждёт, пока первый не завершит транзакцию, и после этого видит уже занятый автомобиль. Так сделано в `RentalService.reserve`: `uow.vehicles.get_for_update(vehicle_id)`. Тест `test_second_reservation_waits_for_row_lock` из ЛР6 проверяет, что второе бронирование действительно ждёт и получает `409`.
2. **Ограничение в БД** как последний рубеж: частичный уникальный индекс `ux_rentals_vehicle_open` — не больше одной незавершённой аренды на автомобиль. Даже если в коде будет ошибка, вторая вставка упадёт с нарушением уникальности.
3. **Атомарное условное изменение** одной командой: `UPDATE vehicles SET status = 'RESERVED' WHERE id = … AND status = 'AVAILABLE'` и проверка числа изменённых строк.
4. **Оптимистическая блокировка**: столбец версии, изменение — `WHERE version = …`; если версия уже другая, операцию повторяют или возвращают `409`.

Проверка в коде без блокировки или ограничения в БД от гонки не защищает.

## 9. Выводы

Реализован слой бизнес-логики для двух связанных сущностей: полный CRUD автомобилей и бронирование, чтение и отмена аренды. Сервис аренд проверяет восемь бизнес-правил, в том числе зависящие от состояния системы (автомобиль свободен), от другой сущности (парковка автомобиля) и от текущего времени (истёкшая бронь). Зависимости — фабрика транзакций с репозиториями и источник времени — передаются в сервисы извне, поэтому бизнес-логика покрыта модульными тестами без БД и веб-сервера, а ошибки предметной области переводятся в коды HTTP в одном месте. Все приёмочные проверки П1–П9 дали ожидаемый результат. Основная трудность — согласовать реализацию со спецификацией из ЛР2: в ней не было `PUT` и параметров `limit`/`offset`, а для брони без аутентификации понадобилось поле `driver_id`, поэтому спецификация доработана в том же коммите.
