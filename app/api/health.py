import time
from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status

from app.api.deps import DatabaseDep, SettingsDep
from app.schemas.common import ErrorResponse, HealthResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Проверка доступности сервиса и БД (SELECT 1)",
    responses={
        503: {"model": HealthResponse, "description": "PostgreSQL недоступна"},
        500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
    },
)
def get_health(
    request: Request, response: Response, settings: SettingsDep, database: DatabaseDep
) -> HealthResponse:
    db_up = database.ping()  # SELECT 1 из пула, не дольше 2 с
    if not db_up:
        # Балансировщик и оркестратор по 503 понимают, что экземпляр сейчас не обслуживает запросы
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="UP" if db_up else "DOWN",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        uptime_seconds=int(time.monotonic() - request.app.state.started_at),
        db="UP" if db_up else "DOWN",
        timestamp=datetime.now(UTC).replace(microsecond=0),
    )
