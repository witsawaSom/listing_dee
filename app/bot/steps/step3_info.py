from __future__ import annotations
"""
Step 3: ถามข้อมูลจำเป็นที่ขาด (critical fields + contact)
"""

import logging
import re

from app.services import store, line_bot
from app.services.perplexity import parse_listing_text
from app.bot import state, messages

logger = logging.getLogger(__name__)

# Critical fields ที่ต้องมี
_CRITICAL_FIELDS = {
    "condo_name": "ชื่อโครงการ",
    "area": "ย่าน/ทำเล",
    "price": "ราคา",
    "listing_type": "ประเภท (ขาย/เช่า)",
}


def get_missing_fields(listing: dict, user_info: dict) -> list[str]:
    """เช็ค critical fields + contact info"""
    missing = []
    for k, th in _CRITICAL_FIELDS.items():
        val = str(listing.get(k, "")).strip()
        if val in ("", "null", "None", "Unknown", "ไม่ระบุ"):
            missing.append(th)

    phone = str(user_info.get("phone_no", "")).strip()
    if not phone or phone in ("None", "null", ""):
        missing.append("เบอร์โทรศัพท์")

    return missing


async def process_supplemental_info(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """รับข้อมูลเพิ่มเติม — parse ทั้ง listing info และ contact info"""
    from app.bot.steps.step4_hook import transition_to_choosing_hook

    await line_bot.reply_text_message(reply_token, messages.PROCESSING_INFO)

    listing_id = current_state.get("current_listing_id")

    # พยายาม parse เบอร์โทร + LINE ID จาก text
    phone_match = re.search(r'0\d[\d\-\s]{7,10}', text)
    line_match = re.search(r'@[\w\.\-]+', text)

    if phone_match:
        phone_no = re.sub(r'[\s\-]', '', phone_match.group(0))
        line_address = line_match.group(0) if line_match else ""
        await store.save_user_contact(user_id, phone_no, line_address)

    # Parse listing info via Perplexity
    listing_text = text
    if phone_match:
        listing_text = listing_text.replace(phone_match.group(0), "")
    if line_match:
        listing_text = listing_text.replace(line_match.group(0), "")
    listing_text = listing_text.strip()

    if listing_text:
        try:
            supplement = await parse_listing_text(listing_text)
            non_null = {k: v for k, v in supplement.items() if v not in (None, "", "null", "None", "Unknown", "ไม่ระบุ")}
            if non_null and listing_id:
                await store.save_listing(listing_id, non_null)
        except Exception as e:
            logger.error("parse_listing_text failed: %s", e)

    # Re-check missing fields
    listing = await store.get_listing(listing_id) or {}
    user_info = await store.get_user_state(user_id) or {}
    missing = get_missing_fields(listing, user_info)

    if missing:
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        await line_bot.push_text_message(user_id, messages.still_missing(missing_list_str))
    else:
        await transition_to_choosing_hook(user_id, None, current_state)


async def skip_missing_fields(user_id: str, reply_token: str, current_state: dict) -> None:
    """ข้ามข้อมูลที่ยังขาด"""
    from app.bot.steps.step4_hook import transition_to_choosing_hook
    await transition_to_choosing_hook(user_id, reply_token, current_state)
