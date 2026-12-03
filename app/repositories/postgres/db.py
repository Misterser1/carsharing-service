"""Общий код репозиториев PostgreSQL: «исполнитель запросов» и перевод ошибок СУБД."""

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Protocol

import psycopg

from app.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    DomainError,
    InvalidInputError,
)


class DBTX(Protocol):
    """Источник соединения для репозитория: пул соединений или открытая транзакция.

    ConnectionPool подходит как есть: его connection() выдаёт соединение из пула,
    фиксирует транзакцию при выходе из блока и откатывает её при исключении.
    Tx выдаёт одно и то же соединение уже начатой транзакции — так несколько
    репозиториев работают в одной транзакции (см. PostgresUnitOfWork).
    """

    def connection(self) -> AbstractContextManager[psycopg.Connection]: ...


class Tx:
    """Открытая транзакция: фиксирует или откатывает её тот, кто её начал."""

    def __init__(self, conn: psycopg.Connection) -> None:
        self._conn = conn

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        yield self._conn


# SQLSTATE → доменная ошибка (Appendix A документации PostgreSQL)
_SQLSTATE_ERRORS: dict[str, tuple[type[DomainError], str, str]] = {
    "23505": (AlreadyExistsError, "ALREADY_EXISTS", "Запись с таким значением уже существует"),
    "23503": (ConflictError, "CONFLICT", "Нарушена связь с другой записью"),
    "23514": (InvalidInputError, "INVALID_INPUT", "Значение не прошло проверку"),
    "23502": (InvalidInputError, "INVALID_INPUT", "Не заполнено обязательное поле"),
    "22P02": (InvalidInputError, "INVALID_INPUT", "Неверный формат значения"),
    "22001": (InvalidInputError, "INVALID_INPUT", "Слишком длинное значение"),
    "22003": (InvalidInputError, "INVALID_INPUT", "Число вне допустимого диапазона"),
}


def map_error(exc: psycopg.Error, entity: str, messages: dict[str, str] | None = None) -> Exception:
    """Переводит ошибку драйвера в доменную; неизвестные ошибки возвращает как есть.

    entity — префикс кода ошибки (VEHICLE → VEHICLE_ALREADY_EXISTS),
    messages — понятные сообщения для известных ограничений схемы.
    """
    known = _SQLSTATE_ERRORS.get(exc.sqlstate or "")
    if known is None:
        return exc  # сеть, таймаут и прочее — останется 500, исходная ошибка сохраняется
    error_class, kind, default_message = known
    constraint = exc.diag.constraint_name
    message = (messages or {}).get(constraint or "", default_message)
    details = {"constraint": constraint} if constraint else {}
    return error_class(f"{entity}_{kind}", message, details)


@contextmanager
def translate_errors(entity: str, messages: dict[str, str] | None = None) -> Iterator[None]:
    """Блок, в котором ошибки psycopg превращаются в доменные (исходная — в __cause__)."""
    try:
        yield
    except psycopg.Error as exc:
        mapped = map_error(exc, entity, messages)
        if mapped is exc:
            raise
        raise mapped from exc
