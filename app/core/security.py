"""Пароли и JWT.

Пароль хранится только как хеш bcrypt: медленный адаптивный алгоритм со случайной солью
внутри хеша, поэтому одинаковые пароли дают разные хеши, а перебор по радужным таблицам
бесполезен. JWT подписывается HMAC-SHA256 секретом из окружения (JWT_SECRET).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import bcrypt
import jwt

from app.domain.errors import UnauthorizedError
from app.domain.user import Actor, UserRole

ALGORITHM = "HS256"
BCRYPT_ROUNDS = 12  # 2^12 итераций: ~0,3 с на хеш — дорого для перебора, терпимо для входа

# Хеш несуществующего пароля: вход с неизвестным email тратит то же время, что и с известным,
# и по времени ответа нельзя узнать, зарегистрирован ли email
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt(BCRYPT_ROUNDS)).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), (password_hash or _DUMMY_HASH).encode())
    except ValueError:  # в БД не bcrypt-хеш — считаем пароль неверным
        return False


def create_access_token(
    user_id: UUID, role: UserRole, *, secret: str, ttl_seconds: int, now: datetime | None = None
) -> str:
    now = now or datetime.now(UTC)
    claims = {
        "sub": str(user_id),  # userId
        "role": str(role),
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> Actor:
    """Проверяет подпись и срок действия; возвращает userId и role из токена."""
    try:
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "role", "exp"]}
        )
        return Actor(user_id=UUID(claims["sub"]), role=UserRole(claims["role"]))
    except jwt.ExpiredSignatureError:
        raise UnauthorizedError("TOKEN_EXPIRED", "Срок действия токена истёк") from None
    except (jwt.InvalidTokenError, ValueError):
        # неверная подпись, повреждённый токен, чужой алгоритм, неизвестная роль
        raise UnauthorizedError("TOKEN_INVALID", "Недействительный токен") from None
