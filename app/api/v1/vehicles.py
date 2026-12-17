"""HTTP-слой автопарка: разбирает запрос, вызывает сервис, собирает ответ.

Бизнес-правил и работы с хранилищем здесь нет — только вызов VehicleService.
Все операции требуют JWT; создавать, изменять и списывать автомобили может только
персонал (OPERATOR, ADMIN), просматривать — любой аутентифицированный пользователь.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.auth import StaffOnly, get_current_user
from app.api.deps import VehicleServiceDep
from app.domain.vehicle import VehicleStatus
from app.schemas.common import ErrorResponse
from app.schemas.vehicle import (
    VehicleCreateRequest,
    VehicleListResponse,
    VehicleReplaceRequest,
    VehicleResponse,
    VehicleUpdateRequest,
)

ERRORS = {
    400: {"model": ErrorResponse, "description": "Ошибка валидации запроса"},
    401: {"model": ErrorResponse, "description": "Нет токена, токен неверен или истёк"},
    403: {"model": ErrorResponse, "description": "Недостаточно прав (нужна роль OPERATOR/ADMIN)"},
    404: {"model": ErrorResponse, "description": "Автомобиль не найден"},
    409: {"model": ErrorResponse, "description": "Конфликт состояния"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
}

router = APIRouter(
    prefix="/vehicles",
    tags=["Vehicles"],
    dependencies=[Depends(get_current_user)],  # весь роутер — только с токеном
    responses={401: ERRORS[401]},
)


@router.get(
    "",
    response_model=VehicleListResponse,
    summary="Список автомобилей",
    responses={400: ERRORS[400], 500: ERRORS[500]},
)
def list_vehicles(
    service: VehicleServiceDep,
    status_filter: Annotated[VehicleStatus | None, Query(alias="status")] = None,
    location_id: Annotated[int | None, Query(ge=1)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VehicleListResponse:
    # limit/offset (ЛР7) или page/page_size (ЛР2): limit, если передан, важнее
    if limit is None:
        limit, offset = page_size, (page - 1) * page_size
    items, total = service.list_vehicles(
        status=status_filter, location_id=location_id, limit=limit, offset=offset
    )
    return VehicleListResponse(
        items=[VehicleResponse.model_validate(v) for v in items],
        page=offset // limit + 1,
        page_size=limit,
        total=total,
    )


@router.post(
    "",
    response_model=VehicleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить автомобиль в автопарк",
    responses={400: ERRORS[400], 403: ERRORS[403], 409: ERRORS[409], 500: ERRORS[500]},
    dependencies=[StaffOnly],
)
def create_vehicle(
    body: VehicleCreateRequest, response: Response, service: VehicleServiceDep
) -> VehicleResponse:
    vehicle = service.create_vehicle(**body.model_dump())
    response.headers["Location"] = f"/api/v1/vehicles/{vehicle.id}"
    return VehicleResponse.model_validate(vehicle)


@router.get(
    "/{vehicle_id}",
    response_model=VehicleResponse,
    summary="Получить автомобиль",
    responses={400: ERRORS[400], 404: ERRORS[404], 500: ERRORS[500]},
)
def get_vehicle(vehicle_id: UUID, service: VehicleServiceDep) -> VehicleResponse:
    return VehicleResponse.model_validate(service.get_vehicle(vehicle_id))


@router.put(
    "/{vehicle_id}",
    response_model=VehicleResponse,
    summary="Полностью изменить автомобиль",
    responses=ERRORS,
    dependencies=[StaffOnly],
)
def replace_vehicle(
    vehicle_id: UUID, body: VehicleReplaceRequest, service: VehicleServiceDep
) -> VehicleResponse:
    # те же бизнес-правила, что и у PATCH, но изменяемые поля передаются все
    vehicle = service.update_vehicle(vehicle_id, body.model_dump())
    return VehicleResponse.model_validate(vehicle)


@router.patch(
    "/{vehicle_id}",
    response_model=VehicleResponse,
    summary="Изменить автомобиль или его статус",
    responses=ERRORS,
    dependencies=[StaffOnly],
)
def update_vehicle(
    vehicle_id: UUID, body: VehicleUpdateRequest, service: VehicleServiceDep
) -> VehicleResponse:
    vehicle = service.update_vehicle(vehicle_id, body.model_dump(exclude_unset=True))
    return VehicleResponse.model_validate(vehicle)


@router.delete(
    "/{vehicle_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Списать автомобиль",
    responses={
        400: ERRORS[400],
        403: ERRORS[403],
        404: ERRORS[404],
        409: ERRORS[409],
        500: ERRORS[500],
    },
    dependencies=[StaffOnly],
)
def decommission_vehicle(vehicle_id: UUID, service: VehicleServiceDep) -> Response:
    service.decommission_vehicle(vehicle_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
