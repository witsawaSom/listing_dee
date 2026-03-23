import logging
import uuid

from fastapi import APIRouter, HTTPException

from app.schemas.analyze_property import (
    AnalyzePropertyRequest,
    AnalyzePropertyResponse,
    VideoPreview,
)
from app.services.openai_vision import analyze_property_images
from app.services import store

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/analyze-property",
    response_model=AnalyzePropertyResponse,
    summary="Analyze property with GPT-4o Vision",
    description=(
        "ส่งรูปภาพอสังหาริมทรัพย์ + รายละเอียด + เทรนด์ปัจจุบัน "
        "ให้ GPT-4o Vision วิเคราะห์และสร้าง TikTok video plan "
        "ครบทั้ง hook, storyboard, mood, เพลง, caption และ hashtags"
    ),
)
async def analyze_property(payload: AnalyzePropertyRequest):
    if not payload.image_urls:
        raise HTTPException(
            status_code=400,
            detail="image_urls must contain at least 1 image URL",
        )
    if len(payload.image_urls) > 10:
        raise HTTPException(
            status_code=400,
            detail="Maximum 10 images allowed",
        )

    try:
        # Convert property_details to dict for the service
        prop_dict = (
            payload.property_details.model_dump(exclude_none=True)
            if payload.property_details
            else None
        )

        result = await analyze_property_images(
            image_urls=payload.image_urls,
            property_details=prop_dict,
            current_trend=payload.current_trend,
        )

        analysis_id = f"job_{uuid.uuid4().hex[:6]}"

        # Save to store for confirm-render to use later
        await store.save_analysis(analysis_id, {
            "image_urls": payload.image_urls,
            "property_details": prop_dict,
            "current_trend": payload.current_trend,
            "video_preview": result,
        })

        return AnalyzePropertyResponse(
            analysis_id=analysis_id,
            video_preview=VideoPreview(**result),
        )

    except ValueError as exc:
        if "Database connection" in str(exc) or "configuration missing" in str(exc):
            logger.error("Configuration error: %s", exc)
            raise HTTPException(status_code=500, detail=str(exc))
        logger.error("Failed to parse GPT-4o response: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to parse analysis from GPT-4o: {exc}",
        )
    except RuntimeError as exc:
        logger.error("Database save failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
    except Exception as exc:
        logger.error("OpenAI API error: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"OpenAI service error: {exc}",
        )
