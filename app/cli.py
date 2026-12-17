"""Служебные команды. Учётные записи персонала (OPERATOR, ADMIN) создаются только здесь:
через API регистрируются лишь водители, чтобы никто не мог назначить себе роль сам.

    python -m app.cli create-user --email admin@example.com --phone +79990000001 \
        --full-name "Администратор" --role ADMIN
    docker compose exec app python -m app.cli create-user ...   # то же в контейнере

Пароль запрашивается с клавиатуры (не остаётся в истории команд) или берётся из
переменной окружения NEW_USER_PASSWORD.
"""

import argparse
import getpass
import os
import sys

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.database import Database
from app.domain.errors import DomainError
from app.domain.user import UserRole
from app.repositories.postgres import PostgresUserRepository
from app.schemas.auth import RegisterRequest
from app.services.auth_service import AuthService


def create_user(args: argparse.Namespace) -> int:
    password = os.environ.get("NEW_USER_PASSWORD") or getpass.getpass("Пароль: ")
    # те же правила, что у POST /auth/register: иначе можно создать пользователя,
    # который потом не пройдёт валидацию при входе (например, email в зоне .local)
    try:
        data = RegisterRequest(
            email=args.email, phone=args.phone, password=password, full_name=args.full_name
        )
    except ValidationError as exc:
        for error in exc.errors():
            print(f"Ошибка: {error['loc'][0]}: {error['msg']}", file=sys.stderr)
        return 1

    settings = get_settings()
    database = Database.connect(settings, attempts=1)
    try:
        service = AuthService(
            PostgresUserRepository(database.pool),
            jwt_secret=settings.jwt_secret.get_secret_value(),
            jwt_ttl=settings.jwt_ttl,
        )
        user = service.register(**data.model_dump(), role=UserRole(args.role))
    except DomainError as exc:
        print(f"Ошибка: {exc.message}", file=sys.stderr)
        return 1
    finally:
        database.close()

    print(f"Создан пользователь {user.email} с ролью {user.role}, id={user.id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-user", help="создать пользователя с ролью")
    create.add_argument("--email", required=True)
    create.add_argument("--phone", required=True)
    create.add_argument("--full-name", required=True)
    create.add_argument("--role", choices=[r.value for r in UserRole], default=UserRole.ADMIN)
    create.set_defaults(handler=create_user)

    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
