"""ЛР9: регистрация, вход, JWT, роли (RBAC) и владение ресурсом — через HTTP, без БД."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.security import create_access_token, hash_password, verify_password
from app.domain.user import UserRole

REGISTER = {
    "email": "Driver@Example.com",
    "phone": "+79991234567",
    "password": "s3cret-pass",
    "full_name": "Иван Петров",
}


def register(client, **overrides):
    return client.post("/api/v1/auth/register", json={**REGISTER, **overrides})


def login(client, email=REGISTER["email"], password=REGISTER["password"]):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def assert_error(response, status_code, code):
    assert response.status_code == status_code, response.text
    assert response.json()["error"]["code"] == code


# --- пароли ---------------------------------------------------------------------------------


def test_password_hash_is_salted_bcrypt():
    first, second = hash_password("s3cret-pass"), hash_password("s3cret-pass")

    assert first.startswith("$2b$12$")  # bcrypt, cost 12
    assert first != second  # у каждого хеша своя соль
    assert verify_password("s3cret-pass", first)
    assert not verify_password("wrong-pass", first)
    assert not verify_password("s3cret-pass", "not-a-bcrypt-hash")


# --- регистрация и вход ----------------------------------------------------------------------


def test_register_and_login(anon_client, uow, settings):
    created = register(anon_client)
    token = login(anon_client)

    assert created.status_code == 201
    user = created.json()
    assert user["email"] == "driver@example.com"  # email хранится в нижнем регистре
    assert user["role"] == "DRIVER"
    assert "password" not in created.text and "hash" not in created.text
    stored = uow.users.get_by_email("driver@example.com")
    assert stored.password_hash.startswith("$2b$") and "s3cret" not in stored.password_hash

    assert token.status_code == 200
    body = token.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == settings.jwt_ttl
    claims = jwt.decode(
        body["access_token"], settings.jwt_secret.get_secret_value(), algorithms=["HS256"]
    )
    assert claims["sub"] == user["id"] and claims["role"] == "DRIVER"
    assert "password" not in claims and "email" not in claims

    me = anon_client.get("/api/v1/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["id"] == user["id"]


def test_register_duplicate_is_409(anon_client):
    register(anon_client)

    assert_error(register(anon_client, phone="+79990000000"), 409, "CONFLICT")
    assert_error(register(anon_client, email="other@example.com"), 409, "CONFLICT")


def test_register_validation(anon_client):
    assert_error(register(anon_client, email="not-an-email"), 400, "VALIDATION_ERROR")
    assert_error(register(anon_client, password="short"), 400, "VALIDATION_ERROR")
    # роль при регистрации задать нельзя — лишнее поле отклоняется
    assert_error(register(anon_client, role="ADMIN"), 400, "MALFORMED_JSON")


@pytest.mark.parametrize(
    ("email", "password"),
    [(REGISTER["email"], "wrong-password"), ("nobody@example.com", REGISTER["password"])],
)
def test_login_failure_is_generic_401(anon_client, email, password):
    register(anon_client)

    response = login(anon_client, email, password)

    assert_error(response, 401, "UNAUTHORIZED")
    # одно сообщение и для неверного пароля, и для несуществующего email
    assert response.json()["error"]["message"] == "Неверный email или пароль"


# --- 401: нет токена, токен неверен или истёк -------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/vehicles"),
        ("post", "/api/v1/vehicles"),
        ("post", "/api/v1/rentals"),
        ("get", "/api/v1/me"),
    ],
)
def test_protected_endpoint_without_token_is_401(anon_client, method, path):
    response = getattr(anon_client, method)(path)

    assert_error(response, 401, "UNAUTHORIZED")
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_public_endpoints_need_no_token(anon_client):
    assert anon_client.get("/health").status_code == 200
    assert anon_client.get("/api/v1/health").status_code == 200


def test_invalid_tokens_are_401(anon_client, settings, make_user):
    user, _ = make_user()
    secret = settings.jwt_secret.get_secret_value()
    past = datetime.now(UTC) - timedelta(hours=2)
    tokens = {
        "мусор": "not.a.jwt",
        "чужая подпись": create_access_token(
            user.id, user.role, secret="another-secret-0123456789abcdef0", ttl_seconds=600
        ),
        "истёк": create_access_token(user.id, user.role, secret=secret, ttl_seconds=60, now=past),
        "alg=none": jwt.encode({"sub": str(user.id), "role": "ADMIN"}, None, algorithm="none"),
    }
    for name, token in tokens.items():
        response = anon_client.get("/api/v1/vehicles", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, name

    basic = anon_client.get("/api/v1/vehicles", headers={"Authorization": "Basic dTpw"})
    assert basic.status_code == 401


def test_tampered_role_is_401(anon_client, settings, make_user):
    """Подменить роль в payload нельзя: подпись перестаёт сходиться."""
    _, auth = make_user()
    header, payload, signature = auth["Authorization"].removeprefix("Bearer ").split(".")
    forged = jwt.utils.base64url_encode(
        jwt.utils.base64url_decode(payload).replace(b'"DRIVER"', b'"ADMIN"')
    ).decode()

    response = anon_client.post(
        "/api/v1/vehicles", headers={"Authorization": f"Bearer {header}.{forged}.{signature}"}
    )

    assert_error(response, 401, "UNAUTHORIZED")


# --- 403: роли и владение ресурсом ------------------------------------------------------------


def test_driver_cannot_manage_fleet(anon_client, make_user, vehicle_payload):
    _, driver = make_user(UserRole.DRIVER)

    assert anon_client.get("/api/v1/vehicles", headers=driver).status_code == 200
    response = anon_client.post("/api/v1/vehicles", json=vehicle_payload, headers=driver)
    assert_error(response, 403, "FORBIDDEN")


@pytest.mark.parametrize("role", [UserRole.OPERATOR, UserRole.ADMIN])
def test_staff_manages_fleet_but_cannot_reserve(anon_client, make_user, vehicle_payload, role):
    _, staff = make_user(role)

    created = anon_client.post("/api/v1/vehicles", json=vehicle_payload, headers=staff)
    assert created.status_code == 201
    vehicle = created.json()
    rental = anon_client.post(
        "/api/v1/rentals",
        json={"vehicle_id": vehicle["id"], "tariff_id": 1, "start_location_id": 10},
        headers=staff,
    )
    assert_error(rental, 403, "FORBIDDEN")  # бронирует только водитель


def test_rental_belongs_to_its_driver(client, anon_client, make_user, vehicle_payload):
    _, owner = make_user()
    _, stranger = make_user()
    _, operator = make_user(UserRole.OPERATOR)
    vehicle = client.post("/api/v1/vehicles", json=vehicle_payload).json()  # client — ADMIN
    rental = anon_client.post(
        "/api/v1/rentals",
        json={"vehicle_id": vehicle["id"], "tariff_id": 1, "start_location_id": 10},
        headers=owner,
    ).json()
    url = f"/api/v1/rentals/{rental['id']}"

    assert_error(anon_client.get(url, headers=stranger), 403, "FORBIDDEN")
    assert_error(anon_client.post(f"{url}/cancel", headers=stranger), 403, "FORBIDDEN")
    assert anon_client.get(url, headers=owner).status_code == 200
    assert anon_client.get(url, headers=operator).status_code == 200
    assert anon_client.post(f"{url}/cancel", headers=owner).json()["status"] == "CANCELLED"
