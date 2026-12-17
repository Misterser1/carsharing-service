"""Точка сборки приложения: настройки → логирование → БД и хранилища → роутеры.

Запуск через фабрику: `uvicorn app.main:create_app --factory` (так делает `python -m app`).
Модульной переменной `app` нет, чтобы импорт не требовал заданных переменных окружения.
"""

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.api import health
from app.api.errors import register_error_handlers
from app.api.middleware import register_access_log, register_request_id
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import Database, DatabaseUnavailableError
from app.core.logging import setup_logging
from app.repositories.interfaces import UnitOfWork, UserRepository, VehicleRepository
from app.repositories.postgres import (
    PostgresUnitOfWork,
    PostgresUserRepository,
    PostgresVehicleRepository,
)

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    database: Database | None = None,
    vehicle_repository: VehicleRepository | None = None,
    uow_factory: Callable[[], UnitOfWork] | None = None,
    user_repository: UserRepository | None = None,
) -> FastAPI:
    """database, репозитории и uow_factory передают тесты; по умолчанию подключение
    к БД и репозитории создаются при старте приложения."""
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    logger.info("[CONFIG] Environment variables loaded successfully")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if app.state.database is None:
            try:
                app.state.database = await run_in_threadpool(Database.connect, settings)
            except DatabaseUnavailableError as exc:
                logger.error("[DATABASE] %s", exc)
                raise
        if app.state.vehicle_repository is None:
            # репозиторий получает пул соединений и передаётся в сервисы через Depends
            app.state.vehicle_repository = PostgresVehicleRepository(app.state.database.pool)
        if app.state.user_repository is None:
            app.state.user_repository = PostgresUserRepository(app.state.database.pool)
        if app.state.uow_factory is None:
            pool = app.state.database.pool
            app.state.uow_factory = lambda: PostgresUnitOfWork(pool)
        logger.info("[HTTP] Server starting on port %s", settings.http_port)
        yield
        app.state.database.close()

    app = FastAPI(
        title="Carsharing / Rental API",
        description="REST API сервиса краткосрочной аренды автомобилей.",
        version=settings.app_version,
        debug=settings.app_debug,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.started_at = time.monotonic()
    app.state.database = database
    app.state.vehicle_repository = vehicle_repository
    app.state.uow_factory = uow_factory
    app.state.user_repository = user_repository

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    # добавленное позже ПО — внешнее: request_id выполняется первым, журнал запросов — внутри
    register_access_log(app)
    register_request_id(app)
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(api_router)
    _hide_default_422(app)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        # Корень ведёт на документацию, а в production (где /docs выключен) — на health-check
        return RedirectResponse("/docs" if settings.docs_enabled else "/api/v1/health")

    return app


def _hide_default_422(app: FastAPI) -> None:
    """FastAPI сам добавляет в /docs ответ 422; у нас ошибки валидации — 400 (ЛР8)."""
    build = app.openapi

    def openapi() -> dict:
        if app.openapi_schema is None:
            schema = build()
            for operations in schema["paths"].values():
                for operation in operations.values():
                    operation.get("responses", {}).pop("422", None)
            for name in ("HTTPValidationError", "ValidationError"):
                schema.get("components", {}).get("schemas", {}).pop(name, None)
        return app.openapi_schema

    app.openapi = openapi
