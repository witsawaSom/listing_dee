from __future__ import annotations
"""
LINE Webhook endpoint + event routing.

Flow (6 steps):
1. ถามชื่อโครงการ           (idle → collecting_media)
2. ถามรูป 1-5 รูป           (collecting_media → waiting_info)
3. ถามข้อมูลจำเป็นที่ขาด     (waiting_info → choosing_hook)
4. ถาม style ที่ต้องการ      (choosing_hook → choosing_hook_type → choosing_style_type → confirming)
5. สรุปที่จะทำ              (confirming → render)
6. ส่ง video, caption, hashtag
"""

import logging

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import line_bot
from app.services.hook_shotstack_builder import build_hook_shotstack_json
from app.services import store
from app.bot import state, messages
from app.bot.steps.step1_project import process_project_name
from app.bot.steps.step2_media import handle_image_logic, transition_to_waiting_info
from app.bot.steps.step3_info import process_supplemental_info, skip_missing_fields
from app.bot.steps.step4_hook import (
    process_hook_selection,
    process_hook_type_selection,
    process_style_type_selection,
)
from app.bot.steps.step6_render import process_confirmation

router = APIRouter()
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Follow Event
# ---------------------------------------------------------------------------

async def handle_follow_event(user_id: str, reply_token: str) -> None:
    """ส่งข้อความต้อนรับเมื่อมีคน Follow Bot"""
    await state.save_state(user_id, {"status": "idle", "images_count": 0, "accumulated_text": ""})
    await line_bot.reply_text_message(reply_token, messages.WELCOME)


# ---------------------------------------------------------------------------
# Event handler (main entry point)
# ---------------------------------------------------------------------------

async def handle_line_event(event: dict) -> None:
    """Main Entry Point: แยกงานตามประเภท Event"""
    event_type = event.get("type")
    user_id = event.get("source", {}).get("userId")
    reply_token = event.get("replyToken")

    if not user_id or not reply_token:
        return

    # ใช้ lock per user เพื่อป้องกัน race condition ตอนส่งรูปหลายรูปพร้อมกัน
    async with state.get_lock(user_id):
        current_state = await state.get_state(user_id)

        logger.debug(
            "user=%s event=%s status=%s listing_id=%s imgs=%s",
            user_id[-6:], event_type,
            current_state.get("status", "?"),
            current_state.get("current_listing_id", "None"),
            current_state.get("images_count", 0),
        )

        if event_type == "follow":
            await handle_follow_event(user_id, reply_token)
        elif event_type == "message":
            await handle_message_event(user_id, reply_token, event, current_state)


async def handle_message_event(user_id: str, reply_token: str, event: dict, current_state: dict) -> None:
    """Router: แยกตามประเภทข้อความ (Text/Image)"""
    message = event.get("message", {})
    msg_type = message.get("type")

    if msg_type == "text":
        await handle_text_logic(user_id, reply_token, message.get("text", "").strip(), current_state)
    elif msg_type == "image":
        await handle_image_logic(user_id, reply_token, message, current_state, event.get("base_url", ""))


# ---------------------------------------------------------------------------
# Text routing — status-based dispatch
# ---------------------------------------------------------------------------

async def handle_text_logic(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """จัดการข้อความตัวอักษรตาม Status ของ User"""
    status = current_state.get("status", "idle")

    # 0. Global Reset Command
    if text in ["เริ่มทำงานใหม่", "เริ่มต้นใหม่"]:
        await state.save_state(user_id, {"status": "idle", "current_listing_id": None, "images_count": 0, "accumulated_text": ""})
        await line_bot.reply_text_message(reply_token, messages.RESET_OK)
        return

    # 1. "พอแล้ว" — เฉพาะตอน collecting_media
    if text in ["สร้าง", "ทำ", "พอแล้ว"] and status == "collecting_media":
        img_count = current_state.get("images_count", 0)
        if img_count < 1:
            await line_bot.reply_text_message(reply_token, messages.MIN_ONE_IMAGE)
            return
        await transition_to_waiting_info(user_id, reply_token, current_state)
        return

    # 2. Status-based dispatch
    if status == "collecting_media":
        await line_bot.reply_text_message(reply_token, messages.WAITING_IMAGE)
    elif status == "waiting_info":
        if text.strip() in ["ข้าม", "skip"]:
            await skip_missing_fields(user_id, reply_token, current_state)
        else:
            await process_supplemental_info(user_id, reply_token, text, current_state)
    elif status == "choosing_hook":
        await process_hook_selection(user_id, reply_token, text, current_state)
    elif status == "choosing_hook_type":
        await process_hook_type_selection(user_id, reply_token, text, current_state)
    elif status == "choosing_style_type":
        await process_style_type_selection(user_id, reply_token, text, current_state)
    elif status == "confirming":
        await process_confirmation(user_id, reply_token, text, current_state)
    else:
        # idle: รอชื่อโครงการ
        await process_project_name(user_id, reply_token, text, current_state)


# ---------------------------------------------------------------------------
# FastAPI Endpoints
# ---------------------------------------------------------------------------

@router.post("/webhook/line")
async def line_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_line_signature: str = Header(None, alias="X-Line-Signature"),
):
    if not x_line_signature:
        raise HTTPException(status_code=400, detail="X-Line-Signature header missing")

    body_bytes = await request.body()
    if not line_bot.verify_signature(body_bytes, x_line_signature):
        raise HTTPException(status_code=400, detail="Invalid signature")

    try:
        payload = await request.json()
        base_url = str(request.base_url).rstrip("/")
        for event in payload.get("events", []):
            event["base_url"] = base_url
            background_tasks.add_task(handle_line_event, event)
    except Exception as e:
        logger.error("Error parsing LINE webhook payload: %s", e)
        raise HTTPException(status_code=400, detail="Bad request payload")

    return "OK"


@router.get("/webhook/line/debug/data")
async def debug_data():
    mem = state.get_memory_state()
    listings = {k: v for k, v in mem.items() if k.startswith("listing_")}
    user_states = {k: v for k, v in mem.items() if not k.startswith("listing_")}
    return {
        "user_states": user_states,
        "listings": listings,
        "total_users": len(user_states),
        "total_listings": len(listings),
    }


@router.get("/webhook/line/debug/shotstack/{user_id}")
async def debug_shotstack_json(user_id: str):
    """Debug endpoint to preview the Shotstack JSON payload."""
    current_state = await state.get_state(user_id)
    listing_id = current_state.get("current_listing_id")
    if not listing_id:
        listing_id = user_id

    user = await store.get_user_state(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    listing = await store.get_listing(listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found")

    image_urls = await store.get_listing_images(listing_id)
    payload = build_hook_shotstack_json(listing, image_urls, user, hook_type=1, style_type=1)
    return payload
