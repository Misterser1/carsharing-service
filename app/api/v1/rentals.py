"""HTTP-слой аренд: разбирает запрос в DTO, вызывает RentalService, собирает ответ.

Бизнес-правил и SQL здесь нет; ошибки предметной области в коды ответа
переводит обработчик ошибок в app/api/errors.py.

Все операции требуют JWT. Бронировать может только водитель (DRIVER) и только на себя —
driver_id берётся из токена. Смотреть и отменять аренду может её владелец или персонал;
эту проверку (владение ресурсом) делает сервис, так как ей нужна запись из БД.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.api.auth import CurrentUser, DriverOnly, get_current_user
from app.api.deps import RentalServiceDep
from app.domain.user import Actor
from app.schemas.common import ErrorResponse
from app.schemas.rental import RentalCreateRequest, RentalResponse

ERRORS = {
    400: {"model": ErrorResponse, "description": "Ошибка валидации или нарушено бизнес-правило"},
    401: {"model": ErrorResponse, "description": "Нет токена, токен неверен или истёк"},
    403: {"model": ErrorResponse, "description": "Недостаточно прав или чужая аренда"},
    404: {"model": ErrorResponse, "description": "Аренда, водитель или автомобиль не найдены"},
    409: {"model": ErrorResponse, "description": "Конфликт состояния"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
}

router = APIRouter(
    prefix="/rentals",
    tags=["Rentals"],
    dependencies=[Depends(get_current_user)],
    responses={401: ERRORS[401]},
)


@router.post(
    "",
    response_model=RentalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Забронировать автомобиль (роль DRIVER)",
    responses=ERRORS,
)
def create_rental(
    body: RentalCreateRequest,
    response: Response,
    service: RentalServiceDep,
    actor: Annotated[Actor, DriverOnly],
) -> RentalResponse:
    rental = service.reserve(driver_id=actor.user_id, **body.model_dump())
    response.headers["Location"] = f"/api/v1/rentals/{rental.id}"
    return RentalResponse.model_validate(rental)


@router.get(
    "/{rental_id}",
    response_model=RentalResponse,
    summary="Получить аренду (владелец или персонал)",
    responses={400: ERRORS[400], 403: ERRORS[403], 404: ERRORS[404], 500: ERRORS[500]},
)
def get_rental(rental_id: UUID, service: RentalServiceDep, actor: CurrentUser) -> RentalResponse:
    return RentalResponse.model_validate(service.get(rental_id, actor))


@router.post(
    "/{rental_id}/cancel",
    response_model=RentalResponse,
    summary="Отменить бронирование (владелец или персонал)",
    responses={
        400: ERRORS[400],
        403: ERRORS[403],
        404: ERRORS[404],
        409: ERRORS[409],
        500: ERRORS[500],
    },
)
def cancel_rental(rental_id: UUID, service: RentalServiceDep, actor: CurrentUser) -> RentalResponse:
    return RentalResponse.model_validate(service.cancel(rental_id, actor))
