import logging

from fastapi import APIRouter, HTTPException

from app.schemas.trends import TrendsResponse
from app.services.perplexity import fetch_trends

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get(
    "/trends",
    response_model=TrendsResponse,
    summary="Get TikTok real-estate trends (live from Perplexity AI)",
    description=(
        "เรียก Perplexity AI Agent API พร้อม web search แบบ real-time "
        "เพื่อวิเคราะห์เทรนด์ TikTok หมวดอสังหาริมทรัพย์ไทย"
    ),
)
async def get_trends():
    try:
        data = await fetch_trends()
        return TrendsResponse(**data)
    except ValueError as exc:
        logger.error("Failed to parse Perplexity response: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to parse trends data from Perplexity AI: {exc}",
        )
    except Exception as exc:
        logger.error("Perplexity API error: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Perplexity AI service error: {exc}",
        )
