# Лабораторная работа № 8

**Валидация входных данных и централизованная обработка ошибок**

| | |
|---|---|
| Дисциплина | «Разработка серверных приложений» |
| Вариант | 5 — Сервис аренды автомобилей (Carsharing / Rental API) |
| Студент | ___________________ |
| Группа | ___________ |
| Репозиторий | https://github.com/Misterser1/carsharing-service, тег `lab8` |

## 1. Цель работы

Научиться проверять входные данные декларативно с помощью библиотеки валидации и обрабатывать все ошибки в одном месте, возвращая клиенту ответы единого формата без раскрытия внутренних подробностей.

## 2. Что сделано

| Требование | Где в проекте |
|---|---|
| B1. Декларативные правила во всех DTO `POST`/`PUT`, не слабее ограничений БД | [app/schemas/](../app/schemas/) (Pydantic `Field`, `pattern`, `ge`/`le`) |
| B2. Проверка связи двух полей | `latitude` и `longitude` только вместе — `coordinates_together` в [app/schemas/vehicle.py](../app/schemas/vehicle.py) |
| B3. Параметры запроса (`limit` 1–100, `offset` ≥ 0) и формат `id` в пути | [app/api/v1/vehicles.py](../app/api/v1/vehicles.py), [rentals.py](../app/api/v1/rentals.py) |
| B4. Неизвестные поля и неверный JSON → 400 | `extra="forbid"` у всех DTO запросов; `MALFORMED_JSON` |
| B5. Все ошибки — в одном компоненте | [app/api/errors.py](../app/api/errors.py); в обработчиках нет ручного формирования ошибок |
| B6. Формат ответа и коды по таблицам задания | `{"error": {code, message, details, requestId, timestamp}}`, схема `Error` в [openapi.yaml](../openapi.yaml) |
| B7. Для 500 — общее сообщение, стек в журнале; `X-Request-ID` в каждом ответе, в теле ошибки и в журнале | [app/api/middleware.py](../app/api/middleware.py), [app/core/logging.py](../app/core/logging.py) |
| B8. Не менее четырёх тестов на уровне HTTP | [tests/test_errors.py](../tests/test_errors.py): 14 тестов без БД |

Бизнес-правила (например, «автомобиль на указанной парковке») остались в сервисе из ЛР7. Таймаут ожидания соединения из пула уменьшен до 5 с, чтобы при недоступной БД клиент быстро получал 500.

## 3. Правила валидации

**VehicleCreateRequest — POST /api/v1/vehicles**

| Поле | Правило | Ограничение БД |
|---|---|---|
| `model_id` | обязательное, целое ≥ 1 | FK vehicles_model_id_fkey |
| `location_id` | целое ≥ 1 или null | FK vehicles_location_id_fkey |
| `plate_number` | обязательное, 6–12 букв/цифр (`^[A-Za-zА-Яа-яЁё0-9]{6,12}$`) | VARCHAR(12), UNIQUE, CHECK upper() |
| `vin` | обязательное, 17 символов без I, O, Q (`^[A-HJ-NPR-Z0-9]{17}$`) | CHAR(17), UNIQUE |
| `year` | обязательное, 2000–2100 | CHECK ck_vehicles_year (2000–2100) |
| `color` | обязательное, 1–30 символов | VARCHAR(30) NOT NULL |
| `feature_ids` | до 20 элементов, каждый ≥ 1 | FK vehicle_features_feature_id_fkey |
| неизвестные поля | запрещены (`extra="forbid"`) | — |

**VehicleReplaceRequest — PUT /api/v1/vehicles/{id}**

| Поле | Правило | Ограничение БД |
|---|---|---|
| `location_id` | обязательное (целое ≥ 1 или null) | FK, ON DELETE SET NULL |
| `color` | обязательное, 1–30 символов | VARCHAR(30) NOT NULL |
| `status` | обязательное, одно из AVAILABLE / RESERVED / RENTED / MAINTENANCE / DECOMMISSIONED | ENUM vehicle_status |
| `odometer_km` | обязательное, ≥ 0 | CHECK ck_vehicles_odometer |
| `fuel_level_pct` | обязательное, 0–100 | CHECK ck_vehicles_fuel |
| `latitude / longitude` | −90…90 / −180…180; **передаются только вместе** (связь полей) | CHECK ck_vehicles_lat, ck_vehicles_lng |

**VehicleUpdateRequest — PATCH /api/v1/vehicles/{id}**

| Поле | Правило | Ограничение БД |
|---|---|---|
| все поля | те же правила, что у PUT, но необязательны; хотя бы одно поле; null — только для location_id и координат | как у PUT |
| `latitude / longitude` | только вместе (связь полей) | CHECK ck_vehicles_lat, ck_vehicles_lng |

**RentalCreateRequest — POST /api/v1/rentals**

| Поле | Правило | Ограничение БД |
|---|---|---|
| `driver_id, vehicle_id` | обязательные, формат UUID | UUID, FK |
| `tariff_id` | обязательное, целое ≥ 1 | FK rentals_tariff_id_fkey |
| `start_location_id` | обязательное, целое ≥ 1 | FK rentals_start_location_id_fkey |
| `reservation_minutes` | 1–60, по умолчанию 20 | CHECK ck_rentals_reservation |

**Параметры запроса и пути**

| Поле | Правило | Ограничение БД |
|---|---|---|
| `limit` | 1–100 | — |
| `offset` | ≥ 0 | — |
| `page / page_size` | ≥ 1 / 1–100 | — |
| `location_id (фильтр)` | ≥ 1 | — |
| `vehicle_id, rental_id (путь)` | формат UUID | UUID |

## 4. Коды ошибок

| Код | Статус | Когда возникает |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Нарушены правила DTO, параметров запроса или пути |
| `MALFORMED_JSON` | 400 | Синтаксическая ошибка JSON, неверный тип значения, неизвестное поле |
| `INVALID_INPUT` | 400 | Нарушено бизнес-правило сервиса (InvalidInputError) |
| `NOT_FOUND` | 404 | Ресурс не найден (NotFoundError) или неизвестный путь |
| `CONFLICT` | 409 | Конфликт: дубликат (AlreadyExistsError), ресурс занят, недопустимое состояние (ConflictError) |
| `INTERNAL_ERROR` | 500 | Любая непредвиденная ошибка; подробности — только в журнале |
| `METHOD_NOT_ALLOWED` | 405 | Метод не поддерживается для пути (ошибка фреймворка) |
| `UNSUPPORTED_MEDIA_TYPE` | 415 | Неподдерживаемый тип содержимого (ошибка фреймворка) |

Пример ответа (проверка П1):

```
$ curl -i -X POST $API/vehicles -d '{"model_id":0,"plate_number":"","vin":"SHORT","year":1999,"color":""}'
HTTP/1.1 400 Bad Request
x-request-id: 3cb2fdef-cafd-4605-b82c-21612c29e8e1
{
 "error": {
  "code": "VALIDATION_ERROR",
  "message": "Ошибка валидации запроса",
  "requestId": "3cb2fdef-cafd-4605-b82c-21612c29e8e1",
  "timestamp": "2026-12-03T09:54:44Z",
  "details": [
   {
    "field": "model_id",
    "issue": "Input should be greater than or equal to 1"
   },
   {
    "field": "plate_number",
    "issue": "String should match pattern '^[A-Za-zА-Яа-яЁё0-9]{6,12}$'"
   },
   {
    "field": "vin",
    "issue": "String should match pattern '^[A-HJ-NPR-Za-hj-npr-z0-9]{17}$'"
   },
   {
    "field": "year",
    "issue": "Input should be greater than or equal to 2000"
   },
   {
    "field": "color",
    "issue": "String should have at least 1 character"
   }
  ]
 }
}
```

## 5. Ключевые фрагменты кода

Централизованный обработчик ошибок — [app/api/errors.py](../app/api/errors.py):

```python
def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    body = {
        "code": code,
        "message": message,
        "requestId": request_id,
        "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    if details:
        body["details"] = details
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder({"error": body}),
        headers={REQUEST_ID_HEADER: request_id},
    )


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    status_code, code = DOMAIN_ERRORS.get(type(exc), (status.HTTP_400_BAD_REQUEST, "INVALID_INPUT"))
    # точная причина (VEHICLE_NOT_AVAILABLE и т. п.) — в журнале; клиенту — понятное сообщение
    logger.info(
        "%s %s → %s %s: %s", request.method, request.url.path, status_code, exc.code, exc.message
    )
    return error_response(request, status_code, code, exc.message)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    malformed = any(
        err["loc"] and err["loc"][0] == "body" and err["type"] in MALFORMED_TYPES for err in errors
    )
    details = [{"field": _field(err["loc"]), "issue": err["msg"]} for err in errors]
    if malformed:
        return error_response(
            request, status.HTTP_400_BAD_REQUEST, "MALFORMED_JSON", "Некорректный JSON", details
        )
    return error_response(
        request,
        status.HTTP_400_BAD_REQUEST,
        "VALIDATION_ERROR",
        "Ошибка валидации запроса",
        details,
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # 404 неизвестного пути, 405, 415 и т. п.: код — название статуса (NOT_FOUND, ...)
    code = HTTPStatus(exc.status_code).name
    message = "Ресурс не найден" if exc.status_code == 404 else str(exc.detail)
    return error_response(request, exc.status_code, code, message)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Клиент получает только общее сообщение и requestId; текст ошибки и стек — в журнале
    request_id_var.set(getattr(request.state, "request_id", request_id_var.get()))
    logger.exception("Необработанная ошибка: %s %s", request.method, request.url.path)
    return error_response(
        request, status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", INTERNAL_MESSAGE
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
```

Промежуточное ПО идентификатора запроса — [app/api/middleware.py](../app/api/middleware.py) и журнал с `request_id` — [app/core/logging.py](../app/core/logging.py):

```python
def register_request_id(app: FastAPI) -> None:
    """Промежуточное ПО: выполняется до обработчика и после него.

    До — присваивает запросу идентификатор (берёт из X-Request-ID клиента или создаёт новый)
    и передаёт его в журнал; после — добавляет X-Request-ID в ответ. Ответы об ошибках
    получают заголовок в обработчике ошибок (app/api/errors.py).
    """

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = _incoming_or_new(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        request_id_var.set(request_id)
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

# Идентификатор текущего запроса; выставляется промежуточным ПО (app/api/middleware.py)
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

FORMAT = "%(asctime)s %(levelname)s [request_id=%(request_id)s] %(name)s: %(message)s"


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def setup_logging(level: str) -> None:
    logging.basicConfig(level=level, format=FORMAT)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in root.handlers:
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())
```

## 6. Тестирование

Тесты ошибок на уровне HTTP (FastAPI `TestClient`, без БД; сбой хранилища для 500 имитирует заглушка репозитория):

```
$ pytest tests/test_errors.py -v
tests/test_errors.py::test_validation_error_lists_all_fields PASSED
tests/test_errors.py::test_related_fields_rule PASSED
tests/test_errors.py::test_unknown_field_is_malformed_json PASSED
tests/test_errors.py::test_broken_json_is_malformed_json PASSED
tests/test_errors.py::test_wrong_value_type_is_malformed_json PASSED
tests/test_errors.py::test_query_params_are_validated[params0-limit] PASSED
tests/test_errors.py::test_query_params_are_validated[params1-limit] PASSED
tests/test_errors.py::test_query_params_are_validated[params2-offset] PASSED
tests/test_errors.py::test_path_id_format_is_validated PASSED
tests/test_errors.py::test_not_found[/api/v1/vehicles/bb432327-fc25-4f64-8c57-5b195700544e] PASSED
tests/test_errors.py::test_not_found[/api/v1/no-such-path] PASSED
tests/test_errors.py::test_method_not_allowed PASSED
tests/test_errors.py::test_internal_error_is_hidden_but_logged PASSED
tests/test_errors.py::test_request_id_in_every_response PASSED
======================== 14 passed, 1 warning in 0.70s =========================
```

```
$ pytest
65 passed, 29 skipped, 1 warning in 1.68s
```

Пропущенные — интеграционные тесты репозиториев (ЛР6): с `TEST_DATABASE_URL` проходят все 94 теста.

## 7. Приёмочные проверки

Приложение запущено командой `docker compose up --build -d`, `API=http://localhost:8080/api/v1`.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | Создание ресурса с несколькими ошибочными полями | 400, VALIDATION_ERROR, в details — все ошибочные поля | 400 Bad Request, VALIDATION_ERROR, поля: model_id, plate_number, vin, year, color |
| П2 | Нарушение связи полей: широта без долготы | 400, VALIDATION_ERROR | 400 Bad Request, VALIDATION_ERROR, поля: longitude |
| П3 | Неизвестное поле в теле ("role":"admin") | 400, MALFORMED_JSON | 400 Bad Request, MALFORMED_JSON, поля: role |
| П4 | Синтаксически неверный JSON ({"model_id":) | 400, MALFORMED_JSON | 400 Bad Request, MALFORMED_JSON |
| П5 | GET списка с limit=1000 | 400, VALIDATION_ERROR, поле limit | 400 Bad Request, VALIDATION_ERROR, поля: limit |
| П6 | GET ресурса с id=abc | 400, VALIDATION_ERROR | 400 Bad Request, VALIDATION_ERROR, поля: vehicle_id |
| П7 | Нарушение бизнес-правила из ЛР7 (автомобиль на другой парковке) | 400, INVALID_INPUT | 400 Bad Request, INVALID_INPUT |
| П8 | Ресурс не найден | 404, NOT_FOUND | 404 Not Found, NOT_FOUND |
| П9 | Запрос при остановленной БД (docker compose stop db) | 500, INTERNAL_ERROR, общее сообщение; в журнале — полный текст ошибки с тем же requestId | 500 Internal Server Error, INTERNAL_ERROR, «Внутренняя ошибка сервера»; в журнале PoolTimeout с тем же requestId |

**П1. Создание ресурса с несколькими ошибочными полями**

```
$ curl -i -X POST $API/vehicles -d '{"model_id":0,"plate_number":"","vin":"SHORT","year":1999,"color":""}'
HTTP/1.1 400 Bad Request
x-request-id: 3cb2fdef-cafd-4605-b82c-21612c29e8e1
{
 "error": {
  "code": "VALIDATION_ERROR",
  "message": "Ошибка валидации запроса",
  "requestId": "3cb2fdef-cafd-4605-b82c-21612c29e8e1",
  "timestamp": "2026-12-03T09:54:44Z",
  "details": [
   {
    "field": "model_id",
    "issue": "Input should be greater than or equal to 1"
   },
   {
    "field": "plate_number",
    "issue": "String should match pattern '^[A-Za-zА-Яа-яЁё0-9]{6,12}$'"
   },
   {
    "field": "vin",
    "issue": "String should match pattern '^[A-HJ-NPR-Za-hj-npr-z0-9]{17}$'"
   },
   {
    "field": "year",
    "issue": "Input should be greater than or equal to 2000"
   },
   {
    "field": "color",
    "issue": "String should have at least 1 character"
   }
  ]
 }
}
```

**П2. Нарушение связи полей: широта без долготы**

```
$ curl -i -X PATCH $API/vehicles/6998c6f9-1cc6-4790-92b0-9fdf06b302e1 -d '{"latitude":55.75}'   # широта без долготы
HTTP/1.1 400 Bad Request
x-request-id: 322ef207-473e-440f-a3ca-9b546939fe53
{
 "error": {
  "code": "VALIDATION_ERROR",
  "message": "Ошибка валидации запроса",
  "requestId": "322ef207-473e-440f-a3ca-9b546939fe53",
  "timestamp": "2026-12-03T09:54:44Z",
  "details": [
   {
    "field": "longitude",
    "issue": "Value error, latitude и longitude передаются только вместе"
   }
  ]
 }
}
```

**П3. Неизвестное поле в теле ("role":"admin")**

```
$ curl -i -X POST $API/vehicles -d '{"model_id":2,"plate_number":"C300CC777","vin":"XW8ZZZ61ZJG700003","year":2023,"color":"синий","role":"admin"}'
HTTP/1.1 400 Bad Request
x-request-id: 5c75a85d-22a7-4b53-90d8-4e9109c3afd7
{
 "error": {
  "code": "MALFORMED_JSON",
  "message": "Некорректный JSON",
  "requestId": "5c75a85d-22a7-4b53-90d8-4e9109c3afd7",
  "timestamp": "2026-12-03T09:54:44Z",
  "details": [
   {
    "field": "role",
    "issue": "Extra inputs are not permitted"
   }
  ]
 }
}
```

**П4. Синтаксически неверный JSON ({"model_id":)**

```
$ curl -i -X POST $API/vehicles -d '{"model_id":'
HTTP/1.1 400 Bad Request
x-request-id: f5ce538b-cf5a-4889-a03f-c38aa141ba72
{
 "error": {
  "code": "MALFORMED_JSON",
  "message": "Некорректный JSON",
  "requestId": "f5ce538b-cf5a-4889-a03f-c38aa141ba72",
  "timestamp": "2026-12-03T09:54:44Z",
  "details": [
   {
    "field": null,
    "issue": "JSON decode error"
   }
  ]
 }
}
```

**П5. GET списка с limit=1000**

```
$ curl -i "$API/vehicles?limit=1000"
HTTP/1.1 400 Bad Request
x-request-id: 1d5b2949-2f4e-4ded-8d0b-18cebb94a1e9
{
 "error": {
  "code": "VALIDATION_ERROR",
  "message": "Ошибка валидации запроса",
  "requestId": "1d5b2949-2f4e-4ded-8d0b-18cebb94a1e9",
  "timestamp": "2026-12-03T09:54:51Z",
  "details": [
   {
    "field": "limit",
    "issue": "Input should be less than or equal to 100"
   }
  ]
 }
}
```

**П6. GET ресурса с id=abc**

```
$ curl -i $API/vehicles/abc
HTTP/1.1 400 Bad Request
x-request-id: 37f977be-2702-43dd-9f18-191e27951d0b
{
 "error": {
  "code": "VALIDATION_ERROR",
  "message": "Ошибка валидации запроса",
  "requestId": "37f977be-2702-43dd-9f18-191e27951d0b",
  "timestamp": "2026-12-03T09:54:51Z",
  "details": [
   {
    "field": "vehicle_id",
    "issue": "Input should be a valid UUID, invalid length: expected length 32 for simple format, found 3"
   }
  ]
 }
}
```

**П7. Нарушение бизнес-правила из ЛР7 (автомобиль на другой парковке)**

```
$ curl -i -X POST $API/rentals -d '{"driver_id":"4b48674e-5cef-4476-a8c3-b592c12fbd88","vehicle_id":"6998c6f9-1cc6-4790-92b0-9fdf06b302e1","tariff_id":1,"start_location_id":999}'   # другая парковка
HTTP/1.1 400 Bad Request
x-request-id: 95466240-c356-4a94-b44e-0b534342c0d8
{
 "error": {
  "code": "INVALID_INPUT",
  "message": "Автомобиль находится на другой парковке",
  "requestId": "95466240-c356-4a94-b44e-0b534342c0d8",
  "timestamp": "2026-12-03T09:54:51Z"
 }
}
```

**П8. Ресурс не найден**

```
$ curl -i $API/vehicles/00000000-0000-0000-0000-000000000000
HTTP/1.1 404 Not Found
x-request-id: 7da68aba-6c65-4837-a83c-49e19a4942df
{
 "error": {
  "code": "NOT_FOUND",
  "message": "Автомобиль не найден",
  "requestId": "7da68aba-6c65-4837-a83c-49e19a4942df",
  "timestamp": "2026-12-03T09:54:51Z"
 }
}
```

**П9. Запрос при остановленной БД (docker compose stop db)**

```
$ docker compose stop db
 Container carsharing-db-1  Stopping
 Container carsharing-db-1  Stopped

$ curl -i "$API/vehicles?limit=2"
HTTP/1.1 500 Internal Server Error
x-request-id: 1dce49c2-fbb5-43c5-b481-c5c99a258300
{
 "error": {
  "code": "INTERNAL_ERROR",
  "message": "Внутренняя ошибка сервера",
  "requestId": "1dce49c2-fbb5-43c5-b481-c5c99a258300",
  "timestamp": "2026-12-03T09:55:07Z"
 }
}
# ответ за 5.0 с
```

Строка журнала приложения с тем же `requestId`: полный текст ошибки есть только здесь.

```
$ docker compose logs app | grep -A 30 "request_id=1dce49c2-fbb5-43c5-b481-c5c99a258300"
2026-12-03 09:55:07,931 ERROR [request_id=1dce49c2-fbb5-43c5-b481-c5c99a258300] app.api.errors: Необработанная ошибка: GET /api/v1/vehicles
Traceback (most recent call last):
psycopg_pool.PoolTimeout: couldn't get a connection after 5.00 sec
```

После проверки БД запущена снова (`docker compose start db`), `/health` снова отвечает 200.

## 8. Выводы

Все входные данные проверяются декларативно в DTO и параметрах запроса: обязательность, длины, диапазоны, форматы и связь полей описаны рядом с полями, а правила не слабее ограничений БД из ЛР5. Неизвестные поля и неверный JSON отклоняются с кодом 400, что защищает от массового присваивания. Все ошибки обрабатываются в одном компоненте и возвращаются в едином формате с кодами из таблицы; для 500 клиент получает только общее сообщение и requestId, а текст ошибки и стек — в журнале с тем же requestId. Все приёмочные проверки П1–П9 дали ожидаемый результат. Основная трудность — разделить ошибки разбора тела (MALFORMED_JSON) и ошибки правил (VALIDATION_ERROR): библиотека сообщает их одним исключением, поэтому классификация выполняется по типу каждой ошибки.

## 9. Ответы на контрольные вопросы

### 9.1 Почему входным данным нельзя доверять? Приведите примеры проблем, которые предотвращает валидация.

Запрос может прислать не только «свой» интерфейс, но и скрипт, другой клиент или злоумышленник — проверки на стороне фронтенда легко обойти, отправив запрос напрямую через `curl`. Без проверки на сервере возможны:

- **некорректные данные в системе**: пустой цвет, год выпуска 1999 или 2200, отрицательный пробег, уровень топлива 150 %;
- **ошибки 500 вместо понятного ответа**: строка вместо числа, произвольный текст вместо UUID (`/vehicles/abc`) доходят до БД и падают там;
- **массовое присваивание**: клиент добавляет поле, которого нет в контракте (`"role": "admin"`, `"status": "RENTED"`), и оно попадает в модель;
- **перегрузка сервиса**: `limit=1000000` вытягивает всю таблицу.

Валидация отсекает такие запросы на входе с кодом 400 и сообщает клиенту обо **всех** ошибочных полях сразу (проверка П1 — пять полей в одном ответе).

### 9.2 Какие проверки выполняются в DTO, какие — в сервисе, а какие — в базе данных? Почему?

| Уровень | Что проверяется | Примеры в проекте |
|---|---|---|
| DTO (транспортный слой) | Формат одного запроса: обязательность, длина строк, диапазоны, типы, форматы (UUID, VIN), простая связь полей | `year` 2000–2100, VIN — 17 символов, `latitude` и `longitude` только вместе, `limit` 1–100 |
| Сервис | Бизнес-правила, зависящие от состояния системы, других сущностей и времени | автомобиль свободен, автомобиль на указанной парковке, истёкшую бронь не отменить |
| База данных | Ограничения целостности — последний рубеж | `CHECK (fuel_level_pct BETWEEN 0 AND 100)`, `UNIQUE (vin)`, FK, частичный уникальный индекс открытых аренд |

DTO не знает состояния системы — чтобы проверить «автомобиль свободен», нужен запрос к БД, поэтому такие правила в сервисе; к тому же сервис вызывается не только из HTTP, и правила должны действовать везде. БД — единственное место, где правило соблюдается при любом коде и при параллельных запросах (гонка «проверка — действие»). DTO даёт быстрый и понятный ответ клиенту, поэтому его правила дублируют ограничения БД и не должны быть слабее них.

### 9.3 Как отличить отсутствующее в JSON поле от поля со значением 0? Почему это важно для валидации?

Во многих языках непереданное поле получает значение по умолчанию (0, пустая строка, `false`), и тогда «не передал пробег» неотличимо от «пробег 0». Правило «обязательно» в этом случае не срабатывает: клиент забыл поле, а сервер молча записал 0.

Поэтому поля объявляют так, чтобы «нет значения» было отдельным состоянием: `Optional`/`None` в Python, `Integer` вместо `int` в Java, указатель в Go, `int?` в C#. В Pydantic поле без значения по умолчанию обязательно (`odometer_km: int` в PUT — без него 400), а для PATCH поле объявлено `int | None = None`, и сервис меняет только поля из `model_fields_set` — то есть реально переданные клиентом (`model_dump(exclude_unset=True)`). Поэтому `PATCH {"color": "синий"}` не обнуляет пробег, а `PATCH {"odometer_km": 0}` действительно устанавливает 0 (и сервис отклонит его, если пробег уменьшается).

### 9.4 Что такое массовое присваивание и как от него защищает запрет неизвестных полей?

Массовое присваивание (mass assignment) — уязвимость, когда сервер копирует все поля JSON в модель: клиент дописывает в запрос поле, которого нет в контракте, и меняет то, что менять не должен. Например, `"role": "admin"` при регистрации или `"status": "RENTED"` при создании автомобиля.

Защита — DTO описывает только разрешённые поля, а неизвестные поля **отклоняются**, а не игнорируются молча: в проекте у всех DTO запросов `extra="forbid"`, и проверка П3 с полем `"role": "admin"` получает `400 MALFORMED_JSON` с полем `role` в `details`. Отклонение лучше игнорирования: клиент сразу узнаёт об ошибке (например, опечатке в имени поля), а не думает, что значение сохранилось. Вторая линия защиты — доменная модель создаётся из DTO явно, поле за полем, а не копированием всего JSON.

### 9.5 Как работает централизованный обработчик ошибок и чем он лучше обработки ошибок в каждом обработчике?

Обработчики HTTP и сервисы не формируют ответы об ошибках, а **выбрасывают исключения**. Их перехватывает один компонент — в проекте `app/api/errors.py`, зарегистрированный через `app.add_exception_handler`. Он по типу исключения определяет код состояния и код ответа (`NotFoundError` → 404 `NOT_FOUND`, `RequestValidationError` → 400 `VALIDATION_ERROR` или `MALFORMED_JSON`, любое другое → 500 `INTERNAL_ERROR`), формирует ответ единого формата и пишет в журнал.

Преимущества:

- **единый формат** всех ошибок — клиент разбирает их одним кодом;
- **одна таблица соответствия** «ошибка → код»: одна и та же ситуация не получит в разных эндпоинтах разные коды;
- **обработчики короче** и не дублируют `try/except` и сборку JSON;
- **непредвиденные ошибки не утекают**: даже если разработчик забыл обработать исключение, клиент получит аккуратный 500 без стека, а журнал — полный текст;
- изменить формат (например, перейти на RFC 9457) можно в одном месте.

### 9.6 Чем ошибки 4xx отличаются от ошибок 5xx? Почему текст системной ошибки нельзя возвращать клиенту?

**4xx** — клиент прислал некорректный запрос: неверные данные, несуществующий ресурс, конфликт. Сообщение должно помочь **клиенту** исправить запрос, поэтому оно подробное (какое поле и что не так). Повторять тот же запрос бессмысленно.

**5xx** — сбой на стороне сервера: упала БД, ошибка в коде. Клиент тут ничего исправить не может; ему нужны только общее сообщение и идентификатор запроса, чтобы обратиться в поддержку. Запрос можно повторить позже.

Текст системной ошибки нельзя возвращать, потому что он раскрывает устройство системы и облегчает атаку: имена таблиц и столбцов, SQL-запросы, версии библиотек, пути к файлам, иногда пароли из строки подключения. В проверке П9 настоящая причина — `psycopg_pool.PoolTimeout: couldn't get a connection after 5.00 sec` — есть только в журнале, а клиент получает «Внутренняя ошибка сервера» и `requestId`. Тест `test_internal_error_is_hidden_but_logged` проверяет, что текст `relation "vehicles" does not exist (password=secret)` не попадает в ответ.

### 9.7 Зачем в ответе об ошибке машиночитаемый код и идентификатор запроса?

**Машиночитаемый код** (`VALIDATION_ERROR`, `CONFLICT`, …) нужен программе-клиенту, чтобы выбрать реакцию: подсветить поля формы, показать «автомобиль уже занят», повторить запрос. Текст сообщения для этого не годится — он меняется, переводится на другие языки, а код — часть контракта API и стабилен. Один HTTP-статус может соответствовать разным кодам: 400 бывает `VALIDATION_ERROR`, `MALFORMED_JSON` и `INVALID_INPUT`.

**Идентификатор запроса** (`requestId`, он же заголовок `X-Request-ID`) связывает ответ клиента с записями журнала сервера. Пользователь сообщает «у меня ошибка, requestId 1dce49c2-…», и администратор по этому значению находит в журнале все строки этого запроса, включая стек ошибки 500 (проверка П9). Если клиент или балансировщик сам передал `X-Request-ID`, сервер сохраняет его — так запрос можно проследить через несколько сервисов.

### 9.8 Что такое промежуточное ПО (middleware, фильтр) и в каком порядке оно выполняется относительно обработчика?

Промежуточное ПО — код, через который проходит **каждый** запрос до обработчика и каждый ответ после него. Оно оборачивает обработчик: часть кода выполняется до вызова следующего звена цепочки, часть — после. Подходит для сквозных задач: идентификатор запроса, журналирование, аутентификация, CORS, сжатие, замер времени.

Порядок: запрос проходит промежуточное ПО **сверху вниз** (в порядке регистрации, от внешнего к внутреннему), затем обработчик, затем ответ возвращается через промежуточное ПО **в обратном порядке**. В проекте `request_id_middleware`:

1. **до** обработчика — берёт `X-Request-ID` из запроса или создаёт новый, сохраняет его в `request.state` и в контекст журнала, чтобы каждая строка журнала была помечена `[request_id=…]`;
2. вызывает следующее звено (`await call_next(request)`) — обработчик;
3. **после** — добавляет заголовок `X-Request-ID` в ответ.

Поэтому идентификатор доступен и обработчику, и сервисам (через журнал), и обработчику ошибок, который кладёт тот же `requestId` в тело ответа.
