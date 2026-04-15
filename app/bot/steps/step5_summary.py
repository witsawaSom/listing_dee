from __future__ import annotations
"""
Step 5: แสดงสรุปข้อมูลทั้งหมดก่อนยืนยัน
"""

import logging

from app.services import store, line_bot
from app.services.hooks import format_price
from app.bot import state, messages

logger = logging.getLogger(__name__)


def _safe_val(d: dict, key: str, default: str = "-"):
    """ดึงค่าจาก dict โดย return default ถ้าเป็น null/None/empty"""
    v = d.get(key)
    if v is None or str(v).strip() in ("", "null", "None", "ไม่ระบุ", "Unknown"):
        return default
    return v


async def show_summary(user_id: str, reply_token, current_state: dict) -> None:
    """แสดงสรุปข้อมูลทั้งหมดก่อนยืนยัน"""
    listing_id = current_state.get("current_listing_id")

    # Guard: ถ้าไม่มี listing_id → ดึงข้อมูลไม่ได้
    listing = {}
    if listing_id:
        try:
            listing = await store.get_listing(listing_id) or {}
        except Exception as e:
            logger.error("get_listing failed for %s: %s", listing_id, e)

    user_info = await state.get_state(user_id)

    condo_name = _safe_val(listing, "condo_name")
    area = _safe_val(listing, "area")
    price = _safe_val(listing, "price")
    if price != "-":
        try:
            price = format_price(price)
        except Exception:
            pass
    listing_type = _safe_val(listing, "listing_type")
    selected_hook = current_state.get("selected_hook", "-")
    hook_type = current_state.get("hook_type", 1)
    style_type = current_state.get("style_type", 1)
    img_count = current_state.get("images_count", 0)
    phone = _safe_val(user_info, "phone_no")
    line_addr = _safe_val(user_info, "line_address")

    text = messages.summary(
        condo_name, area, price, listing_type,
        img_count, selected_hook, hook_type, style_type,
        phone, line_addr
    )

    if reply_token:
        await line_bot.reply_text_message(reply_token, text)
    else:
        await line_bot.push_text_message(user_id, text)
