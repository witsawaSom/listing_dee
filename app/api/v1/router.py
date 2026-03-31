from fastapi import APIRouter

from app.api.v1.endpoints import line_webhook, packages

api_v1_router = APIRouter(tags=["v1"])

api_v1_router.include_router(line_webhook.router)
api_v1_router.include_router(packages.router)
