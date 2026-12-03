"""Доменная сущность «Пользователь» (таблица users)."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class UserRole(StrEnum):
    DRIVER = "DRIVER"
    OPERATOR = "OPERATOR"
    ADMIN = "ADMIN"


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    BLOCKED = "BLOCKED"


@dataclass
class User:
    email: str
    phone: str
    # Конфиденциальное поле: repr=False — не попадает в логи и отладочный вывод;
    # в ответы API пользователь отдаётся через схему UserResponse, где этого поля нет
    password_hash: str = field(repr=False)
    full_name: str
    role: UserRole = UserRole.DRIVER
    status: UserStatus = UserStatus.ACTIVE
    id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.role = UserRole(self.role)
        self.status = UserStatus(self.status)
