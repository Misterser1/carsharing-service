# Лабораторная работа № 9

**Аутентификация и авторизация (JWT, RBAC)**

| | |
|---|---|
| Дисциплина | «Разработка серверных приложений» |
| Вариант | 5 — Сервис аренды автомобилей (Carsharing / Rental API) |
| Студент | ___________________ |
| Группа | ___________ |
| Репозиторий | https://github.com/Misterser1/carsharing-service, тег `lab9` |

## 1. Цель работы

Научиться защищать REST API: хранить пароли в виде стойких хешей, выдавать и проверять JWT-токены, разграничивать доступ по ролям пользователей (RBAC) и проверять, что пользователь работает только со своими ресурсами.

Стек: bcrypt (хеширование паролей), PyJWT (HS256), зависимость FastAPI `HTTPBearer` для проверки заголовка `Authorization`.

## 2. Что сделано

| Требование | Где в проекте |
|---|---|
| A1. `JWT_SECRET` и `JWT_TTL` — из окружения; секрета нет в коде, в `.env.example` — шаблон | [app/core/config.py](../app/core/config.py) (секрет обязателен, не короче 32 символов), [.env.example](../.env.example), [docker-compose.yml](../docker-compose.yml) |
| A2. `POST /api/v1/auth/register`: валидация, уникальность email (409), bcrypt-хеш, 201 без пароля | [app/api/v1/auth.py](../app/api/v1/auth.py), [app/schemas/auth.py](../app/schemas/auth.py), [app/services/auth_service.py](../app/services/auth_service.py) |
| A3. `POST /api/v1/auth/login`: JWT с `userId` (`sub`) и `role`; при ошибке — 401 с общим сообщением | [app/services/auth_service.py](../app/services/auth_service.py), [app/core/security.py](../app/core/security.py) |
| A4. Компонент, проверяющий `Authorization: Bearer`, подпись и срок токена и кладущий `userId`, `role` в контекст запроса | `get_current_user` в [app/api/auth.py](../app/api/auth.py) |
| A5. Публичные — только `/health`, `/auth/register`, `/auth/login`; остальное — 401 без токена | [app/api/v1/router.py](../app/api/v1/router.py): `dependencies=[Depends(get_current_user)]` у роутеров `/vehicles`, `/rentals` |
| A6. RBAC: управление автопарком — только `OPERATOR`/`ADMIN`, иначе 403 | `require_roles(...)` в [app/api/auth.py](../app/api/auth.py), [app/api/v1/vehicles.py](../app/api/v1/vehicles.py) |
| A7. Владение: водитель видит и отменяет только свои аренды (403 для чужих), персонал — любые | `_check_access` в [app/services/rental_service.py](../app/services/rental_service.py) (правило R9) |
| A8. Не менее четырёх HTTP-тестов | [tests/test_auth.py](../tests/test_auth.py): 17 тестов (вход, регистрация, 401, 403, подделка токена) |

Дополнительно: водитель аренды теперь берётся из токена — поле `driver_id` из тела `POST /rentals` убрано; учётные записи персонала создаются только командой `python -m app.cli create-user` (через API роль назначить себе нельзя). В OpenAPI ([openapi.yaml](../openapi.yaml)) описана схема `bearerAuth` и ответы 401, 403 у защищённых операций.

## 3. Матрица доступа

Роли варианта: `DRIVER` — водитель, `OPERATOR` — оператор автопарка, `ADMIN` — администратор.

| Метод и путь | Аутентификация | Разрешённые роли | Проверка владения |
|---|---|---|---|
| `GET /health`, `GET /api/v1/health` | нет | все | — |
| `POST /api/v1/auth/register` | нет | все (создаётся `DRIVER`) | — |
| `POST /api/v1/auth/login` | нет | все | — |
| `GET /api/v1/me` | JWT | любая | только свой профиль (id из токена) |
| `GET /api/v1/vehicles`, `GET /api/v1/vehicles/{id}` | JWT | любая | — |
| `POST /api/v1/vehicles` | JWT | `OPERATOR`, `ADMIN` | — |
| `PUT`, `PATCH`, `DELETE /api/v1/vehicles/{id}` | JWT | `OPERATOR`, `ADMIN` | — |
| `POST /api/v1/rentals` | JWT | `DRIVER` | водитель = пользователь из токена |
| `GET /api/v1/rentals/{id}` | JWT | любая | `DRIVER` — только своя; `OPERATOR`, `ADMIN` — любая |
| `POST /api/v1/rentals/{id}/cancel` | JWT | любая | `DRIVER` — только своя; `OPERATOR`, `ADMIN` — любая |

## 4. Коды ошибок

Формат — единый из ЛР8: `{"error": {code, message, details?, requestId, timestamp}}`. Новые доменные ошибки `UnauthorizedError` и `ForbiddenError` переводятся в коды ответа в том же обработчике ([app/api/errors.py](../app/api/errors.py)).

| Код | Статус | Когда | Пример `message` |
|---|---|---|---|
| `UNAUTHORIZED` | 401 | Нет заголовка `Authorization: Bearer`; токен повреждён, подписан другим ключом или истёк; неверный email или пароль при входе. В ответе — заголовок `WWW-Authenticate: Bearer` | «Требуется аутентификация», «Недействительный токен», «Срок действия токена истёк», «Неверный email или пароль» |
| `FORBIDDEN` | 403 | Пользователь известен, но роль не позволяет действие или аренда чужая | «Недостаточно прав для этой операции», «Нет доступа к чужой аренде» |
| `CONFLICT` | 409 | Email или телефон уже зарегистрирован | «Пользователь с таким email уже зарегистрирован» |

Точная причина (`TOKEN_MISSING`, `TOKEN_INVALID`, `TOKEN_EXPIRED`, `INVALID_CREDENTIALS`, `ROLE_FORBIDDEN`, `RENTAL_FORBIDDEN`) пишется в журнал вместе с `request_id`, клиенту отдаётся только код из таблицы.

## 5. Ключевые фрагменты кода

**Хеширование пароля и JWT** — [app/core/security.py](../app/core/security.py):

```python
BCRYPT_ROUNDS = 12  # 2^12 итераций: ~0,3 с на хеш — дорого для перебора, терпимо для входа

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()

def create_access_token(user_id, role, *, secret, ttl_seconds, now=None) -> str:
    now = now or datetime.now(UTC)
    claims = {"sub": str(user_id), "role": str(role), "iat": now,
              "exp": now + timedelta(seconds=ttl_seconds)}
    return jwt.encode(claims, secret, algorithm="HS256")

def decode_access_token(token: str, *, secret: str) -> Actor:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"],
                            options={"require": ["sub", "role", "exp"]})
        return Actor(user_id=UUID(claims["sub"]), role=UserRole(claims["role"]))
    except jwt.ExpiredSignatureError:
        raise UnauthorizedError("TOKEN_EXPIRED", "Срок действия токена истёк") from None
    except (jwt.InvalidTokenError, ValueError):
        raise UnauthorizedError("TOKEN_INVALID", "Недействительный токен") from None
```

Список `algorithms=["HS256"]` задан явно: токен с `"alg": "none"` или другим алгоритмом отклоняется.

**Вход** — [app/services/auth_service.py](../app/services/auth_service.py): пароль сверяется всегда, даже если email не найден (с фиктивным хешем), поэтому ни по сообщению, ни по времени ответа нельзя узнать, зарегистрирован ли email.

```python
def login(self, *, email: str, password: str) -> tuple[str, int]:
    try:
        user = self._users.get_by_email(email.strip().lower())
    except NotFoundError:
        user = None
    password_ok = verify_password(password, user.password_hash if user else None)
    if user is None or not password_ok or user.status == UserStatus.BLOCKED:
        raise UnauthorizedError("INVALID_CREDENTIALS", "Неверный email или пароль")
    token = create_access_token(user.id, user.role, secret=self._jwt_secret,
                                ttl_seconds=self._jwt_ttl, now=self._clock())
    return token, self._jwt_ttl
```

**Проверка токена и ролей** — [app/api/auth.py](../app/api/auth.py):

```python
bearer = HTTPBearer(scheme_name="bearerAuth", auto_error=False)

def get_current_user(request: Request, credentials=Depends(bearer)) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("TOKEN_MISSING", "Требуется аутентификация")
    secret = request.app.state.settings.jwt_secret.get_secret_value()
    actor = decode_access_token(credentials.credentials, secret=secret)
    request.state.user = actor  # контекст запроса: userId и role
    return actor

def require_roles(*roles: UserRole):
    def check(actor: CurrentUser) -> Actor:
        if actor.role not in roles:
            raise ForbiddenError("ROLE_FORBIDDEN", "Недостаточно прав для этой операции")
        return actor
    return check

StaffOnly = Depends(require_roles(UserRole.OPERATOR, UserRole.ADMIN))
```

Подключение к маршрутам — [app/api/v1/vehicles.py](../app/api/v1/vehicles.py):

```python
router = APIRouter(prefix="/vehicles", dependencies=[Depends(get_current_user)])  # весь роутер

@router.post("", status_code=201, dependencies=[StaffOnly])  # + роль
def create_vehicle(...): ...
```

**Владение ресурсом в сервисе** — [app/services/rental_service.py](../app/services/rental_service.py):

```python
def cancel(self, rental_id: UUID, actor: Actor) -> Rental:
    with self._uow_factory() as uow:
        rental = uow.rentals.get_for_update(rental_id)
        _check_access(rental, actor)  # R9 — до любых изменений
        ...

def _check_access(rental: Rental, actor: Actor) -> None:
    if not actor.is_staff and rental.driver_id != actor.user_id:
        raise ForbiddenError("RENTAL_FORBIDDEN", "Нет доступа к чужой аренде")
```

## 6. Тестирование

HTTP-тесты безопасности — [tests/test_auth.py](../tests/test_auth.py) (без БД, `TestClient` и репозитории в памяти); проверки владения на уровне сервиса — в [tests/test_rental_service.py](../tests/test_rental_service.py). Все тесты запускаются одной командой `pytest`.

```
$ pytest tests/test_auth.py -v
tests/test_auth.py::test_password_hash_is_salted_bcrypt PASSED
tests/test_auth.py::test_register_and_login PASSED
tests/test_auth.py::test_register_duplicate_is_409 PASSED
tests/test_auth.py::test_register_validation PASSED
tests/test_auth.py::test_login_failure_is_generic_401[Driver@Example.com-wrong-password] PASSED
tests/test_auth.py::test_login_failure_is_generic_401[nobody@example.com-s3cret-pass] PASSED
tests/test_auth.py::test_protected_endpoint_without_token_is_401[get-/api/v1/vehicles] PASSED
tests/test_auth.py::test_protected_endpoint_without_token_is_401[post-/api/v1/vehicles] PASSED
tests/test_auth.py::test_protected_endpoint_without_token_is_401[post-/api/v1/rentals] PASSED
tests/test_auth.py::test_protected_endpoint_without_token_is_401[get-/api/v1/me] PASSED
tests/test_auth.py::test_public_endpoints_need_no_token PASSED
tests/test_auth.py::test_invalid_tokens_are_401 PASSED
tests/test_auth.py::test_tampered_role_is_401 PASSED
tests/test_auth.py::test_driver_cannot_manage_fleet PASSED
tests/test_auth.py::test_staff_manages_fleet_but_cannot_reserve[OPERATOR] PASSED
tests/test_auth.py::test_staff_manages_fleet_but_cannot_reserve[ADMIN] PASSED
tests/test_auth.py::test_rental_belongs_to_its_driver PASSED
============================== 17 passed in 6.08s ==============================

$ pytest -q        # все тесты, TEST_DATABASE_URL задан — с интеграционными
116 passed in 21.19s
```

`test_invalid_tokens_are_401` проверяет мусорную строку, токен с чужой подписью, истёкший токен и токен с `"alg": "none"`; `test_tampered_role_is_401` — что подмена `"role": "DRIVER"` на `"ADMIN"` в payload ломает подпись.

## 7. Приёмочные проверки

Выполнены на приложении в Docker Compose (`docker compose up --build`), учётные записи `ADMIN` и `OPERATOR` созданы командой `python -m app.cli create-user`.

| № | Проверка | Ожидаемый результат | Фактический результат |
|---|---|---|---|
| П1 | Регистрация (`POST /auth/register`) | 201, данные без `password` и `password_hash` | ✅ 201 Created, `Location: /api/v1/me`; в ответе `id, email, phone, full_name, role: DRIVER, status, created_at`, полей пароля нет. Email сохранён в нижнем регистре. В БД — только хеш `$2b$12$…` |
| П2 | Повторная регистрация с тем же email | 409, `CONFLICT` | ✅ 409, `CONFLICT`, «Пользователь с таким email уже зарегистрирован» (тот же email в другом регистре тоже считается дубликатом) |
| П3 | Вход с неверным паролем | 401, `UNAUTHORIZED`, общее сообщение | ✅ 401, `UNAUTHORIZED`, «Неверный email или пароль», `WWW-Authenticate: Bearer`. Для несуществующего email — тот же ответ |
| П4 | Вход с корректными данными | 200, JWT-токен | ✅ 200, `{"access_token": "eyJ…", "token_type": "Bearer", "expires_in": 3600}`; payload: `sub` (id), `role: DRIVER`, `iat`, `exp` — без пароля и email |
| П5 | Защищённый эндпоинт без `Authorization` | 401, `UNAUTHORIZED` | ✅ 401, `UNAUTHORIZED`, «Требуется аутентификация» |
| П6 | `Authorization: Bearer invalid.token` | 401, `UNAUTHORIZED` | ✅ 401, `UNAUTHORIZED`, «Недействительный токен»; истёкший токен — 401, «Срок действия токена истёк» |
| П7 | `POST /vehicles` с токеном водителя (`DRIVER`) | 403, `FORBIDDEN` | ✅ 403, `FORBIDDEN`, «Недостаточно прав для этой операции» |
| П8 | Тот же запрос с токеном `ADMIN` | 201 | ✅ 201 Created, `Location: /api/v1/vehicles/{id}` |
| П9 | Водитель получает и отменяет чужую аренду | 403, `FORBIDDEN` | ✅ `GET` и `POST …/cancel` — 403, «Нет доступа к чужой аренде»; бронь не изменилась. Владелец и оператор — 200 |

П1:

```
$ curl -i -s -X POST $API/auth/register -H "Content-Type: application/json" \
  -d '{"email":"vera@example.com","phone":"+79165554433","password":"vera-pass-2026","full_name":"Вера Иванова"}'
HTTP/1.1 201 Created
content-type: application/json
location: /api/v1/me
x-request-id: 3d32c363-6545-4877-bb3b-1cc3b2f1fe13

{"id":"c9b81435-759b-4f8c-a308-e6ff89a9acd5","email":"vera@example.com","phone":"+79165554433","full_name":"Вера Иванова","role":"DRIVER","status":"ACTIVE","created_at":"2026-12-17T09:19:16.782951Z"}
```

П5:

```
$ curl -i -s $API/vehicles
HTTP/1.1 401 Unauthorized
x-request-id: bc3d8093-5375-4821-8438-06c96a00604e
www-authenticate: Bearer
content-type: application/json

{"error":{"code":"UNAUTHORIZED","message":"Требуется аутентификация","requestId":"bc3d8093-5375-4821-8438-06c96a00604e","timestamp":"2026-12-17T09:19:16Z"}}
```

П7:

```
$ curl -i -s -X POST $API/vehicles -H "Authorization: Bearer $DRIVER_TOKEN" -H "Content-Type: application/json" \
  -d '{"model_id":1,"location_id":3,"plate_number":"M777MM799","vin":"XW8ZZZ61ZJG777777","year":2025,"color":"синий"}'
HTTP/1.1 403 Forbidden
x-request-id: 886d139b-b380-4d74-9712-6906b2cb5faa
content-type: application/json

{"error":{"code":"FORBIDDEN","message":"Недостаточно прав для этой операции","requestId":"886d139b-b380-4d74-9712-6906b2cb5faa","timestamp":"2026-12-17T09:19:16Z"}}
```

П9 (аренда принадлежит `anna.driver@example.com`, запросы — с токеном `boris@example.com`):

```
$ curl -i -s $API/rentals/$RID -H "Authorization: Bearer $OTHER_DRIVER_TOKEN"
HTTP/1.1 403 Forbidden
content-type: application/json

{"error":{"code":"FORBIDDEN","message":"Нет доступа к чужой аренде","requestId":"5aaa9007-3f18-4e7c-b261-55b82f5f838a","timestamp":"2026-12-17T09:19:16Z"}}
$ curl -i -s -X POST $API/rentals/$RID/cancel -H "Authorization: Bearer $OTHER_DRIVER_TOKEN"
HTTP/1.1 403 Forbidden
content-type: application/json

{"error":{"code":"FORBIDDEN","message":"Нет доступа к чужой аренде","requestId":"1fad463c-aeae-44b7-b891-6c49850be184","timestamp":"2026-12-17T09:19:16Z"}}
```

Журнал приложения — точная причина отказа с тем же `request_id`:

```
INFO [request_id=…] app.api.errors: GET /api/v1/vehicles → 401 TOKEN_EXPIRED: Срок действия токена истёк
INFO [request_id=…] app.api.errors: POST /api/v1/vehicles → 403 ROLE_FORBIDDEN: Недостаточно прав для этой операции
INFO [request_id=…] app.api.errors: GET /api/v1/rentals/… → 403 RENTAL_FORBIDDEN: Нет доступа к чужой аренде
```

## 8. Выводы

Пароли хранятся только как bcrypt-хеши с солью и не попадают ни в ответы API, ни в журнал. Вход выдаёт JWT, подписанный секретом из окружения, с идентификатором и ролью пользователя; проверка токена подключена к роутерам целиком, поэтому новый эндпоинт в них защищён по умолчанию. Роль проверяется на уровне HTTP, а владение арендой — в сервисе, где есть сама запись; ошибки 401 и 403 идут через единый обработчик из ЛР8. Все приёмочные проверки П1–П9 дали ожидаемый результат, 116 тестов проходят. При проверке нашлась ошибка: команда создания персонала принимала email в зоне `.local`, который потом не проходил валидацию при входе, — теперь она проверяет данные тем же DTO, что и регистрация.

## 9. Ответы на контрольные вопросы

### 9.1 В чём разница между аутентификацией (401 Unauthorized) и авторизацией (403 Forbidden)? Приведите примеры из своего варианта.

**Аутентификация** отвечает на вопрос «кто ты?» — сервер устанавливает личность по паролю или токену. Если личность установить не удалось, ответ — **401**: «представьтесь». Повтор запроса с правильным токеном может помочь. **Авторизация** отвечает на вопрос «что тебе можно?» — личность уже известна, но прав на действие нет. Ответ — **403**: повторять с тем же токеном бесполезно.

Примеры из сервиса аренды:
- 401 — `GET /api/v1/vehicles` без заголовка `Authorization`; токен с неверной подписью или истёкший; вход с неверным паролем.
- 403 — водитель (`DRIVER`) пытается добавить автомобиль `POST /vehicles` (это может только `OPERATOR`/`ADMIN`); водитель Борис открывает или отменяет аренду водителя Анны; оператор пытается забронировать автомобиль (бронирует только водитель).

### 9.2 Почему для хранения паролей нельзя использовать обратимое шифрование или быстрые хеш-функции (MD5, SHA-256), и как работает соль в bcrypt/argon2?

**Обратимое шифрование** — пароли можно расшифровать: ключ лежит на том же сервере, и при утечке базы вместе с ключом (или доступе администратора) открываются все пароли сразу. Серверу не нужно знать пароль — достаточно проверить, что введён тот же, а для этого хватает необратимого хеша.

**Быстрые хеши** (MD5, SHA-256) созданы для скорости: видеокарта считает миллиарды SHA-256 в секунду, поэтому короткие и словарные пароли подбираются перебором за минуты; для несолёных хешей есть готовые радужные таблицы, а одинаковые пароли дают одинаковые хеши — видно, у кого пароль совпадает.

**bcrypt/argon2** — медленные адаптивные функции: у bcrypt параметр стоимости (у нас 12 → 2¹² раундов, ~0,3 с на хеш), у argon2 — ещё и объём памяти. Вход пользователя это почти не замедляет, а перебор — в миллионы раз. Стоимость можно увеличивать вместе с ростом мощности компьютеров.

**Соль** — случайная строка (у bcrypt 16 байт), которая генерируется для каждого пароля заново и хранится прямо в хеше: `$2b$12$<22 символа соли><31 символ хеша>`. При проверке bcrypt берёт соль из сохранённого хеша, хеширует введённый пароль с ней и сравнивает. Из-за соли одинаковые пароли дают разные хеши, а радужные таблицы бесполезны — их пришлось бы строить для каждой соли отдельно. В нашем тесте `test_password_hash_is_salted_bcrypt` два хеша одного пароля различаются.

### 9.3 Из каких трёх частей состоит JWT, как проверяется его подлинность и почему в Payload нельзя хранить секретные данные?

JWT — три части в Base64URL через точку: `header.payload.signature`.
1. **Header** — алгоритм и тип: `{"alg": "HS256", "typ": "JWT"}`.
2. **Payload** — утверждения (claims): у нас `sub` (id пользователя), `role`, `iat` (когда выдан), `exp` (когда истекает).
3. **Signature** — `HMAC-SHA256(base64url(header) + "." + base64url(payload), JWT_SECRET)`.

**Проверка подлинности:** сервер заново вычисляет подпись от полученных header и payload своим секретом и сравнивает с третьей частью. Если кто-то изменил хоть один символ (например, `"role": "DRIVER"` → `"ADMIN"`), подпись не совпадёт — 401 (тест `test_tampered_role_is_401`). Затем проверяется срок `exp`; алгоритм берётся из настроек сервера (`algorithms=["HS256"]`), а не из заголовка токена, чтобы нельзя было подсунуть `"alg": "none"`.

**Почему нельзя хранить секреты в payload:** payload не шифруется, а только кодируется Base64URL — любой, у кого есть токен (клиент, прокси, журнал, расширение браузера), прочитает его без ключа, например на jwt.io. Подпись защищает от **изменения**, но не от **чтения**. Поэтому в нашем токене только id и роль — ни пароля, ни email, ни телефона.

### 9.4 Зачем при ошибке входа возвращать единое сообщение («неверный email или пароль») вместо уточнения, какое поле неверно?

Чтобы не дать атакующему **перечислять пользователей** (user enumeration). Если бы сервер отвечал «пользователь не найден» и «неверный пароль» по-разному, по ответам можно было бы собрать список зарегистрированных email, а затем подбирать пароли только для них, рассылать им фишинг или использовать пароли из чужих утечек. Единое сообщение «Неверный email или пароль» не говорит, какая часть ошибочна. В нашем сервисе одинаково и время ответа: для несуществующего email пароль всё равно сверяется с фиктивным bcrypt-хешем, поэтому ответ не приходит заметно быстрее. Заблокированный пользователь получает тот же ответ.

### 9.5 Как организуется проверка принадлежности ресурса (Ownership) на уровне сервисного слоя и чем она отличается от проверки роли?

**Проверка роли** зависит только от токена: роль известна сразу после проверки JWT, поэтому её делают на уровне HTTP до вызова сервиса — `require_roles(OPERATOR, ADMIN)` у `POST /vehicles`. Обращаться к БД не нужно.

**Проверка владения** зависит от данных: чтобы понять, чья аренда, её нужно сначала прочитать из БД. Поэтому она в сервисе: обработчик передаёт в сервис `actor` (userId и role из токена), сервис загружает аренду и сравнивает `rental.driver_id` с `actor.user_id`; не совпало и пользователь не персонал — `ForbiddenError` (403). В `cancel` проверка выполняется сразу после `SELECT … FOR UPDATE` и до любых изменений, поэтому чужая бронь не меняется. Так правило работает при любом способе вызова сервиса (HTTP, CLI, фоновая задача), и его нельзя забыть в одном из обработчиков.

Кроме того, при создании аренды водитель берётся из токена, а не из тела запроса, — забронировать автомобиль на другого человека нельзя.

### 9.6 Какие риски возникают при хранении секретного ключа подписи JWT_SECRET в исходном коде репозитория?

- **Подделка любых токенов.** С HS256 тот, кто знает секрет, может сам выпустить токен с любым `sub` и `role: ADMIN` — сервер примет его как настоящий. Это полный обход аутентификации.
- **Широкий круг владельцев.** Код видят все разработчики, CI, форки, резервные копии; публичный репозиторий читает кто угодно, а боты сканируют GitHub на секреты за минуты.
- **Секрет остаётся в истории Git.** Даже после удаления из файла он есть в старых коммитах; единственное лекарство — сменить секрет.
- **Один секрет на все окружения.** Токен, выпущенный на тестовом стенде, подойдёт к боевому.
- **Сложная смена.** Чтобы сменить секрет, нужно менять код и пересобирать приложение.

У нас `JWT_SECRET` берётся только из окружения (`.env` в `.gitignore`, в `.env.example` — заглушка), обязателен и не короче 32 символов: без него приложение не запускается, `docker compose` останавливается с ошибкой.

### 9.7 Каким образом промежуточное ПО (middleware / фильтр) передаёт идентификатор и роль пользователя в контроллеры и сервисы?

Промежуточное ПО выполняется до обработчика: читает заголовок `Authorization`, проверяет токен и сохраняет результат в **контекст текущего запроса** — объект, который живёт ровно один запрос и доступен дальше по цепочке. В Spring это `SecurityContextHolder` или атрибут запроса, в Express — `req.user`, в ASP.NET — `HttpContext.User`.

У нас (FastAPI) это зависимость `get_current_user`, подключённая к роутерам `/vehicles` и `/rentals`. Она:
1. проверяет токен и создаёт объект `Actor(user_id, role)`;
2. кладёт его в `request.state.user` — контекст запроса;
3. возвращает его как значение зависимости: обработчик получает его параметром `actor: CurrentUser` (FastAPI кеширует результат в пределах запроса, поэтому токен разбирается один раз, даже если его требуют и роутер, и `require_roles`).

В сервис `Actor` передаётся явным параметром: `service.cancel(rental_id, actor)`. Сервис не читает HTTP-заголовки и не знает про JWT — он получает уже проверенные userId и role, поэтому его легко тестировать без веб-сервера (`Actor(user_id=..., role=UserRole.ADMIN)` в тесте).
