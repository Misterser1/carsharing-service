from uuid import UUID

from psycopg.rows import class_row

from app.domain.errors import NotFoundError
from app.domain.rental import Rental
from app.repositories.interfaces import RentalRepository, normalize_page
from app.repositories.postgres.db import DBTX, translate_errors

ENTITY = "RENTAL"
MESSAGES = {
    # частичные уникальные индексы из миграции: одна незавершённая аренда на авто и на водителя
    "ux_rentals_vehicle_open": "У автомобиля уже есть незавершённая аренда",
    "ux_rentals_driver_open": "У водителя уже есть незавершённая аренда",
    "rentals_driver_id_fkey": "Водитель не найден",
    "rentals_vehicle_id_fkey": "Автомобиль не найден",
    "rentals_tariff_id_fkey": "Тариф не найден",
    "ck_rentals_reservation": "Резерв должен истекать позже момента бронирования",
}

SELECT_RENTAL = """
    SELECT id, driver_id, vehicle_id, tariff_id, start_location_id, end_location_id,
           status, reserved_at, reservation_expires_at, started_at, ended_at,
           start_odometer_km, end_odometer_km, start_fuel_pct, end_fuel_pct, total_amount
    FROM rentals
"""


class PostgresRentalRepository(RentalRepository):
    def __init__(self, db: DBTX) -> None:
        self._db = db

    def create(self, rental: Rental) -> Rental:
        query = """
            INSERT INTO rentals (driver_id, vehicle_id, tariff_id, start_location_id,
                                 status, reservation_expires_at)
            VALUES (%(driver_id)s, %(vehicle_id)s, %(tariff_id)s, %(start_location_id)s,
                    %(status)s, %(reservation_expires_at)s)
            RETURNING id, reserved_at
        """
        params = {
            "driver_id": rental.driver_id,
            "vehicle_id": rental.vehicle_id,
            "tariff_id": rental.tariff_id,
            "start_location_id": rental.start_location_id,
            "status": rental.status,
            "reservation_expires_at": rental.reservation_expires_at,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            rental.id, rental.reserved_at = conn.execute(query, params).fetchone()
        return rental

    def get_by_id(self, rental_id: UUID) -> Rental:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Rental))
            rental = cur.execute(SELECT_RENTAL + "WHERE id = %(id)s", {"id": rental_id}).fetchone()
        if rental is None:
            raise _not_found(rental_id)
        return rental

    def list(self, limit: int, offset: int) -> list[Rental]:
        limit, offset = normalize_page(limit, offset)
        query = (
            SELECT_RENTAL
            + """
            ORDER BY reserved_at DESC, id
            LIMIT %(limit)s OFFSET %(offset)s
        """
        )
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Rental))
            return cur.execute(query, {"limit": limit, "offset": offset}).fetchall()

    def delete(self, rental_id: UUID) -> None:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute("DELETE FROM rentals WHERE id = %(id)s", {"id": rental_id})
            if cur.rowcount == 0:
                raise _not_found(rental_id)


def _not_found(rental_id: UUID) -> NotFoundError:
    return NotFoundError(f"{ENTITY}_NOT_FOUND", "Аренда не найдена", {"rental_id": str(rental_id)})
