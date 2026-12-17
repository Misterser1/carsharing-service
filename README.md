# Carsharing / Rental API — сервис аренды автомобилей

Сквозной проект по дисциплине **«Разработка серверных приложений»**.
Вариант 5 — *Сервис аренды автомобилей (Carsharing / Rental API)*.

> **Студент:** ___________________  **Группа:** ___________

Серверное приложение для краткосрочной аренды автомобилей: водитель находит свободное авто на карте, бронирует его с блокировкой депозита, начинает и завершает поездку; система учитывает пробег и уровень топлива, рассчитывает стоимость и списывает оплату. Оператор автопарка управляет автомобилями, тарифами, верифицирует водителей и разбирает инциденты.

**Что умеет API сейчас:** регистрация и вход по JWT (роли `DRIVER`, `OPERATOR`, `ADMIN`), управление автопарком (CRUD автомобилей — персонал), бронирование автомобиля водителем и отмена брони с проверкой бизнес-правил и владения, проверка состояния `/api/v1/health` с запросом к PostgreSQL, журнал всех запросов с `request_id`.

**Стек:** Python 3.12, FastAPI, Pydantic 2, psycopg 3 (пул соединений, без ORM), PostgreSQL 16, golang-migrate, PyJWT + bcrypt, pytest, ruff, Docker Compose.

**Архитектура:** слои `api → services → repositories` ([подробнее](#слои-и-правило-зависимостей)); предметная область, роли, use cases, C4 и схема БД в 3НФ — в [ARCHITECTURE.md](ARCHITECTURE.md); контракт API — [openapi.yaml](openapi.yaml).

## Быстрый старт с нуля

Нужны Git, Docker Engine 24+ с плагином Compose v2. Python на хост-машине не нужен.

```bash
git clone https://github.com/Misterser1/carsharing-service.git && cd carsharing-service
cp .env.example .env
# в .env задайте DB_PASSWORD (латинские буквы и цифры) и JWT_SECRET (не короче 32 символов):
#   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build -d         # db → migrate (все миграции) → app; ждёт healthcheck БД
docker compose ps -a                 # db и app: healthy, migrate: Exited (0)
curl http://localhost:8080/api/v1/health    # 200 {"status":"UP","db":"UP",...}

# администратор (водители регистрируются сами через API); пароль спросит с клавиатуры
docker compose exec app python -m app.cli create-user \
  --email admin@example.com --phone +79990000001 --full-name "Администратор" --role ADMIN
```

Swagger UI — http://localhost:8080/docs. Миграции создают справочники (классы и модели автомобилей), три парковки (`location_id` 1–3) и тарифы (`tariff_id` 1–4) — этого достаточно, чтобы сразу пройти сценарий из [примеров запросов](#примеры-запросов).

Все тесты одной командой (поднимает БД, готовит базу `carsharing_test`, запускает pytest; нужен Python 3.12 и `pip install -r requirements-dev.txt`):

```bash
bash scripts/test.sh
```

## Статус работ

| № | Лабораторная работа | Статус | Результат |
|---|---|---|---|
| 1 | Проектирование архитектуры серверного приложения и предметной области | ✅ выполнена | [ARCHITECTURE.md](ARCHITECTURE.md) |
| 2 | Проектирование REST API и спецификация OpenAPI 3.0 | ✅ выполнена | [openapi.yaml](openapi.yaml), раздел [REST API Specs](ARCHITECTURE.md#4-rest-api-specs-openapi) |
| 3 | Базовый каркас приложения, Clean / Layered Architecture, настройка окружения | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab3.md), [app/](app/), [tests/](tests/), [.env.example](.env.example) |
| 4 | Контейнеризация приложения с Docker, оптимальный Dockerfile | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab4.md), [Dockerfile](Dockerfile), [.dockerignore](.dockerignore) |
| 5 | Интеграция с PostgreSQL, миграции схемы БД, Docker Compose | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab5.md), [migrations/](migrations/), [docker-compose.yml](docker-compose.yml) |
| 6 | Слой доступа к данным (паттерн Repository) | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab6.md), [app/repositories/](app/repositories/), [tests/integration/](tests/integration/) |
| 7 | Слой бизнес-логики (Service Layer) и CRUD-операции REST API | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab7.md), раздел [ЛР 7](#лр-7), [app/services/](app/services/) |
| 8 | Валидация входных данных и централизованная обработка ошибок | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab8.md), раздел [ЛР 8](#лр-8), [app/api/errors.py](app/api/errors.py) |
| 9 | Аутентификация и авторизация (JWT, RBAC) | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab9.md), раздел [ЛР 9](#лр-9), [app/api/auth.py](app/api/auth.py) |
| 10 | Тестирование API, эксплуатационная готовность и финальная сборка | ✅ выполнена | [Отчёт и ответы на вопросы](docs/lab10.md), раздел [ЛР 10](#лр-10), [tests/integration/test_e2e_api.py](tests/integration/test_e2e_api.py) |

## Структура репозитория

```
.
├── README.md                 # описание репозитория (этот файл)
├── ARCHITECTURE.md           # архитектурный отчёт: роли, use cases, C4, ERD, 3NF, контрольные вопросы
├── openapi.yaml              # контракт REST API по OpenAPI 3.0 (ЛР2)
├── Dockerfile                # образ приложения: python:3.12-slim, многоэтапная сборка (ЛР4)
├── .dockerignore             # что не попадает в контекст сборки образа (ЛР4)
├── docker-compose.yml        # db (PostgreSQL 16) + migrate (golang-migrate) + app (ЛР5)
├── migrations/               # версионируемые SQL-миграции схемы БД (ЛР5)
│   ├── 000001_init_schema.up.sql / .down.sql     # таблицы, ENUM, ограничения, индексы
│   ├── 000002_reference_data.up.sql / .down.sql  # справочники: классы, опции, модели (ЛР6)
│   └── 000003_initial_data.up.sql / .down.sql    # стартовые парковки и тарифы (ЛР10)
├── scripts/
│   ├── prepare_test_db.sh    # тестовая БД для интеграционных тестов (ЛР6)
│   └── test.sh               # все тесты одной командой (ЛР10)
├── app/                      # серверное приложение (ЛР3)
│   ├── main.py               # сборка FastAPI: настройки, middleware, обработчики ошибок, роутеры
│   ├── __main__.py           # запуск через `python -m app`
│   ├── cli.py                # служебные команды: создание OPERATOR / ADMIN (ЛР9)
│   ├── api/                  # HTTP-слой: роутеры, DI, формат ошибок, request_id, JWT и роли
│   │   └── v1/               # эндпоинты /api/v1/...
│   ├── services/             # бизнес-логика: автопарк, бронирование в одной транзакции
│   ├── repositories/         # интерфейсы репозиториев (ЛР6)
│   │   └── postgres/         # реализации на PostgreSQL, перевод ошибок СУБД, Unit of Work
│   ├── domain/               # доменные модели и доменные ошибки
│   ├── schemas/              # Pydantic-схемы запросов и ответов
│   └── core/                 # конфигурация (env), пул соединений, логирование, bcrypt и JWT
├── tests/                    # pytest: модульные (сервисы, HTTP — без БД), integration/ (репозитории, сквозной сценарий)
├── requirements.txt          # зависимости приложения
├── requirements-dev.txt      # + зависимости для тестов и линтера
├── pyproject.toml            # настройки pytest и ruff
├── .env.example              # пример переменных окружения (копируется в .env)
├── db/
│   └── schema.sql            # DDL из ЛР1 (снимок проектирования; актуальная схема — migrations/)
└── docs/
    ├── lab3.md               # отчёт ЛР3: структура, окружение, демонстрация, контрольные вопросы
    ├── lab4.md               # отчёт ЛР4: Dockerfile, сборка и запуск контейнера, контрольные вопросы
    ├── lab5.md               # отчёт ЛР5: миграции, Docker Compose, проверка, контрольные вопросы
    ├── lab6.md               # отчёт ЛР6: репозитории, ошибки СУБД, интеграционные тесты, вопросы
    ├── lab7.md … lab10.md    # отчёты ЛР7–ЛР10 с приёмочными проверками и ответами на вопросы
    └── diagrams/
        ├── c4-context.puml   # C4 Level 1 — System Context (PlantUML + C4-PlantUML)
        ├── c4-container.puml # C4 Level 2 — Container
        ├── use-cases.puml    # диаграмма вариантов использования
        ├── erd.mmd           # ER-диаграмма (Mermaid)
        ├── erd.dbml          # ER-диаграмма для dbdiagram.io
        ├── rental-flow.mmd   # sequence: жизненный цикл аренды с депозитом
        ├── vehicle-states.mmd, rental-states.mmd   # диаграммы состояний
        ├── *.png, *.svg      # экспортированные изображения
        └── render.sh / render.ps1                  # перегенерация изображений через kroki.io
```

## Запуск приложения

### Всё окружение в Docker Compose (основной способ)

Нужны Docker Engine 24+ и плагин Docker Compose v2.

```bash
cp .env.example .env                 # задайте свои DB_PASSWORD и JWT_SECRET
docker compose up --build -d         # db → migrate (применяет миграции) → app
docker compose ps -a                 # db: healthy, migrate: Exited (0), app: Up
```

- API: http://localhost:8080
- Swagger UI: http://localhost:8080/docs (ReDoc — `/redoc`)
- Проверка: `curl http://localhost:8080/api/v1/health` → `200`, `"status":"UP","db":"UP"`; если остановить БД (`docker compose stop db`) → `503`, `"DOWN"`, контейнер `app` становится `unhealthy`

Миграции применяются автоматически при каждом `docker compose up`. Откат и повторное применение:

```bash
docker compose run --rm migrate down 1
docker compose run --rm migrate up
```

`docker compose down` удаляет контейнеры, данные остаются в томе `pgdata`; `docker compose down -v` удаляет и том (полный сброс учебной БД).

### Приложение на хост-машине (для разработки)

Нужен Python 3.12+. База поднимается в Docker, приложение запускается локально с автоперезагрузкой:

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                 # Windows: copy .env.example .env
docker compose up -d db migrate      # только БД и миграции
python -m app                        # DB_HOST=localhost из .env
```

Тесты и линтер:

```bash
bash scripts/test.sh                 # все тесты: модульные, HTTP, интеграционные, сквозной сценарий
pytest                               # только тесты без БД (интеграционные пропускаются)
ruff check .
```

`scripts/test.sh` создаёт отдельную базу `carsharing_test` в контейнере `db` (рабочую базу тесты не трогают), применяет к ней миграции и запускает pytest с `TEST_DATABASE_URL`. Аргументы передаются в pytest: `bash scripts/test.sh -k e2e -v`.

Приложение не стартует без обязательных переменных `DB_*` (пишет, каких не хватает) и без доступной БД (10 попыток подключения с растущей паузой).

### Слои и правило зависимостей

```
HTTP-запрос
   │
   ▼
api/         роутеры: разбор запроса, валидация схем, коды ответа        ← знает про HTTP
   │  вызывает
   ▼
services/    бизнес-правила: допустимые переходы статусов,                ← не знает про HTTP и БД
   │         запрет списания авто в аренде, бронирование
   │  через интерфейс VehicleRepository
   ▼
repositories/ PostgresVehicleRepository: SQL, перевод ошибок СУБД          ← знает про хранилище
```

- Зависимости направлены только вниз: `api → services → repositories`. Сервис получает репозиторий через конструктор (`VehicleService(repository)`), а не создаёт его сам, поэтому хранилище меняется без правок бизнес-логики.
- Сервисы и репозитории бросают доменные ошибки из `app/domain/errors.py` (`NotFoundError`, `AlreadyExistsError`, `ConflictError`, `InvalidInputError`), а API-слой переводит их в HTTP-коды 404 / 409 / 409 / 400 и единый ответ `ErrorResponse` из спецификации.
- Связывание слоёв — в `app/main.py` (репозиторий создаётся с пулом соединений) и `app/api/deps.py` через `Depends` FastAPI; в модульных тестах сервису передаётся репозиторий в памяти с тем же интерфейсом.

### Переменные окружения

Настройки читаются модулем `app/core/config.py` из переменных окружения и из файла `.env` (переменные окружения важнее). Файл `.env` в git не попадает, в репозитории лежит шаблон [.env.example](.env.example).

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `APP_NAME` | `Carsharing Rental API` | Название сервиса в `/api/v1/health` |
| `APP_ENV` | `development` | Окружение: `development`, `test`, `production`. В `production` отключены `/docs`, `/redoc`, `/openapi.json` |
| `APP_VERSION` | `1.0.0` | Версия в `/api/v1/health` и в OpenAPI |
| `APP_DEBUG` | `false` | Режим отладки FastAPI |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `HTTP_HOST` | `0.0.0.0` | Адрес HTTP-сервера |
| `HTTP_PORT` | `8080` | Порт HTTP-сервера (в Docker Compose — порт на хост-машине) |
| `HTTP_RELOAD` | `false` | Автоперезагрузка при изменении кода (в `.env.example` включена для локальной разработки) |
| `CORS_ORIGINS` | — | Разрешённые источники для CORS через запятую |
| `DB_HOST` | **обязательная** | Адрес PostgreSQL: `localhost` для запуска с хоста, `db` внутри Docker Compose |
| `DB_PORT` | `5432` | Порт PostgreSQL |
| `DB_USER` | **обязательная** | Пользователь БД |
| `DB_PASSWORD` | **обязательная** | Пароль БД: только латинские буквы и цифры (подставляется в URL для migrate) |
| `DB_NAME` | **обязательная** | Имя базы данных |
| `DB_MAX_CONNS` | `10` | Максимальный размер пула соединений |
| `DB_CONNECT_ATTEMPTS` | `10` | Число попыток подключения к БД при старте |
| `DB_HOST_PORT` | `5432` | Только для Docker Compose: порт PostgreSQL на хост-машине |
| `JWT_SECRET` | **обязательная** | Секрет подписи JWT (HS256), не короче 32 символов; у каждого окружения свой, в git не хранится |
| `JWT_TTL` | `3600` | Срок жизни access-токена, секунд (60–86400) |
| `NEW_USER_PASSWORD` | — | Только для `python -m app.cli create-user`: пароль без ввода с клавиатуры |
| `TEST_DATABASE_URL` | — | Только для тестов: строка подключения к базе `*_test`; задаёт `scripts/test.sh` |

## ЛР 7

Сервисный слой и CRUD: автомобили — полный CRUD, аренды — бронирование, чтение и отмена с бизнес-правилами.

Запуск приложения вместе с БД:

```bash
cp .env.example .env                 # один раз; задайте DB_PASSWORD
docker compose up --build
```

Запуск тестов (модульные тесты сервисов и API — без БД и веб-сервера):

```bash
pytest
```

| Метод | Путь | Успех | Ошибки |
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

Бизнес-правила бронирования — в начале [app/services/rental_service.py](app/services/rental_service.py); ошибки предметной области переводятся в коды ответа в одном месте — [app/api/errors.py](app/api/errors.py). С ЛР 9 водитель аренды берётся из JWT, а не из тела запроса.

## ЛР 8

Валидация входных данных и централизованная обработка ошибок.

- **Валидация** описана декларативно в DTO ([app/schemas/](app/schemas/), Pydantic): обязательность, длина строк, диапазоны, форматы (UUID, VIN, госномер), связь полей (`latitude` и `longitude` только вместе); правила не слабее ограничений БД. Проверяются параметры запроса (`limit` 1–100, `offset` ≥ 0) и формат `id` в пути; неизвестные поля и неверный JSON отклоняются.
- **Все ошибки** обрабатываются в одном месте — [app/api/errors.py](app/api/errors.py); обработчики HTTP ответы об ошибках не формируют.
- **Идентификатор запроса** присваивает промежуточное ПО ([app/api/middleware.py](app/api/middleware.py)): он есть в заголовке `X-Request-ID` каждого ответа, в теле ошибки и в каждой строке журнала (`[request_id=…]`).

Формат ответа об ошибке (схема `Error` в [openapi.yaml](openapi.yaml)):

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Ошибка валидации запроса",
    "details": [{"field": "year", "issue": "Input should be less than or equal to 2100"}],
    "requestId": "8f9e3c1a-…",
    "timestamp": "2026-12-03T10:00:00Z"
  }
}
```

| Код | Статус | Когда |
|---|---|---|
| `VALIDATION_ERROR` | 400 | Нарушены правила DTO, параметров запроса или пути |
| `MALFORMED_JSON` | 400 | Синтаксическая ошибка JSON, неверный тип значения, неизвестное поле |
| `INVALID_INPUT` | 400 | Нарушено бизнес-правило сервиса |
| `NOT_FOUND` | 404 | Ресурс не найден или неизвестный путь |
| `CONFLICT` | 409 | Конфликт: дубликат, ресурс занят, недопустимое состояние |
| `INTERNAL_ERROR` | 500 | Непредвиденная ошибка; клиенту — только общее сообщение, подробности — в журнале по `requestId` |
| `METHOD_NOT_ALLOWED`, `UNSUPPORTED_MEDIA_TYPE` | 405, 415 | Прочие ошибки фреймворка |

Запуск тестов (тесты ошибок на уровне HTTP — [tests/test_errors.py](tests/test_errors.py), без БД):

```bash
pytest
```

## ЛР 9

Аутентификация (JWT) и авторизация (роли и владение ресурсом).

- **Пароли** хранятся только как bcrypt-хеш (cost 12, у каждого хеша своя соль) — [app/core/security.py](app/core/security.py). Ни пароль, ни хеш не попадают в ответы API и в журнал.
- **Вход** `POST /api/v1/auth/login` выдаёт access-токен JWT (HS256, секрет `JWT_SECRET`, срок `JWT_TTL`). Claims: `sub` — id пользователя, `role`, `iat`, `exp`. При неверном email или пароле — одно и то же сообщение «Неверный email или пароль».
- **Проверка токена** — зависимость `get_current_user` ([app/api/auth.py](app/api/auth.py)), подключённая к роутерам `/vehicles` и `/rentals` целиком: проверяет `Authorization: Bearer …`, подпись и срок, кладёт `userId` и `role` в контекст запроса. Роль проверяет `require_roles(...)`, владение арендой — сервис ([app/services/rental_service.py](app/services/rental_service.py), правило R9).

| Роль | Кто | Как появляется |
|---|---|---|
| `DRIVER` | Водитель | Сам: `POST /api/v1/auth/register` (роль при регистрации задать нельзя) |
| `OPERATOR` | Оператор автопарка | Командой `python -m app.cli create-user --role OPERATOR` |
| `ADMIN` | Администратор | Командой `python -m app.cli create-user --role ADMIN` |

Матрица доступа:

| Метод и путь | Аутентификация | Роли | Владение |
|---|---|---|---|
| `GET /health`, `GET /api/v1/health` | — | все | — |
| `POST /api/v1/auth/register`, `POST /api/v1/auth/login` | — | все | — |
| `GET /api/v1/me` | JWT | любая | только свой профиль |
| `GET /api/v1/vehicles`, `GET /api/v1/vehicles/{id}` | JWT | любая | — |
| `POST`, `PUT`, `PATCH`, `DELETE /api/v1/vehicles…` | JWT | `OPERATOR`, `ADMIN` | — |
| `POST /api/v1/rentals` | JWT | `DRIVER` | водитель = пользователь из токена |
| `GET /api/v1/rentals/{id}`, `POST /api/v1/rentals/{id}/cancel` | JWT | любая | `DRIVER` — только своя аренда; `OPERATOR`, `ADMIN` — любая |

| Код | Статус | Когда |
|---|---|---|
| `UNAUTHORIZED` | 401 | Нет заголовка `Authorization`, токен неверен или истёк, неверный email или пароль. В ответе заголовок `WWW-Authenticate: Bearer` |
| `FORBIDDEN` | 403 | Пользователь известен, но роль не позволяет действие или аренда чужая |
| `CONFLICT` | 409 | Email или телефон уже зарегистрирован |

Пример: регистрация, вход и запрос с токеном.

```bash
API=http://localhost:8080/api/v1
curl -s -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"email":"anna@example.com","phone":"+79161112233","password":"anna-pass-2026","full_name":"Анна"}'
TOKEN=$(curl -s -X POST $API/auth/login -H "Content-Type: application/json" \
  -d '{"email":"anna@example.com","password":"anna-pass-2026"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
curl -s $API/vehicles -H "Authorization: Bearer $TOKEN"
```

Создать оператора или администратора (пароль спрашивается с клавиатуры):

```bash
docker compose exec app python -m app.cli create-user \
  --email admin@example.com --phone +79990000001 --full-name "Администратор" --role ADMIN
```

Тесты безопасности (401, 403, вход, регистрация, подделка токена) — [tests/test_auth.py](tests/test_auth.py), запускаются вместе с остальными: `pytest`.

## ЛР 10

Тестирование API, наблюдаемость и финальная сборка.

- **Health check** `GET /api/v1/health` (и `/health`) выполняет `SELECT 1` через пул соединений (не дольше 2 с): БД доступна — `200 {"status":"UP","db":"UP"}`, нет — `503 {"status":"DOWN","db":"DOWN"}`. По нему Docker помечает контейнер `app` как `healthy`/`unhealthy` (healthcheck в [docker-compose.yml](docker-compose.yml) у `app` и `db`).
- **Журнал запросов** — промежуточное ПО `register_access_log` ([app/api/middleware.py](app/api/middleware.py)): одна запись `key=value` на каждый запрос — `request_id`, метод, путь, статус, время обработки, пользователь. Строка запроса, заголовки (в том числе `Authorization`) и тело (пароли) не пишутся. Встроенный журнал uvicorn отключён, чтобы не было дублей.

```
INFO [request_id=99f0f0b1-…] app.access: method=POST path=/api/v1/rentals status=201 latency_ms=32.4 user_id=cd2e7e98-… role=DRIVER
```

- **Тесты:** модульные тесты сервисов ([tests/test_rental_service.py](tests/test_rental_service.py), [tests/test_vehicle_service.py](tests/test_vehicle_service.py)); HTTP-тесты ошибок, безопасности и журнала; интеграционные тесты репозиториев; **сквозной сценарий** [tests/integration/test_e2e_api.py](tests/integration/test_e2e_api.py) — регистрация → вход → создание автомобиля → список и карточка → бронирование → конфликты → отмена → списание на настоящей PostgreSQL; [tests/test_openapi.py](tests/test_openapi.py) проверяет, что `openapi.yaml` валиден и совпадает с кодом (операции, коды ответов, поля DTO). Запуск: `bash scripts/test.sh`.

### Примеры запросов

```bash
API=http://localhost:8080/api/v1
JSON="Content-Type: application/json"
token() { curl -s -X POST $API/auth/login -H "$JSON" -d "{\"email\":\"$1\",\"password\":\"$2\"}" \
          | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])"; }

# водитель регистрируется и входит
curl -s -X POST $API/auth/register -H "$JSON" \
  -d '{"email":"anna@example.com","phone":"+79161112233","password":"anna-pass-2026","full_name":"Анна"}'
DRIVER=$(token anna@example.com anna-pass-2026)
ADMIN=$(token admin@example.com '<пароль администратора>')

# администратор добавляет автомобиль (Kia Rio, парковка 1)
curl -s -X POST $API/vehicles -H "$JSON" -H "Authorization: Bearer $ADMIN" \
  -d '{"model_id":1,"location_id":1,"plate_number":"A001AA777","vin":"XW8ZZZ61ZJG000001","year":2024,"color":"белый"}'

# водитель смотрит свободные автомобили и бронирует один (водитель — из токена)
curl -s "$API/vehicles?status=AVAILABLE" -H "Authorization: Bearer $DRIVER"
curl -s -X POST $API/rentals -H "$JSON" -H "Authorization: Bearer $DRIVER" \
  -d '{"vehicle_id":"<id автомобиля>","tariff_id":1,"start_location_id":1}'
curl -s -X POST $API/rentals/<id аренды>/cancel -H "Authorization: Bearer $DRIVER"

curl -s $API/health                  # состояние сервиса и БД
docker compose logs --tail=20 app    # журнал запросов
```

## Ключевые архитектурные решения

- **Стек:** Python 3.12 + FastAPI (Backend API), Celery (фоновый воркер), PostgreSQL 16, Redis 7, RabbitMQ, S3/MinIO. Клиенты — React Native (водитель) и React SPA (оператор).
- **Стиль:** модульный монолит — один API-процесс со слоями `api → services → repositories` и отдельный воркер для платежей, уведомлений и телематики.
- **Данные:** 15 таблиц в 3НФ; статусы авто / аренды / депозита — конечные автоматы; защита от двойного бронирования — TTL-лок в Redis + частичный уникальный индекс в PostgreSQL.
- **Депозит:** двухстадийные платежи (hold → release / capture) через платёжный шлюз, отдельная сущность `deposit_holds`.

Подробности — в [ARCHITECTURE.md](ARCHITECTURE.md).

## Как посмотреть диаграммы

- Готовые изображения лежат в [docs/diagrams/](docs/diagrams/) и вставлены в `ARCHITECTURE.md`.
- Mermaid-диаграммы (`*.mmd`) GitHub рендерит прямо в Markdown; их также можно открыть на [mermaid.live](https://mermaid.live).
- PlantUML (`*.puml`) — на [plantuml.com/plantuml](https://www.plantuml.com/plantuml/uml/) или в IDE-плагине PlantUML.
- DBML (`erd.dbml`) — импорт в [dbdiagram.io](https://dbdiagram.io) (Import → From DBML).

Перегенерировать PNG/SVG после правки исходников (нужен доступ в интернет, используется публичный сервис [kroki.io](https://kroki.io)):

```bash
bash docs/diagrams/render.sh                                     # Linux / macOS / Git Bash
powershell -ExecutionPolicy Bypass -File docs\diagrams\render.ps1  # Windows PowerShell
```

## Схема БД и миграции

Схема ведётся версионируемыми миграциями в [migrations/](migrations/) (формат [golang-migrate](https://github.com/golang-migrate/migrate)): `000001_init_schema` создаёт 13 ENUM-типов и 15 таблиц по ERD из ЛР1 с первичными и внешними ключами (правила `ON DELETE` выбраны явно и описаны в начале файла), `NOT NULL`, `UNIQUE`, `CHECK` и индексами на всех столбцах внешних ключей; `000002_reference_data` заполняет справочники классов автомобилей, опций оснащения и моделей. Миграции применяет сервис `migrate` при `docker compose up`, номер применённой версии хранится в таблице `schema_migrations`.

[db/schema.sql](db/schema.sql) — исходный DDL из ЛР1, оставлен как артефакт проектирования.
