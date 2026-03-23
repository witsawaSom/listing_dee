import logging

from fastapi import APIRouter, HTTPException

from app.schemas.enrich_property import (
    EnrichPropertyRequest,
    EnrichPropertyResponse,
)
from app.services.perplexity import enrich_property

router = APIRouter()
logger = logging.getLogger(__name__)

@router.post(
    "/enrich-property",
    response_model=EnrichPropertyResponse,
    summary="Enhance property data with Perplexity AI",
    description="Analyze raw property input to extract and enrich condo info using realtime web search via Perplexity AI.",
)
async def enrich_property_endpoint(payload: EnrichPropertyRequest):
    if not payload.user_raw_input or not payload.user_raw_input.strip():
        raise HTTPException(
            status_code=400,
            detail="user_raw_input cannot be empty",
        )

    try:
        result = await enrich_property(payload.user_raw_input)
        return dict(result)

    except ValueError as exc:
        logger.error("Failed to parse Perplexity response: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to parse analysis from Perplexity: {exc}",
        )
    except Exception as exc:
        logger.error("Perplexity API error: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Perplexity service error: {exc}",
        )
