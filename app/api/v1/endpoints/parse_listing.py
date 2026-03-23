import logging
import uuid
from fastapi import APIRouter, HTTPException
from app.schemas.parse_listing import ParseListingRequest, ParseListingResponse
from app.services.perplexity import parse_listing_text
from app.services import store

router = APIRouter()
logger = logging.getLogger(__name__)

@router.post(
    "/parse-listing",
    response_model=ParseListingResponse,
    summary="Parse raw condo text to structured database format",
    description="Analyze raw property input to extract exact 18 fields and save to listings table.",
)
async def parse_listing_endpoint(payload: ParseListingRequest):
    if not payload.user_text or not payload.user_text.strip():
        raise HTTPException(
            status_code=400,
            detail="user_text cannot be empty",
        )

    try:
        # Extract fields via Perplexity
        result = await parse_listing_text(payload.user_text)
        
        # Generate listing ID
        listing_id = str(uuid.uuid4())
        user_id = payload.user_id or "anonymous"
        
        # Prepare data for db
        db_data = {
            "user_id": user_id,
            **result
        }
        
        # Save to DB
        await store.save_listing(listing_id, db_data)
        
        # Prepare response
        return ParseListingResponse(
            id=listing_id,
            user_id=user_id,
            **result
        )

    except ValueError as exc:
        logger.error("Failed to parse Perplexity response: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Failed to parse analysis from Perplexity: {exc}",
        )
    except Exception as exc:
        logger.error("Parse Listing API error: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Perplexity service error: {exc}",
        )
