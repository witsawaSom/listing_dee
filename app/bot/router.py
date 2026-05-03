from __future__ import annotations
import logging

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import line_bot
from app.bot import state, messages
from app.services import workflow

router = APIRouter()
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Follow Event
# ---------------------------------------------------------------------------

async def handle_follow_event(user_id: str, reply_token: str) -> None:
    """ส่งข้อความต้อนรับเมื่อมีคน Follow Bot"""
    await state.save_state(user_id, {"current_state": "idle", "last_context": {}})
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

    async with state.get_lock(user_id):
        current_state = await state.get_state(user_id)

        logger.info(
            "user=%s event=%s status=%s",
            user_id[-6:], event_type,
            current_state.get("current_state", "idle")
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
        await handle_image_logic(user_id, reply_token, message, current_state)

# ---------------------------------------------------------------------------
# Text routing — status-based dispatch
# ---------------------------------------------------------------------------

async def handle_text_logic(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """จัดการข้อความตัวอักษรตาม Status ของ User"""
    status = current_state.get("current_state", "idle")

    # Global Reset Command
    if text in ["เริ่มทำงานใหม่", "เริ่มต้นใหม่"]:
        await state.save_state(user_id, {"current_state": "idle", "last_context": {}})
        await line_bot.reply_text_message(reply_token, messages.RESET_OK)
        return

    if status == "idle":
        await workflow.process_state_0_location(user_id, reply_token, text, current_state)
    elif status == "awaiting_images":
        if text in ["สร้าง", "ทำ", "พอแล้ว"]:
            await workflow.process_state_1_images(user_id, current_state)
        else:
            await line_bot.reply_text_message(reply_token, "กรุณาส่งรูปภาพ หรือพิมพ์ 'พอแล้ว' เพื่อดำเนินการต่อ")
    elif status == "awaiting_hook_selection":
        await workflow.process_state_2_selection(user_id, text, current_state)
    else:
        await line_bot.reply_text_message(reply_token, "ระบบกำลังประมวลผล กรุณารอสักครู่...")

# ---------------------------------------------------------------------------
# Image routing
# ---------------------------------------------------------------------------

async def handle_image_logic(user_id: str, reply_token: str, message: dict, current_state: dict) -> None:
    """รับรูปภาพและเก็บลง State (จนกว่าจะพอ)"""
    status = current_state.get("current_state", "idle")
    
    if status != "awaiting_images":
        await line_bot.reply_text_message(reply_token, "กรุณาระบุชื่อคอนโดก่อนส่งรูปภาพครับ")
        return
        
    msg_id = message.get("id")
    context = current_state.get("last_context", {})
    images = context.get("images", [])
    
    images.append(msg_id)
    context["images"] = images
    
    new_state = {
        "current_state": "awaiting_images",
        "last_context": context
    }
    await state.save_state(user_id, new_state)
    
    img_count = len(images)
    if img_count < 6:
        # Acknowledge but wait for more
        pass # Optional: could push a subtle notification
    else:
        # Auto trigger when 6 images reached
        await workflow.process_state_1_images(user_id, new_state)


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
    return {
        "user_states": mem,
        "total_users": len(mem)
    }
