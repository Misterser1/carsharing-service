"""Аутентификация и проверка ролей на уровне HTTP (зависимости FastAPI).

get_current_user выполняется перед каждым защищённым обработчиком (подключается к роутеру
целиком): проверяет заголовок Authorization: Bearer <token>, подпись и срок действия JWT
и кладёт пользователя (userId, role) в контекст запроса — request.state.user.
require_roles(...) дополнительно разрешает обработчик только указанным ролям (RBAC).
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_access_token
from app.domain.errors import ForbiddenError, UnauthorizedError
from app.domain.user import Actor, UserRole

# Схема безопасности bearerAuth в OpenAPI; auto_error=False — ответ об ошибке
# формирует наш обработчик ошибок (401 UNAUTHORIZED в едином формате), а не FastAPI
bearer = HTTPBearer(scheme_name="bearerAuth", auto_error=False)


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("TOKEN_MISSING", "Требуется аутентификация")
    secret = request.app.state.settings.jwt_secret.get_secret_value()
    actor = decode_access_token(credentials.credentials, secret=secret)
    request.state.user = actor  # контекст запроса: userId и role
    return actor


CurrentUser = Annotated[Actor, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable[[Actor], Actor]:
    allowed = set(roles)

    def check(actor: CurrentUser) -> Actor:
        if actor.role not in allowed:
            raise ForbiddenError(
                "ROLE_FORBIDDEN",
                "Недостаточно прав для этой операции",
                {"role": actor.role, "allowed": sorted(allowed)},
            )
        return actor

    return check


# Персонал автопарка: управление автомобилями
StaffOnly = Depends(require_roles(UserRole.OPERATOR, UserRole.ADMIN))
DriverOnly = Depends(require_roles(UserRole.DRIVER))
