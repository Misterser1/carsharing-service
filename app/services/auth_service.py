"""Регистрация и вход пользователей.

Сервис не знает про HTTP: получает обычные значения, бросает доменные ошибки.
Уникальность email и телефона гарантирует БД (UNIQUE) — репозиторий сообщает о дубликате
через AlreadyExistsError, API-слой отвечает 409 CONFLICT.
"""

from collections.abc import Callable
from datetime import datetime

from app.core.security import create_access_token, hash_password, verify_password
from app.domain.errors import NotFoundError, UnauthorizedError
from app.domain.user import User, UserRole, UserStatus
from app.domain.vehicle import utcnow
from app.repositories.interfaces import UserRepository

# Одно сообщение на любую ошибку входа: нельзя узнать, существует ли email
INVALID_CREDENTIALS = "Неверный email или пароль"


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        *,
        jwt_secret: str,
        jwt_ttl: int,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._users = users
        self._jwt_secret = jwt_secret
        self._jwt_ttl = jwt_ttl
        self._clock = clock

    def register(
        self,
        *,
        email: str,
        phone: str,
        password: str,
        full_name: str,
        role: UserRole = UserRole.DRIVER,
    ) -> User:
        # через API регистрируются только водители; персонал создаётся командой
        # `python -m app.cli create-user` (см. README)
        user = User(
            email=email.strip().lower(),
            phone=phone.strip(),
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            role=role,
        )
        return self._users.create(user)

    def login(self, *, email: str, password: str) -> tuple[str, int]:
        """Возвращает JWT и срок его жизни в секундах."""
        try:
            user = self._users.get_by_email(email.strip().lower())
        except NotFoundError:
            user = None

        # пароль сверяется всегда — и для неизвестного email (с фиктивным хешем)
        password_ok = verify_password(password, user.password_hash if user else None)
        if user is None or not password_ok:
            raise UnauthorizedError("INVALID_CREDENTIALS", INVALID_CREDENTIALS)
        if user.status == UserStatus.BLOCKED:
            raise UnauthorizedError("INVALID_CREDENTIALS", INVALID_CREDENTIALS)

        token = create_access_token(
            user.id,
            user.role,
            secret=self._jwt_secret,
            ttl_seconds=self._jwt_ttl,
            now=self._clock(),
        )
        return token, self._jwt_ttl
