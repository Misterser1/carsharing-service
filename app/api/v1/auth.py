"""Регистрация, вход и текущий пользователь. /auth/register и /auth/login — публичные."""

from fastapi import APIRouter, Response, status

from app.api.auth import CurrentUser
from app.api.deps import AuthServiceDep, UserRepositoryDep
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.common import ErrorResponse
from app.schemas.user import UserResponse

router = APIRouter(tags=["Auth"])

ERRORS = {
    400: {"model": ErrorResponse, "description": "Ошибка валидации запроса"},
    401: {"model": ErrorResponse, "description": "Требуется аутентификация или неверные данные"},
    409: {"model": ErrorResponse, "description": "Email или телефон уже зарегистрирован"},
    500: {"model": ErrorResponse, "description": "Внутренняя ошибка сервера"},
}


@router.post(
    "/auth/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация водителя",
    responses={400: ERRORS[400], 409: ERRORS[409], 500: ERRORS[500]},
)
def register(body: RegisterRequest, response: Response, service: AuthServiceDep) -> UserResponse:
    user = service.register(**body.model_dump())
    response.headers["Location"] = "/api/v1/me"
    return UserResponse.model_validate(user)  # без password и password_hash


@router.post(
    "/auth/login",
    response_model=TokenResponse,
    summary="Вход: обмен email и пароля на JWT",
    responses={400: ERRORS[400], 401: ERRORS[401], 500: ERRORS[500]},
)
def login(body: LoginRequest, service: AuthServiceDep) -> TokenResponse:
    token, expires_in = service.login(email=body.email, password=body.password)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Текущий пользователь",
    responses={401: ERRORS[401], 500: ERRORS[500]},
)
def me(actor: CurrentUser, users: UserRepositoryDep) -> UserResponse:
    return UserResponse.model_validate(users.get_by_id(actor.user_id))
