from __future__ import annotations
"""
Step 1: รับชื่อโครงการ → Perplexity parse → ไป collecting_media
"""

import logging
import uuid

from app.services import store, line_bot
from app.services.perplexity import parse_listing_text
from app.services.hooks import format_price
from app.bot import state, messages

logger = logging.getLogger(__name__)


async def process_project_name(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """รับชื่อโครงการจาก user แล้วใช้ Perplexity parse → ไป collecting_media เลย"""
    await line_bot.reply_text_message(reply_token, messages.searching_project(text))

    try:
        researched = await parse_listing_text(text)
        logger.debug("Perplexity parsed: %s", researched)
    except Exception as e:
        logger.error("parse_listing_text failed: %s", e)
        await line_bot.push_text_message(user_id, messages.SEARCH_FAILED)
        return

    listing_id = str(uuid.uuid4())
    try:
        await store.save_listing(listing_id, {"user_id": user_id, **researched})
        logger.debug("Listing saved: %s", listing_id)
    except Exception as e:
        logger.error("save_listing failed: %s", e)

    # สรุปข้อมูลที่ parse ได้ให้ user เห็น
    condo_name = researched.get("condo_name", text)
    area = researched.get("area", "")
    price = researched.get("price", "")
    listing_type = researched.get("listing_type", "")

    info_parts = [f"🏠 โครงการ: {condo_name}"]
    if area and str(area) not in ("null", "None"):
        info_parts.append(f"📍 ทำเล: {area}")
    if price and str(price) not in ("null", "None", "0"):
        info_parts.append(f"💰 ราคา: {format_price(price)}")
    if listing_type and str(listing_type) not in ("null", "None"):
        info_parts.append(f"📌 ประเภท: {listing_type}")
    info_str = "\n".join(info_parts)

    new_state = {**current_state, "status": "collecting_media", "current_listing_id": listing_id, "images_count": 0}
    await state.save_state(user_id, new_state)
    await line_bot.push_text_message(user_id, messages.found_project(info_str))
