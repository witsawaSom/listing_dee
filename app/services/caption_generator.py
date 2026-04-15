"""
Caption & Hashtag generator — uses Perplexity to create
a ready-to-post social media caption and trending hashtags
based on the listing data and the selected hook.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.perplexity import _call_perplexity

logger = logging.getLogger(__name__)


def _build_caption_prompt(listing: dict[str, Any], hook: str) -> str:
    """Build a Perplexity prompt to generate caption + hashtags."""
    condo_name = listing.get("condo_name", "")
    area = listing.get("area", "")
    price = listing.get("price", "")
    listing_type = listing.get("listing_type", "")
    room_size = listing.get("room_size", "")
    near_bts = listing.get("near_bts", "")
    pet = listing.get("pet", None)

    return (
        f"Context:\n"
        f"- Property: {condo_name}\n"
        f"- Area: {area}\n"
        f"- Price: {price} THB\n"
        f"- Type: {listing_type}\n"
        f"- Room size: {room_size}\n"
        f"- Near BTS: {near_bts}\n"
        f"- Pet friendly: {pet}\n"
        f"- Selected Hook: \"{hook}\"\n\n"
        "Task:\n"
        "1. Write a compelling Thai social media caption (2-4 lines) for this property listing, "
        "using the selected hook as inspiration. The caption should be ready to post on TikTok/Instagram Reels.\n"
        "2. Generate 5-7 trending Thai real estate hashtags that are currently popular and relevant to this listing.\n\n"
        "Return EXACTLY this JSON structure without markdown or extra text:\n"
        "{\n"
        '  "caption": "แคปชั่นภาษาไทยพร้อมโพสต์ (ใช้ emoji ได้)",\n'
        '  "hashtags": ["#hashtag1", "#hashtag2", "#hashtag3", "#hashtag4", "#hashtag5"]\n'
        "}"
    )


async def generate_caption_and_hashtags(listing: dict[str, Any], hook: str) -> dict[str, Any]:
    """Generate a social media caption and hashtags via Perplexity.

    Returns
    -------
    dict with keys "caption" (str) and "hashtags" (list[str])
    """
    system_prompt = (
        "You are a Thai Social Media Copywriter specializing in real estate content. "
        "Generate engaging captions and currently trending hashtags for property listings. "
        "ONLY output valid JSON. Do NOT include markdown, commentary, or extra text."
    )

    try:
        result = await _call_perplexity(
            system_prompt,
            _build_caption_prompt(listing, hook),
        )
        # Ensure expected keys exist
        return {
            "caption": result.get("caption", ""),
            "hashtags": result.get("hashtags", []),
        }
    except Exception as exc:
        logger.error("Caption generation failed: %s", exc)
        # Fallback: basic caption + generic hashtags
        condo_name = listing.get("condo_name", "คอนโด")
        area = listing.get("area", "")
        return {
            "caption": f"🏠 {hook}\n📍 {condo_name} {area}\n✨ สนใจทักมาได้เลยค่ะ!",
            "hashtags": [
                "#คอนโด", "#อสังหา", "#คอนโดให้เช่า",
                "#คอนโดขาย", "#RealEstate", f"#{condo_name.replace(' ', '')}",
            ],
        }
