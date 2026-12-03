from uuid import UUID

from psycopg.rows import class_row

from app.domain.errors import NotFoundError
from app.domain.vehicle import Vehicle, VehicleStatus
from app.repositories.interfaces import VehicleRepository, normalize_page
from app.repositories.postgres.db import DBTX, translate_errors

ENTITY = "VEHICLE"
MESSAGES = {
    "uq_vehicles_plate_number": "Автомобиль с таким госномером уже зарегистрирован",
    "uq_vehicles_vin": "Автомобиль с таким VIN уже зарегистрирован",
    "pk_vehicle_features": "Опция указана дважды",
    "vehicles_model_id_fkey": "Модель автомобиля не найдена",
    "vehicles_location_id_fkey": "Парковка не найдена",
    "vehicle_features_feature_id_fkey": "Опция оснащения не найдена",
    "rentals_vehicle_id_fkey": "По автомобилю есть аренды — его нельзя удалить, только списать",
    "ck_vehicles_plate_upper": "Госномер должен быть записан заглавными буквами",
    "ck_vehicles_year": "Год выпуска должен быть от 2000 до 2100",
    "ck_vehicles_odometer": "Пробег не может быть отрицательным",
    "ck_vehicles_fuel": "Уровень топлива должен быть от 0 до 100",
}

# Явный список столбцов вместо SELECT *; опции собираются из таблицы связи N:M.
# Запросы ниже склеиваются только из этих констант — значения всегда передаются параметрами.
SELECT_VEHICLE = """
    SELECT v.id, v.model_id, v.location_id, v.plate_number, v.vin, v.year, v.color,
           v.status, v.odometer_km, v.fuel_level_pct, v.latitude, v.longitude,
           v.created_at, v.updated_at,
           ARRAY(SELECT vf.feature_id FROM vehicle_features vf
                 WHERE vf.vehicle_id = v.id ORDER BY vf.feature_id) AS feature_ids
    FROM vehicles v
"""
# NULL в параметре фильтра означает «без фильтра»: текст запроса один на все случаи
FILTER = """
    WHERE (%(status)s::vehicle_status IS NULL OR v.status = %(status)s::vehicle_status)
      AND (%(location_id)s::int IS NULL OR v.location_id = %(location_id)s::int)
"""


class PostgresVehicleRepository(VehicleRepository):
    def __init__(self, db: DBTX) -> None:
        self._db = db

    def create(self, vehicle: Vehicle) -> Vehicle:
        insert_vehicle = """
            INSERT INTO vehicles (model_id, location_id, plate_number, vin, year, color,
                                  status, odometer_km, fuel_level_pct, latitude, longitude)
            VALUES (%(model_id)s, %(location_id)s, %(plate_number)s, %(vin)s, %(year)s,
                    %(color)s, %(status)s, %(odometer_km)s, %(fuel_level_pct)s,
                    %(latitude)s, %(longitude)s)
            RETURNING id, created_at, updated_at
        """
        insert_features = """
            INSERT INTO vehicle_features (vehicle_id, feature_id)
            SELECT %(vehicle_id)s, unnest(%(feature_ids)s::smallint[])
        """
        params = {
            "model_id": vehicle.model_id,
            "location_id": vehicle.location_id,
            "plate_number": vehicle.plate_number,
            "vin": vehicle.vin,
            "year": vehicle.year,
            "color": vehicle.color,
            "status": vehicle.status,
            "odometer_km": vehicle.odometer_km,
            "fuel_level_pct": vehicle.fuel_level_pct,
            "latitude": vehicle.latitude,
            "longitude": vehicle.longitude,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            # автомобиль и его опции сохраняются вместе или не сохраняются вовсе
            with conn.transaction():
                row = conn.execute(insert_vehicle, params).fetchone()
                vehicle.id, vehicle.created_at, vehicle.updated_at = row
                if vehicle.feature_ids:
                    conn.execute(
                        insert_features,
                        {"vehicle_id": vehicle.id, "feature_ids": vehicle.feature_ids},
                    )
        return vehicle

    def get_by_id(self, vehicle_id: UUID) -> Vehicle:
        return self._fetch_one(SELECT_VEHICLE + "WHERE v.id = %(id)s", vehicle_id)

    def get_for_update(self, vehicle_id: UUID) -> Vehicle:
        # FOR UPDATE OF v: строка автомобиля заблокирована до конца транзакции —
        # параллельная транзакция с тем же запросом будет ждать её COMMIT/ROLLBACK
        return self._fetch_one(SELECT_VEHICLE + "WHERE v.id = %(id)s FOR UPDATE OF v", vehicle_id)

    def list(
        self,
        limit: int,
        offset: int,
        *,
        status: VehicleStatus | None = None,
        location_id: int | None = None,
    ) -> list[Vehicle]:
        limit, offset = normalize_page(limit, offset)
        # id в ORDER BY делает порядок однозначным при одинаковом created_at
        query = (
            SELECT_VEHICLE
            + FILTER
            + """
            ORDER BY v.created_at DESC, v.id
            LIMIT %(limit)s OFFSET %(offset)s
        """
        )
        params = {"status": status, "location_id": location_id, "limit": limit, "offset": offset}
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            return conn.cursor(row_factory=class_row(Vehicle)).execute(query, params).fetchall()

    def count(self, *, status: VehicleStatus | None = None, location_id: int | None = None) -> int:
        query = "SELECT count(*) FROM vehicles v" + FILTER
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            row = conn.execute(query, {"status": status, "location_id": location_id}).fetchone()
        return row[0]

    def update(self, vehicle: Vehicle) -> Vehicle:
        query = """
            UPDATE vehicles
            SET location_id = %(location_id)s, color = %(color)s, status = %(status)s,
                odometer_km = %(odometer_km)s, fuel_level_pct = %(fuel_level_pct)s,
                latitude = %(latitude)s, longitude = %(longitude)s, updated_at = now()
            WHERE id = %(id)s
            RETURNING updated_at
        """
        params = {
            "id": vehicle.id,
            "location_id": vehicle.location_id,
            "color": vehicle.color,
            "status": vehicle.status,
            "odometer_km": vehicle.odometer_km,
            "fuel_level_pct": vehicle.fuel_level_pct,
            "latitude": vehicle.latitude,
            "longitude": vehicle.longitude,
        }
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute(query, params)
            if cur.rowcount == 0:  # такого id нет — изменять нечего
                raise _not_found(vehicle.id)
            (vehicle.updated_at,) = cur.fetchone()
        return vehicle

    def delete(self, vehicle_id: UUID) -> None:
        # опции и журнал показаний удалятся каскадом, а если есть аренды — RESTRICT, ConflictError
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.execute("DELETE FROM vehicles WHERE id = %(id)s", {"id": vehicle_id})
            if cur.rowcount == 0:
                raise _not_found(vehicle_id)

    def _fetch_one(self, query: str, vehicle_id: UUID) -> Vehicle:
        with self._db.connection() as conn, translate_errors(ENTITY, MESSAGES):
            cur = conn.cursor(row_factory=class_row(Vehicle))
            vehicle = cur.execute(query, {"id": vehicle_id}).fetchone()
        if vehicle is None:
            raise _not_found(vehicle_id)
        return vehicle


def _not_found(vehicle_id: UUID | None) -> NotFoundError:
    return NotFoundError(
        f"{ENTITY}_NOT_FOUND", "Автомобиль не найден", {"vehicle_id": str(vehicle_id)}
    )
