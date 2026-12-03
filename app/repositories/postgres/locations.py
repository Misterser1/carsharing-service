from psycopg.rows import class_row

from app.domain.errors import NotFoundError
from app.domain.location import Location
from app.repositories.interfaces import LocationRepository, normalize_page
from app.repositories.postgres.db import DBTX, translate_errors

ENTITY = "LOCATION"
MESSAGES = {
    "ck_locations_lat": "Широта должна быть от -90 до 90",
    "ck_locations_lng": "Долгота должна быть от -180 до 180",
    "ck_locations_capacity": "Вместимость парковки должна быть больше нуля",
    "rentals_start_location_id_fkey": "С парковки начинались аренды — её нельзя удалить",
    "rentals_end_location_id_fkey": "На парковке завершались аренды — её нельзя удалить",
}


class PostgresLocationRepository(LocationRepository):
    def __init__(self, db: DBTX) -> None:
        self._db = db

    def create(self, location: Location) -> Location:
        query = """
            INSERT INTO locations (name, address, latitude, longitude, capacity, is_active)
            VALUES (%(name)s, %(address)s, %(latitude)s, %(longitude)s,
                    %(capacity)s, %(is_active)s)
            RETURNING id
        """
        params = {
            "name": location.name,
            "address": location.address,
            "latitude": location.latitude,
            "longitude": location.longitude,
            "capacity": location.capacity,
            "is_active": location.is_active,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            (location.id,) = conn.execute(query, params).fetchone()
        return location

    def get_by_id(self, location_id: int) -> Location:
        query = """
            SELECT id, name, address, latitude, longitude, capacity, is_active
            FROM locations
            WHERE id = %(id)s
        """
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Location))
            location = cur.execute(query, {"id": location_id}).fetchone()
        if location is None:
            raise _not_found(location_id)
        return location

    def list(self, limit: int, offset: int) -> list[Location]:
        limit, offset = normalize_page(limit, offset)
        # created_at у парковок нет — порядок по первичному ключу, он уникален
        query = """
            SELECT id, name, address, latitude, longitude, capacity, is_active
            FROM locations
            ORDER BY id
            LIMIT %(limit)s OFFSET %(offset)s
        """
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Location))
            return cur.execute(query, {"limit": limit, "offset": offset}).fetchall()

    def delete(self, location_id: int) -> None:
        # у автомобилей на этой парковке location_id станет NULL (ON DELETE SET NULL),
        # а если на парковку ссылаются аренды — RESTRICT, ConflictError
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute("DELETE FROM locations WHERE id = %(id)s", {"id": location_id})
            if cur.rowcount == 0:
                raise _not_found(location_id)


def _not_found(location_id: int) -> NotFoundError:
    return NotFoundError(f"{ENTITY}_NOT_FOUND", "Парковка не найдена", {"id": location_id})
