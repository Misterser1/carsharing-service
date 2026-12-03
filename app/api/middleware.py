import uuid

from fastapi import FastAPI, Request

from app.core.logging import request_id_var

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
