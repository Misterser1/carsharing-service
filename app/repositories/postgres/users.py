from uuid import UUID

from psycopg.rows import class_row

from app.domain.errors import NotFoundError
from app.domain.user import User
from app.repositories.interfaces import UserRepository, normalize_page
from app.repositories.postgres.db import DBTX, translate_errors

ENTITY = "USER"
MESSAGES = {
    "uq_users_email": "Пользователь с таким email уже зарегистрирован",
    "uq_users_phone": "Пользователь с таким телефоном уже зарегистрирован",
    "ck_users_email_lower": "Email должен быть записан строчными буквами",
}


class PostgresUserRepository(UserRepository):
    def __init__(self, db: DBTX) -> None:
        self._db = db

    def create(self, user: User) -> User:
        query = """
            INSERT INTO users (email, phone, password_hash, full_name, role, status)
            VALUES (%(email)s, %(phone)s, %(password_hash)s, %(full_name)s,
                    %(role)s, %(status)s)
            RETURNING id, created_at, updated_at
        """
        params = {
            "email": user.email,
            "phone": user.phone,
            "password_hash": user.password_hash,
            "full_name": user.full_name,
            "role": user.role,
            "status": user.status,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            user.id, user.created_at, user.updated_at = conn.execute(query, params).fetchone()
        return user

    def get_by_id(self, user_id: UUID) -> User:
        query = """
            SELECT id, email, phone, password_hash, full_name, role, status,
                   created_at, updated_at
            FROM users
            WHERE id = %(id)s
        """
        return self._fetch_one(query, {"id": user_id})

    def get_by_email(self, email: str) -> User:
        # email передаётся параметром: даже "' OR '1'='1" будет просто строкой для сравнения
        query = """
            SELECT id, email, phone, password_hash, full_name, role, status,
                   created_at, updated_at
            FROM users
            WHERE email = %(email)s
        """
        return self._fetch_one(query, {"email": email})

    def list(self, limit: int, offset: int) -> list[User]:
        limit, offset = normalize_page(limit, offset)
        query = """
            SELECT id, email, phone, password_hash, full_name, role, status,
                   created_at, updated_at
            FROM users
            ORDER BY created_at DESC, id
            LIMIT %(limit)s OFFSET %(offset)s
        """
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(User))
            return cur.execute(query, {"limit": limit, "offset": offset}).fetchall()

    def delete(self, user_id: UUID) -> None:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute("DELETE FROM users WHERE id = %(id)s", {"id": user_id})
            if cur.rowcount == 0:
                raise _not_found(user_id)

    def _fetch_one(self, query: str, params: dict) -> User:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            user = conn.cursor(row_factory=class_row(User)).execute(query, params).fetchone()
        if user is None:
            raise NotFoundError(f"{ENTITY}_NOT_FOUND", "Пользователь не найден")
        return user


def _not_found(user_id: UUID) -> NotFoundError:
    return NotFoundError(f"{ENTITY}_NOT_FOUND", "Пользователь не найден", {"id": str(user_id)})
