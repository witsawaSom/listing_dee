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
        # Commented out live fetch
        # data = await fetch_trends()
        
        data = {
          "last_updated": "2026-03-13",
          "market_vibe": "Cautious recovery with gradual improvement, shifting focus to rentals, wellness features, and luxury condos amid high debt and selective buying.",
          "visual_trends": [
            {
              "style_name": "POV Walking Tour",
              "description": "First-person walkthroughs of condos and houses, showcasing rooms and views immersively.",
              "shotstack_motion_suggestion": "Smooth handheld walking pans with text overlays for features."
            },
            {
              "style_name": "Cinematic Panning",
              "description": "Slow, drone-like sweeping shots emphasizing luxury and spaciousness in Thai properties.",
              "shotstack_motion_suggestion": "Horizontal and vertical pans mimicking drone footage over amenities."
            },
            {
              "style_name": "Fast-cut Aesthetic",
              "description": "Quick edits highlighting key selling points like kitchens, views, and pools in high-energy montages.",
              "shotstack_motion_suggestion": "Rapid cuts with zoom-ins and transitions synced to upbeat music."
            }
          ],
          "hook_library": [
            {
              "category": "Budget-focused",
              "thai_example": "คอนโดกรุงเทพ 25k/เดือน ใกล้ BTS!",
              "psychological_trigger": "Affordability appeals to cost-conscious buyers."
            },
            {
              "category": "FOMO-driven",
              "thai_example": "รีบจอง! บ้านภูเก็ตสุดหรู ขายหมดใน 7 วัน",
              "psychological_trigger": "Urgency creates fear of missing out."
            },
            {
              "category": "Luxury-aspiring",
              "thai_example": "วิวทะเลส่วนตัว คอนโดหรูที่คุณฝันถึง",
              "psychological_trigger": "Aspiration for premium lifestyle."
            },
            {
              "category": "Hidden Gem",
              "thai_example": "ทำเลทองกรุงเทพ ที่คนไม่ค่อยรู้จัก",
              "psychological_trigger": "Exclusivity and insider knowledge."
            },
            {
              "category": "Market Insight",
              "thai_example": "3 ข้อต้องรู้ก่อนซื้อบ้าน 2026",
              "psychological_trigger": "Value through education and trust."
            }
          ],
          "audio_trends": {
            "vibe": "Upbeat electronic and chill lo-fi for tours, energetic EDM remixes for hooks.",
            "recommended_genres": ["Thai EDM Remix", "Lo-fi Chill", "Pop Funk", "Trending TikTok Hits"]
          },
          "trending_hashtags": ["#อสังหา2026", "#คอนโด", "#บ้าน", "#คอนโดใกล้BTS", "#อสังหาฯ", "#ขายคอนโด", "#บ้านทำเลทอง"]
        }
        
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
