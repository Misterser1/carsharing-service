from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    field: str | None = Field(examples=["year"])
    issue: str = Field(examples=["Input should be less than or equal to 2100"])


class ErrorBody(BaseModel):
    code: Literal[
        "VALIDATION_ERROR",
        "MALFORMED_JSON",
        "INVALID_INPUT",
        "UNAUTHORIZED",
        "FORBIDDEN",
        "NOT_FOUND",
        "CONFLICT",
        "INTERNAL_ERROR",
        "METHOD_NOT_ALLOWED",
        "UNSUPPORTED_MEDIA_TYPE",
    ]
    message: str = Field(examples=["Ошибка валидации запроса"])
    details: list[ErrorDetail] | None = None
    requestId: UUID  # noqa: N815 — имя поля из контракта API
    timestamp: datetime


class ErrorResponse(BaseModel):
    """Единый ответ об ошибке (схема Error в openapi.yaml)."""

    error: ErrorBody


class HealthResponse(BaseModel):
    # UP — экземпляр обслуживает запросы; DOWN — нет (вместе с кодом 503)
    status: Literal["UP", "DOWN"] = Field(examples=["UP"])
    app_name: str = Field(examples=["Carsharing Rental API"])
    version: str = Field(examples=["1.0.0"])
    environment: str = Field(examples=["development"])
    uptime_seconds: int = Field(ge=0)
    db: Literal["UP", "DOWN"] = Field(examples=["UP"])
    timestamp: datetime
