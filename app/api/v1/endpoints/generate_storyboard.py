"""
Storyboard generation endpoint — takes listing data and generates a video storyboard via GPT.
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.storyboard import generate_storyboard
from app.services.hook_shotstack_builder import build_hook_shotstack_json

router = APIRouter()
logger = logging.getLogger(__name__)


class StoryboardRequest(BaseModel):
    """Request body for storyboard generation."""
    condo_name: str
    location: str
    price: str
    room_size: str = ""
    selected_hook: dict  # {"category": "...", "headline": "...", "sub_headline": "..."}
    image_urls: list[str] = []  # URLs or local paths to images
    contact_phone: str = ""
    contact_line: str = ""


class StoryboardFromListingRequest(BaseModel):
    """Generate storyboard from a saved listing (by chat_id)."""
    chat_id: str
    contact_phone: str = ""
    contact_line: str = ""
    hook_index: int = 0  # which hook to use (0-based)


@router.post("/generate-storyboard")
async def api_generate_storyboard(req: StoryboardRequest):
    """Generate a 32-second video storyboard from property data."""
    try:
        result = await generate_storyboard(
            selected_hook=req.selected_hook,
            condo_name=req.condo_name,
            location=req.location,
            price=req.price,
            room_size=req.room_size,
            image_urls=req.image_urls,
            contact_phone=req.contact_phone,
            contact_line=req.contact_line,
        )
        
        listing_data = {
            "condo_name": req.condo_name,
            "area": req.location,
            "price": req.price,
            "hook": req.selected_hook,
            "contact_phone": req.contact_phone,
            "contact_line": req.contact_line
        }
        # Use a dummy user object for the generic storyboard preview
        dummy_user = {"phone_no": req.contact_phone, "line_address": req.contact_line}
        shotstack_payload = build_hook_shotstack_json(listing_data, req.image_urls, dummy_user, hook_type=1, style_type=1)
        
        return {
            "status": "success",
            "storyboard": result,
            "shotstack_payload": shotstack_payload,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Storyboard generation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Storyboard generation failed: {e}")


@router.post("/generate-storyboard-from-listing")
async def api_generate_storyboard_from_listing(req: StoryboardFromListingRequest):
    """Generate storyboard from a completed listing stored in memory."""
    from app.api.v1.endpoints.line_webhook import _memory_state
    from app.services import store

    listing_key = f"listing_{req.chat_id}"
    
    # Try fetching from DB first
    listing = await store.get_listing(listing_key)
    
    # Fallback to in-memory state
    if not listing:
        listing = _memory_state.get(listing_key)

    if not listing:
        raise HTTPException(status_code=404, detail=f"No listing found for chat_id {req.chat_id}")

    # Parse stored JSON fields
    try:
        selected_hooks = json.loads(listing.get("selected_hooks", "[]"))
        media_files = json.loads(listing.get("media_files", "[]"))
    except json.JSONDecodeError:
        selected_hooks = listing.get("selected_hooks", [])
        media_files = listing.get("media_files", [])

    if not selected_hooks:
        raise HTTPException(status_code=400, detail="No hooks found in listing")

    # Pick the requested hook
    hook_idx = min(req.hook_index, len(selected_hooks) - 1)
    selected_hook = selected_hooks[hook_idx]

    # Get image URLs/paths
    image_urls = [f.get("path", "") for f in media_files if f.get("path")]

    try:
        result = await generate_storyboard(
            selected_hook=selected_hook,
            condo_name=listing.get("condo_name", ""),
            location=listing.get("area", ""),
            price=listing.get("price_info", ""),
            room_size=listing.get("room_size", ""),
            image_urls=image_urls,
            contact_phone=req.contact_phone,
            contact_line=req.contact_line,
            contact_info=listing.get("contact_info", ""),
        )
        
        user = await store.get_user_state(req.chat_id) or {"phone_no": req.contact_phone, "line_address": req.contact_line}
        shotstack_payload = build_hook_shotstack_json(listing, image_urls, user, hook_type=1, style_type=1)
        
        # Save back to store for rendering later
        listing["storyboard_json"] = result
        listing["shotstack_payload"] = shotstack_payload
        
        # We need to save as json dumped strings for Supabase compat because columns are likely TEXT or JSONB
        try:
            await store.save_listing(listing_key, listing)
        except Exception as e:
            logger.warning("Could not save to Supabase, updating memory block: %s", e)
            _memory_state[listing_key] = listing
        
        return {
            "status": "success",
            "listing_id": listing.get("listing_id", ""),
            "hook_used": selected_hook,
            "storyboard": result,
            "shotstack_payload": shotstack_payload,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Storyboard generation from listing failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Storyboard generation failed: {e}")
