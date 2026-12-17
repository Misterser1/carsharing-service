# Лабораторная работа № 10 (итоговая)

**Тестирование API, эксплуатационная готовность и финальная сборка сквозного проекта**

| | |
|---|---|
| Дисциплина | «Разработка серверных приложений» |
| Вариант | 5 — Сервис аренды автомобилей (Carsharing / Rental API) |
| Студент | ___________________ |
| Группа | ___________ |
| Репозиторий | https://github.com/Misterser1/carsharing-service, тег `lab10` |

## 1. Цель работы

Научиться проверять работоспособность сквозного серверного приложения интеграционными тестами бизнес-сценариев, обеспечить базовую наблюдаемость (журнал запросов и проверку состояния `/health` с запросом к БД) и подготовить воспроизводимую сборку и документацию для сдачи готового продукта.

## 2. Что сделано

| Требование | Где в проекте |
|---|---|
| Ф1. `GET /api/v1/health` выполняет `SELECT 1`: 200 `{"status":"UP","db":"UP"}` или 503 `{"status":"DOWN","db":"DOWN"}` | [app/api/health.py](../app/api/health.py), `Database.ping` в [app/core/database.py](../app/core/database.py) |
| Ф2. Промежуточное ПО журнала запросов: `request_id`, метод, путь, статус, время (мс); без `Authorization` и паролей | `register_access_log` в [app/api/middleware.py](../app/api/middleware.py) |
| Ф3. Healthcheck у `app` и `db`; запуск с чистого листа поднимает БД, применяет миграции, запускает API | [docker-compose.yml](../docker-compose.yml); миграция [000003_initial_data](../migrations/000003_initial_data.up.sql) — стартовые парковки и тарифы |
| Ф4. Сквозной тест: регистрация → вход → создание → список/карточка → конфликт → удаление | [tests/integration/test_e2e_api.py](../tests/integration/test_e2e_api.py) |
| Ф5. Не менее двух модульных тестов бизнес-логики | [tests/test_rental_service.py](../tests/test_rental_service.py) (11), [tests/test_vehicle_service.py](../tests/test_vehicle_service.py) (12) |
| Ф6. `openapi.yaml` совпадает с реализацией | Удалены 12 нереализованных операций из ЛР2; [tests/test_openapi.py](../tests/test_openapi.py) сверяет с кодом операции, коды ответов и поля DTO |
| Ф7. README — документация продукта | [README.md](../README.md): описание, стек, архитектура, быстрый старт, переменные окружения, тесты, примеры curl |
| Ф8. Репозиторий чист, все тесты — одной командой | `bash scripts/test.sh` — 128 тестов; `.env`, кеши и PDF в `.gitignore` |

## 3. Архитектура и функциональность

**Слои:** `api` (HTTP, DTO, JWT и роли, обработчик ошибок) → `services` (бизнес-правила, транзакции через Unit of Work) → `repositories` (SQL на psycopg 3, перевод ошибок СУБД в доменные) → PostgreSQL 16. Схема БД — 15 таблиц в 3НФ: `users`, `driver_profiles`, `vehicle_classes`, `vehicle_models`, `vehicles`, `features`, `vehicle_features`, `locations`, `tariffs`, `rentals`, `vehicle_readings`, `deposit_holds`, `payments`, `maintenance_records`, `incidents` (подробно — [ARCHITECTURE.md](../ARCHITECTURE.md)).

**Роли:** `DRIVER` — регистрируется сам, бронирует автомобили и управляет своими арендами; `OPERATOR` и `ADMIN` — персонал автопарка, создаются командой `python -m app.cli create-user`.

**Ключевые бизнес-правила** (в [app/services/](../app/services/)): бронировать можно только свободный автомобиль (AVAILABLE) на указанной парковке; у водителя одна незавершённая аренда (уникальный частичный индекс в БД); заблокированный водитель не бронирует; отменить можно только бронь RESERVED и только до истечения срока; забронированный или арендованный автомобиль нельзя списать; бронирование и отмена — одна транзакция с `SELECT … FOR UPDATE`; водитель видит и отменяет только свои аренды.

| Метод и путь | Доступ |
|---|---|
| `GET /health`, `GET /api/v1/health` | публично |
| `POST /api/v1/auth/register`, `POST /api/v1/auth/login` | публично |
| `GET /api/v1/me` | JWT |
| `GET /api/v1/vehicles`, `GET /api/v1/vehicles/{id}` | JWT, любая роль |
| `POST /api/v1/vehicles`, `PUT`/`PATCH`/`DELETE /api/v1/vehicles/{id}` | JWT, `OPERATOR`, `ADMIN` |
| `POST /api/v1/rentals` | JWT, `DRIVER` |
| `GET /api/v1/rentals/{id}`, `POST /api/v1/rentals/{id}/cancel` | JWT, владелец аренды или персонал |

## 4. Наблюдаемость

**Health check** — [app/api/health.py](../app/api/health.py):

```python
def get_health(request, response, settings: SettingsDep, database: DatabaseDep) -> HealthResponse:
    db_up = database.ping()  # SELECT 1 из пула, не дольше 2 с
    if not db_up:
        # Балансировщик и оркестратор по 503 понимают, что экземпляр сейчас не обслуживает запросы
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="UP" if db_up else "DOWN",
        db="UP" if db_up else "DOWN",
        timestamp=datetime.now(UTC).replace(microsecond=0),
        ...  # app_name, version, environment, uptime_seconds
    )
```

**Журнал запросов** — [app/api/middleware.py](../app/api/middleware.py). Подключается внутри промежуточного ПО `request_id`, поэтому в записи уже есть идентификатор запроса:

```python
@app.middleware("http")
async def access_log_middleware(request: Request, call_next):
    started = time.perf_counter()
    status_code = 500  # если обработчик упал с исключением, ответ будет 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        latency_ms = (time.perf_counter() - started) * 1000
        user = getattr(request.state, "user", None)  # кладёт get_current_user (ЛР9)
        access_logger.info(
            "method=%s path=%s status=%d latency_ms=%.1f user_id=%s role=%s",
            request.method, request.url.path, status_code, latency_ms,
            user.user_id if user else "-", user.role if user else "-",
        )
```

Пишется только путь — без строки запроса, заголовков и тела. Встроенный журнал uvicorn отключён (`access_log=False`), чтобы не было второй, неструктурированной записи.

**Healthcheck в Docker Compose:** у `db` — `pg_isready`, у `app` — запрос к `/api/v1/health` раз в 10 с (3 неудачи → `unhealthy`). `migrate` ждёт `db: service_healthy`, `app` — успешного завершения `migrate`.

Фрагмент журнала контейнера после серии запросов (`docker compose logs --tail=10 app`):

```
app-1  | 2026-12-17 09:33:04,526 INFO [request_id=93dd0162-d1ee-4c60-bc07-2562e5ac0061] app.access: method=POST path=/api/v1/auth/login status=401 latency_ms=381.4 user_id=- role=-
app-1  | 2026-12-17 09:33:04,916 INFO [request_id=1442369a-72a4-410b-9109-455253b2edca] app.access: method=POST path=/api/v1/auth/login status=200 latency_ms=373.0 user_id=- role=-
app-1  | 2026-12-17 09:33:05,337 INFO [request_id=a187709f-2cee-4f10-8deb-84eb1c8b0aff] app.api.errors: GET /api/v1/vehicles → 401 TOKEN_MISSING: Требуется аутентификация
app-1  | 2026-12-17 09:33:05,338 INFO [request_id=a187709f-2cee-4f10-8deb-84eb1c8b0aff] app.access: method=GET path=/api/v1/vehicles status=401 latency_ms=1.9 user_id=- role=-
app-1  | 2026-12-17 09:33:05,382 INFO [request_id=b5e1e5dd-2cd4-4e50-8b4c-76e92d1e2938] app.access: method=POST path=/api/v1/vehicles status=201 latency_ms=27.8 user_id=fc4d8ca0-2af2-432d-89c0-e99f192f9630 role=ADMIN
app-1  | 2026-12-17 09:33:05,436 INFO [request_id=5a358c70-b019-44e3-a3ff-8fd0731bf27b] app.access: method=GET path=/api/v1/vehicles status=200 latency_ms=29.5 user_id=cd2e7e98-e48e-4c7e-a9bd-b1e1756ba425 role=DRIVER
app-1  | 2026-12-17 09:33:05,454 INFO [request_id=c2a8f54c-d036-4809-88e4-4b661a9c46cd] app.api.errors: POST /api/v1/vehicles → 403 ROLE_FORBIDDEN: Недостаточно прав для этой операции
app-1  | 2026-12-17 09:33:05,454 INFO [request_id=c2a8f54c-d036-4809-88e4-4b661a9c46cd] app.access: method=POST path=/api/v1/vehicles status=403 latency_ms=3.1 user_id=cd2e7e98-e48e-4c7e-a9bd-b1e1756ba425 role=DRIVER
app-1  | 2026-12-17 09:33:05,506 INFO [request_id=99f0f0b1-e3e4-4bf9-9c94-36a2b255429e] app.access: method=POST path=/api/v1/rentals status=201 latency_ms=32.4 user_id=cd2e7e98-e48e-4c7e-a9bd-b1e1756ba425 role=DRIVER
```

Вход занимает ~0,37 с — это bcrypt (cost 12), остальные запросы — единицы и десятки миллисекунд. Поиск токенов, паролей и слова `Authorization` по всему журналу контейнера дал 0 совпадений.

## 5. Тестирование

| Уровень | Файлы | Тестов | Что проверяют |
|---|---|---|---|
| Модульные (сервисы) | `test_rental_service.py`, `test_vehicle_service.py` | 23 | Бизнес-правила бронирования, отмены, смены статусов и списания; время — управляемые часы; репозитории в памяти |
| Веб-слой (HTTP без БД) | `test_api.py`, `test_errors.py`, `test_auth.py`, `test_observability.py` | 53 | Маршруты, валидация, коды 400/401/403/404/409/500, формат ошибок, роли и владение, журнал запросов без секретов, health 200/503 |
| Контракт | `test_openapi.py` | 6 | `openapi.yaml` валиден и совпадает с кодом: операции, коды ответов, поля DTO, параметры |
| Конфигурация и БД | `test_config.py`, `test_database.py` | 17 | Обязательные переменные, секреты скрыты, подключение и повторные попытки |
| Интеграционные (PostgreSQL) | `integration/test_repositories.py`, `integration/test_rental_reservation.py` | 28 | SQL, ограничения и ошибки СУБД, транзакции, `FOR UPDATE` и параллельное бронирование |
| Сквозной (E2E API) | `integration/test_e2e_api.py` | 1 | Весь сценарий через HTTP на настоящей БД |

Сквозной сценарий: `health` → регистрация водителя (201, повтор — 409) → вход с неверным паролем (401) и верным (200) → создание автомобиля без токена (401), водителем (403), администратором (201, дубликат — 409) → список и карточка → бронирование (201, автомобиль RESERVED) → повторное бронирование (409), списание забронированного автомобиля (409), чужая аренда (403) → отмена (200, повтор — 409) → списание (204, статус DECOMMISSIONED).

Все тесты одной командой — `bash scripts/test.sh` (поднимает БД, готовит базу `carsharing_test`, запускает pytest):

```
$ bash scripts/test.sh -v
...
tests/integration/test_e2e_api.py::test_full_rental_lifecycle PASSED
...
============================= 128 passed in 23.43s =============================
$ echo $?
0
```

## 6. Приёмочные проверки

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | `docker compose down -v && docker compose up --build -d` | Контейнеры запускаются без ошибок, миграции применяются автоматически | ✅ Том удалён и создан заново; `db` — healthy, `migrate` — Exited (0), применены `1/u init_schema`, `2/u reference_data`, `3/u initial_data`; `app` — healthy. Ручных действий не потребовалось |
| П2 | `GET /api/v1/health` при работающей БД | 200 OK, `status: "UP"`, `db: "UP"` | ✅ `200 OK`, `{"status":"UP",…,"db":"UP","timestamp":"2026-12-17T09:31:32Z"}` |
| П3 | `GET /api/v1/health` после `docker compose stop db` | 503, `status: "DOWN"`, `db: "DOWN"` | ✅ `503 Service Unavailable` за 2,0 с, `"status":"DOWN","db":"DOWN"`; через 35 с `app` — `unhealthy`. После `docker compose start db` пул сам переподключился (~25 с): снова 200 и `healthy` |
| П4 | Журнал `app` после серии запросов | Есть requestId, метод, путь, статус, время; нет паролей и токенов | ✅ Каждая запись: `[request_id=…] app.access: method=… path=… status=… latency_ms=… user_id=… role=…`; токенов, паролей и `Authorization` — 0 совпадений |
| П5 | Все автотесты одной командой | Все тесты проходят, exit code 0 | ✅ `bash scripts/test.sh` — 128 passed, код возврата 0 |
| П6 | Валидация `openapi.yaml` | 0 ошибок, эндпоинты соответствуют коду | ✅ `openapi-spec-validator openapi.yaml` → `OK`; `tests/test_openapi.py` — 6 passed (операции, коды, DTO совпадают с кодом) |
| П7 | Чистота репозитория и документация | Нет `.env` и артефактов; README с инструкцией запуска и примерами | ✅ `git status` чистый; в `git ls-files` нет `.env`, `__pycache__`, `.venv`, кешей, PDF; README: быстрый старт с нуля, переменные, тесты, примеры curl |

П1:

```
$ docker compose down -v && docker compose up --build -d
 Volume carsharing_pgdata  Removed
 Volume carsharing_pgdata  Created
 Container carsharing-db-1  Healthy
 Container carsharing-migrate-1  Exited
 Container carsharing-app-1  Started

$ docker compose ps -a
NAME                   IMAGE                     STATUS
carsharing-app-1       carsharing-app            Up 20 seconds (healthy)
carsharing-db-1        postgres:16-alpine        Up 28 seconds (healthy)
carsharing-migrate-1   migrate/migrate:v4.18.1   Exited (0) 21 seconds ago

$ docker compose logs migrate
1/u init_schema (313.840408ms)
2/u reference_data (331.705116ms)
3/u initial_data (349.409245ms)
```

П2 и П3:

```
$ curl -i -s $API/health
HTTP/1.1 200 OK
x-request-id: 2cedb3a9-d145-48d1-ae39-3784df00e28a

{"status":"UP","app_name":"Carsharing Rental API","version":"1.0.0","environment":"development","uptime_seconds":30,"db":"UP","timestamp":"2026-12-17T09:31:32Z"}

$ docker compose stop db
$ curl -i -s $API/health
HTTP/1.1 503 Service Unavailable
x-request-id: f2505e32-3c34-47a6-a9b0-06d6ce7d105f

{"status":"DOWN","app_name":"Carsharing Rental API","version":"1.0.0","environment":"development","uptime_seconds":40,"db":"DOWN","timestamp":"2026-12-17T09:31:42Z"}
```

## 7. Выводы по курсу

За курс спроектировано и реализовано серверное приложение аренды автомобилей: от предметной области, схемы БД в 3НФ и контракта OpenAPI до работающего API в Docker. Слоистая архитектура `api → services → repositories` позволила добавлять валидацию, обработку ошибок, аутентификацию и журнал запросов, не переписывая бизнес-логику, а сервисы тестировать без БД и веб-сервера. Целостность данных обеспечивается на двух уровнях: правилами в сервисах и ограничениями PostgreSQL (уникальные индексы, CHECK, внешние ключи, блокировки строк). Проект запускается с нуля одной командой Docker Compose, состояние сервиса видно по `/api/v1/health` и журналу с `request_id`, а 128 тестов разных уровней, включая сквозной сценарий и сверку спецификации с кодом, запускаются одной командой. Дальнейшее развитие — начало и завершение поездки с расчётом стоимости, депозиты и платежи, refresh-токены и метрики.

## 8. Ответы на контрольные вопросы

### 8.1 Чем модульные (Unit) тесты отличаются от интеграционных (End-to-End) и какие задачи решает каждый вид?

**Модульный тест** проверяет один компонент в изоляции: сервис получает репозитории-заглушки в памяти, управляемые часы и не видит ни БД, ни HTTP. Такие тесты быстрые (миллисекунды), не требуют инфраструктуры и точно показывают, какое правило нарушено. Задача — проверить бизнес-логику во всех ветках, включая редкие: у нас `test_cancel_after_expiry_is_conflict` переводит часы на 21 минуту вперёд вместо ожидания, `test_other_driver_cannot_see_or_cancel_rental` проверяет владение.

**Интеграционный (E2E) тест** проходит через все настоящие слои: HTTP → JWT → валидация → сервис → SQL → PostgreSQL. Он медленнее, нужна тестовая БД, а при падении сложнее найти причину. Зато он ловит ошибки, которых модульные не видят: неверный SQL, нарушение ограничения БД, неправильно подключённые зависимости, забытая проверка токена на маршруте, несовпадение формата JSON. Наш `test_full_rental_lifecycle` проходит регистрацию, вход, создание автомобиля, бронирование, конфликты, отмену и списание на настоящей PostgreSQL.

Поэтому модульных тестов много (основа пирамиды), а сквозных — несколько на главные сценарии.

### 8.2 Почему в эндпоинте /health недостаточно просто вернуть 200 OK из контроллера, а необходимо проверять соединение с базой данных?

Статический 200 показывает только, что процесс жив и отвечает на HTTP. Но без БД наш сервис не может выполнить ни одного полезного запроса: ни входа, ни бронирования. Если health при этом говорит «всё хорошо», балансировщик продолжает слать трафик на неработающий экземпляр, а пользователи получают 500. Проверка `SELECT 1` через тот же пул соединений, которым пользуются обработчики, показывает реальную готовность обслуживать запросы. Ответ 503 и `"db":"DOWN"` — сигнал Docker (контейнер становится `unhealthy`), оркестратору (перезапустить или убрать экземпляр из балансировки) и мониторингу (поднять тревогу). Проверка ограничена по времени (2 с), чтобы сам health не зависал при недоступной БД.

### 8.3 Какие поля должны присутствовать в структурированном журнале HTTP-запросов (access log) и какие данные категорически запрещено логировать?

Обязательные поля: **идентификатор запроса** (`request_id`), **время** записи, **HTTP-метод**, **путь**, **код ответа**, **время обработки** (`latency_ms`), **пользователь** (`user_id`, у нас ещё `role`), если запрос авторизован. Полезно также: IP клиента, размер ответа, версия сервиса. Формат — JSON или `key=value`, чтобы записи можно было искать и фильтровать машинно.

Запрещено логировать: **пароли** (тело запросов `/auth/register`, `/auth/login`), **токены** и заголовок **`Authorization`**, cookie сессий, **секреты** (`JWT_SECRET`, пароль БД, строки подключения), хеши паролей, платёжные данные, а также избыточные персональные данные (паспорт, водительское удостоверение). Журналы хранятся дольше и доступны большему кругу людей, чем БД, — утечка из журнала равна утечке секрета. Поэтому мы пишем только путь, без строки запроса (`?…`), заголовков и тела.

### 8.4 Каким образом идентификатор запроса (X-Request-ID) помогает диагностировать инциденты в работающем серверном приложении?

Промежуточное ПО присваивает каждому запросу UUID (или берёт `X-Request-ID` от клиента или балансировщика), возвращает его в заголовке ответа и в теле ошибки (`requestId`) и подставляет в каждую строку журнала, относящуюся к этому запросу. При инциденте пользователь или фронтенд сообщает `requestId` из ответа с ошибкой — по нему в журнале сразу находятся все записи этого запроса среди тысяч других: строка access log (метод, путь, статус, время, пользователь), причина отказа (`403 ROLE_FORBIDDEN`) или полный стек исключения для 500, хотя клиенту показано только общее сообщение. Если идентификатор передаётся дальше в другие сервисы, по нему восстанавливается вся цепочка вызовов. Без него пришлось бы сопоставлять записи по времени и угадывать.

### 8.5 Что означает воспроизводимость сборки (reproducible build) и какие файлы в репозитории обеспечивают запуск проекта с нуля?

Воспроизводимость — любой человек на любой машине из одного и того же коммита получает одинаково работающее приложение одной командой, без ручных шагов и знаний «из головы». Для этого всё нужное описано в репозитории, а версии зафиксированы.

У нас это обеспечивают:
- `Dockerfile` — образ на фиксированной версии `python:3.12-slim`, многоэтапная сборка;
- `requirements.txt`, `requirements-dev.txt` — точные версии зависимостей (`==`);
- `docker-compose.yml` — сервисы `db` (postgres:16-alpine), `migrate` (migrate v4.18.1), `app`, порядок запуска через healthcheck и `depends_on`;
- `migrations/` — схема БД, справочники и стартовые данные как версионируемый код, применяются автоматически;
- `.env.example` — все переменные окружения с описанием (сам `.env` с секретами в Git не попадает);
- `.dockerignore`, `.gitignore` — в образ и репозиторий не попадают кеши, `.venv`, `.env`;
- `README.md` — инструкция: `cp .env.example .env` → задать пароли → `docker compose up --build -d`;
- `scripts/test.sh` — все тесты одной командой.

Проверено в П1: `docker compose down -v && docker compose up --build -d` поднимает рабочий сервис с пустого тома.

### 8.6 Опишите полный путь прохождения защищённого POST-запроса в вашем приложении через все слои архитектуры (от HTTP-сервера до PostgreSQL и обратно).

На примере `POST /api/v1/rentals` с токеном водителя:

1. **uvicorn** принимает TCP-соединение и передаёт запрос приложению FastAPI.
2. **Промежуточное ПО `request_id`** присваивает запросу UUID и кладёт его в контекст журнала.
3. **Промежуточное ПО журнала** засекает время начала.
4. **Маршрутизация** находит обработчик `create_rental`; выполняются зависимости:
   - `get_current_user` проверяет `Authorization: Bearer`, подпись и срок JWT и кладёт `Actor(user_id, role)` в `request.state` (иначе 401);
   - `require_roles(DRIVER)` проверяет роль (иначе 403);
   - тело разбирается в DTO `RentalCreateRequest` (Pydantic): обязательность, форматы, диапазоны, запрет лишних полей (иначе 400);
   - собирается `RentalService` с фабрикой Unit of Work.
5. **Обработчик** вызывает `service.reserve(driver_id=actor.user_id, …)` — водитель берётся из токена.
6. **Сервис** открывает транзакцию (Unit of Work), проверяет водителя (существует, не заблокирован), блокирует автомобиль `SELECT … FOR UPDATE`, проверяет статус и парковку, создаёт аренду и переводит автомобиль в RESERVED.
7. **Репозитории** выполняют параметризованный SQL через соединение из пула psycopg; ошибки PostgreSQL (уникальный индекс «одна открытая аренда») переводятся в доменные (`AlreadyExistsError`).
8. **PostgreSQL** проверяет ограничения и фиксирует транзакцию (`COMMIT`); при любой ошибке — `ROLLBACK`, изменения не сохраняются.
9. **Обратно:** сервис возвращает доменный объект `Rental`, обработчик превращает его в `RentalResponse`, ставит `201` и `Location`. Если на любом шаге брошена доменная ошибка, централизованный обработчик превращает её в единый JSON с кодом (400/401/403/404/409, для прочих — 500).
10. **Промежуточное ПО журнала** пишет запись `method=POST path=/api/v1/rentals status=201 latency_ms=… user_id=… role=DRIVER`, **`request_id`** добавляет заголовок `X-Request-ID`, uvicorn отправляет ответ.

### 8.7 Какие узкие места или ограничения есть у вашей текущей реализации и как их можно улучшить при дальнейшем развитии продукта?

- **Реализована не вся предметная область.** Нет начала и завершения поездки, расчёта стоимости, депозитов, платежей, тарифов и инцидентов через API (таблицы есть). Следующий шаг — эндпоинты `start`/`finish` с расчётом по тарифу и двухстадийной блокировкой депозита.
- **Истёкшие брони не освобождаются сами.** Автомобиль остаётся RESERVED, пока бронь не отменят. Нужна фоновая задача (Celery или планировщик), которая переводит истёкшие брони в EXPIRED.
- **Только access-токен без отзыва.** Выход из системы и блокировка пользователя не аннулируют выданный токен до истечения `exp`. Улучшение — короткий access-токен + refresh-токен с хранением и отзывом; при блокировке проверять статус пользователя.
- **Нет ограничения частоты запросов.** Вход можно перебирать (bcrypt замедляет, но не останавливает). Нужен rate limiting по IP и email и временная блокировка после серии неудач.
- **Синхронный код и один процесс.** Обработчики синхронные, uvicorn запущен одним воркером. Для нагрузки — несколько воркеров (gunicorn + uvicorn) или асинхронный драйвер, кеш справочников (Redis).
- **Наблюдаемость базовая.** Журнал в текстовом формате `key=value` в stdout. Улучшение — JSON-логи и сбор в ELK или Loki, метрики Prometheus (время ответа, ошибки, размер пула), трассировка OpenTelemetry.
- **Нет CI.** Тесты и линтер запускаются вручную. Нужен конвейер (GitHub Actions), который на каждый коммит поднимает PostgreSQL, применяет миграции и запускает `scripts/test.sh` и `ruff`.
