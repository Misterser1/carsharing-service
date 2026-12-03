"""Доменная сущность «Парковка» (таблица locations)."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class Location:
    name: str
    address: str
    latitude: Decimal  # NUMERIC(9,6): Decimal, а не float — без ошибок округления
    longitude: Decimal
    capacity: int
    is_active: bool = True
    id: int | None = None  # SERIAL, назначает СУБД
