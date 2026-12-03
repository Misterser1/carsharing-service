"""Схема ответа «Пользователь» (User в openapi.yaml).

Модель ответа отдельная от доменной: в ней нет password_hash, поэтому хеш пароля
не может попасть в JSON, даже если обработчик вернёт доменного пользователя целиком.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.domain.user import UserRole, UserStatus


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    phone: str
    full_name: str
    role: UserRole
    status: UserStatus
    created_at: datetime
