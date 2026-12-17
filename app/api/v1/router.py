from fastapi import APIRouter

from app.api import health
from app.api.v1 import auth, rentals, vehicles

api_router = APIRouter(prefix="/api/v1")
# /api/v1/health — по заданию ЛР3; /health без префикса тоже остаётся (для балансировщика)
api_router.include_router(health.router)
# публичные: /auth/register, /auth/login; /me, /vehicles, /rentals требуют JWT
api_router.include_router(auth.router)
api_router.include_router(vehicles.router)
api_router.include_router(rentals.router)
