from contextlib import ExitStack
from types import TracebackType

from psycopg_pool import ConnectionPool

from app.repositories.interfaces import UnitOfWork
from app.repositories.postgres.db import Tx
from app.repositories.postgres.locations import PostgresLocationRepository
from app.repositories.postgres.rentals import PostgresRentalRepository
from app.repositories.postgres.users import PostgresUserRepository
from app.repositories.postgres.vehicles import PostgresVehicleRepository


class PostgresUnitOfWork(UnitOfWork):
    """Берёт одно соединение из пула, открывает транзакцию и выдаёт репозитории,
    привязанные к ней. COMMIT — при нормальном выходе из with, ROLLBACK — при исключении."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool
        self._stack: ExitStack | None = None

    def __enter__(self) -> "PostgresUnitOfWork":
        stack = ExitStack()
        conn = stack.enter_context(self._pool.connection())
        stack.enter_context(conn.transaction())  # BEGIN
        tx = Tx(conn)
        self.users = PostgresUserRepository(tx)
        self.locations = PostgresLocationRepository(tx)
        self.vehicles = PostgresVehicleRepository(tx)
        self.rentals = PostgresRentalRepository(tx)
        self._stack = stack
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # транзакция: COMMIT или ROLLBACK по exc; затем соединение возвращается в пул
        stack, self._stack = self._stack, None
        stack.__exit__(exc_type, exc, tb)
