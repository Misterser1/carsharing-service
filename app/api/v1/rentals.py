"""HTTP-слой аренд: разбирает запрос в DTO, вызывает RentalService, собирает ответ.

Бизнес-правил и SQL здесь нет; ошибки предметной области в коды ответа
переводит обработчик ошибок в app/api/errors.py.
"""

from uuid import UUID

from fastapi import APIRouter, Response, status

from app.api.deps import RentalServiceDep
from app.schemas.common import ErrorResponse
from app.schemas.rental import RentalCreateRequest, RentalResponse

router = APIRouter(prefix="/rentals", tags=["Rentals"])

ERRORS = {
    400: {"model": ErrorResponse, "description": "Ошибка валидации или нарушено бизнес-правило"},
    404: {"model": ErrorResponse, "description": "Аренда, водитель или автомобиль не найдены"},
    409: {"model": ErrorResponse, "description": "Конфликт состояния"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
}


@router.post(
    "",
    response_model=RentalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Забронировать автомобиль",
    responses=ERRORS,
)
def create_rental(
    body: RentalCreateRequest, response: Response, service: RentalServiceDep
) -> RentalResponse:
    rental = service.reserve(**body.model_dump())
    response.headers["Location"] = f"/api/v1/rentals/{rental.id}"
    return RentalResponse.model_validate(rental)


@router.get(
    "/{rental_id}",
    response_model=RentalResponse,
    summary="Получить аренду",
    responses={400: ERRORS[400], 404: ERRORS[404], 500: ERRORS[500]},
)
def get_rental(rental_id: UUID, service: RentalServiceDep) -> RentalResponse:
    return RentalResponse.model_validate(service.get(rental_id))


@router.post(
    "/{rental_id}/cancel",
    response_model=RentalResponse,
    summary="Отменить бронирование",
    responses={400: ERRORS[400], 404: ERRORS[404], 409: ERRORS[409], 500: ERRORS[500]},
)
def cancel_rental(rental_id: UUID, service: RentalServiceDep) -> RentalResponse:
    return RentalResponse.model_validate(service.cancel(rental_id))
