"""Доменные ошибки.

Их бросают сервисы и репозитории; ни один из этих слоёв не знает про HTTP.
Перевод в коды ответа делает API-слой (app/api/errors.py):

    NotFoundError       404  — запись не найдена                       (ErrNotFound)
    AlreadyExistsError  409  — нарушена уникальность                    (ErrAlreadyExists)
    ConflictError       409  — нарушена связь или недопустимое состояние (ErrConflict)
    InvalidInputError   400  — нарушен CHECK, неверный формат значения   (ErrInvalidInput)
    UnauthorizedError   401  — личность не установлена: нет токена, токен неверен или истёк,
                               неверный email или пароль при входе
    ForbiddenError      403  — личность установлена, но прав на действие нет (роль, чужой ресурс)
"""

from typing import Any


class DomainError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class NotFoundError(DomainError):
    """Запрошенный объект не существует."""


class AlreadyExistsError(DomainError):
    """Объект с таким уникальным значением уже есть (email, госномер, VIN)."""


class ConflictError(DomainError):
    """Операция противоречит связям или текущему состоянию (ссылка на чужую запись, авто занято)."""


class InvalidInputError(DomainError):
    """Значение не прошло проверку СУБД (CHECK) или имеет неверный формат."""


class UnauthorizedError(DomainError):
    """Аутентификация не пройдена (401)."""


class ForbiddenError(DomainError):
    """Аутентификация пройдена, но действие запрещено (403)."""
