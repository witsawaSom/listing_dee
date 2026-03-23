from fastapi import APIRouter

from app.api.v1.endpoints import analyze_property, confirm_render, trends, enrich_property, line_webhook, generate_storyboard, parse_listing, packages

api_v1_router = APIRouter(tags=["v1"])

api_v1_router.include_router(trends.router)
api_v1_router.include_router(analyze_property.router)
api_v1_router.include_router(confirm_render.router)
api_v1_router.include_router(enrich_property.router)
api_v1_router.include_router(line_webhook.router)
api_v1_router.include_router(generate_storyboard.router)
api_v1_router.include_router(parse_listing.router)
api_v1_router.include_router(packages.router)
