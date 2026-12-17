"""Промежуточное ПО: идентификатор запроса и журнал запросов (access log).

Порядок: request_id (внешнее) → access log → обработчики ошибок → обработчик.
"""

import logging
import time
import uuid

from fastapi import FastAPI, Request

from app.core.logging import request_id_var

access_logger = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-ID"


def register_request_id(app: FastAPI) -> None:
    """Промежуточное ПО: выполняется до обработчика и после него.

    До — присваивает запросу идентификатор (берёт из X-Request-ID клиента или создаёт новый)
    и передаёт его в журнал; после — добавляет X-Request-ID в ответ. Ответы об ошибках
    получают заголовок в обработчике ошибок (app/api/errors.py).
    """

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = _incoming_or_new(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        request_id_var.set(request_id)
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response


def _incoming_or_new(value: str | None) -> str:
    # Берём id от клиента или балансировщика, только если это UUID.
    try:
        return str(uuid.UUID(value)) if value else str(uuid.uuid4())
    except ValueError:
        return str(uuid.uuid4())


def register_access_log(app: FastAPI) -> None:
    """Одна запись key=value на каждый запрос: метод, путь, статус, время, пользователь.

    request_id подставляет формат журнала (app/core/logging.py). Не пишутся: строка запроса
    (?...), заголовки (в том числе Authorization) и тело (пароли) — только путь.
    Регистрировать до register_request_id: тогда это ПО выполняется внутри него.
    """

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
                request.method,
                request.url.path,
                status_code,
                latency_ms,
                user.user_id if user else "-",
                user.role if user else "-",
            )
