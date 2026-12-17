"""Централизованная обработка ошибок: единственное место, где формируются ответы об ошибках.

Формат ответа (схема Error в openapi.yaml):

    {"error": {"code": "VALIDATION_ERROR", "message": "...",
               "details": [{"field": "year", "issue": "..."}],
               "requestId": "<как в заголовке X-Request-ID>", "timestamp": "2026-12-03T10:00:00Z"}}

Коды: VALIDATION_ERROR и MALFORMED_JSON (400), INVALID_INPUT (400), UNAUTHORIZED (401),
FORBIDDEN (403), NOT_FOUND (404), CONFLICT (409), INTERNAL_ERROR (500); прочие ошибки
фреймворка — по названию статуса (METHOD_NOT_ALLOWED, UNSUPPORTED_MEDIA_TYPE).
Обработчики HTTP ответы об ошибках не формируют.
"""

import logging
import uuid
from datetime import UTC, datetime
from http import HTTPStatus

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import REQUEST_ID_HEADER
from app.core.logging import request_id_var
from app.domain.errors import (
    AlreadyExistsError,
    ConflictError,
    DomainError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    UnauthorizedError,
)

logger = logging.getLogger(__name__)

# Доменная ошибка → (HTTP-статус, код ответа). Сервисы и репозитории про HTTP не знают.
DOMAIN_ERRORS: dict[type[DomainError], tuple[int, str]] = {
    NotFoundError: (status.HTTP_404_NOT_FOUND, "NOT_FOUND"),
    AlreadyExistsError: (status.HTTP_409_CONFLICT, "CONFLICT"),
    ConflictError: (status.HTTP_409_CONFLICT, "CONFLICT"),
    InvalidInputError: (status.HTTP_400_BAD_REQUEST, "INVALID_INPUT"),
    UnauthorizedError: (status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED"),
    ForbiddenError: (status.HTTP_403_FORBIDDEN, "FORBIDDEN"),
}

# Ошибки разбора тела: синтаксис JSON, неверный тип значения, неизвестное поле → MALFORMED_JSON.
# Остальные (обязательность, длина, диапазон, формат, связь полей) → VALIDATION_ERROR.
MALFORMED_TYPES = {
    "json_invalid",
    "json_type",
    "extra_forbidden",
    "model_type",
    "model_attributes_type",
    "dict_type",
    "list_type",
    "string_type",
    "int_type",
    "int_parsing",
    "int_from_float",
    "float_type",
    "float_parsing",
    "bool_type",
    "bool_parsing",
    "decimal_type",
    "decimal_parsing",
    "uuid_type",
}
LOCATIONS = {"body", "query", "path", "header", "cookie"}

INTERNAL_MESSAGE = "Внутренняя ошибка сервера"


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    body = {
        "code": code,
        "message": message,
        "requestId": request_id,
        "timestamp": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    if details:
        body["details"] = details
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder({"error": body}),
        headers={REQUEST_ID_HEADER: request_id, **(headers or {})},
    )


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    status_code, code = DOMAIN_ERRORS.get(type(exc), (status.HTTP_400_BAD_REQUEST, "INVALID_INPUT"))
    # точная причина (VEHICLE_NOT_AVAILABLE и т. п.) — в журнале; клиенту — понятное сообщение
    logger.info(
        "%s %s → %s %s: %s", request.method, request.url.path, status_code, exc.code, exc.message
    )
    # 401: по RFC 6750 сервер сообщает, какой способ аутентификации ожидается
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return error_response(request, status_code, code, exc.message, headers=headers)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    malformed = any(
        err["loc"] and err["loc"][0] == "body" and err["type"] in MALFORMED_TYPES for err in errors
    )
    details = [{"field": _field(err["loc"]), "issue": err["msg"]} for err in errors]
    if malformed:
        return error_response(
            request, status.HTTP_400_BAD_REQUEST, "MALFORMED_JSON", "Некорректный JSON", details
        )
    return error_response(
        request,
        status.HTTP_400_BAD_REQUEST,
        "VALIDATION_ERROR",
        "Ошибка валидации запроса",
        details,
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # 404 неизвестного пути, 405, 415 и т. п.: код — название статуса (NOT_FOUND, ...)
    code = HTTPStatus(exc.status_code).name
    message = "Ресурс не найден" if exc.status_code == 404 else str(exc.detail)
    return error_response(request, exc.status_code, code, message)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Клиент получает только общее сообщение и requestId; текст ошибки и стек — в журнале
    request_id_var.set(getattr(request.state, "request_id", request_id_var.get()))
    logger.exception("Необработанная ошибка: %s %s", request.method, request.url.path)
    return error_response(
        request, status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", INTERNAL_MESSAGE
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)


def _field(loc: tuple) -> str | None:
    # ("body", "year") → "year"; ("query", "limit") → "limit"; ("body", 12) → None (позиция в JSON)
    parts = [str(p) for p in loc if p not in LOCATIONS and not isinstance(p, int)]
    return ".".join(parts) or None
