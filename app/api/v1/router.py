from fastapi import APIRouter

from app.bot.router import router as bot_router
from app.api.v1.endpoints import packages

api_v1_router = APIRouter(tags=["v1"])

api_v1_router.include_router(bot_router)
api_v1_router.include_router(packages.router)
