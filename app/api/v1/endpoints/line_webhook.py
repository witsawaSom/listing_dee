"""
LINE Webhook endpoint — handles incoming messages from LINE users.
"""

import logging
import uuid
import base64
import asyncio
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import store, line_bot
from app.services.perplexity import parse_listing_text
from app.services.hooks import generate_hooks
from app.services.vision import analyze_room_image
from app.services.shotstack_builder import build_shotstack_json_v2
from app.services.shotstack import render_video, get_render_status

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory fallback state
_memory_state: dict[str, dict[str, Any]] = {}

async def _get_state(user_id: str) -> dict:
    try:
        state = await store.get_user_state(user_id)
        if state is not None:
            return state
    except Exception:
        pass
    return _memory_state.get(user_id, {})

async def _save_state(user_id: str, data: dict) -> None:
    _memory_state[user_id] = data
    try:
        await store.save_user_state(user_id, data)
    except Exception:
        pass

# ---------------------------------------------------------------------------
# Event handler
# ---------------------------------------------------------------------------

async def handle_line_event(event: dict) -> None:
    """Main Entry Point: แยกงานตามประเภท Event"""
    event_type = event.get("type")
    user_id = event.get("source", {}).get("userId")
    reply_token = event.get("replyToken")

    if not user_id or not reply_token: return

    # ดึง State ปัจจุบันออกมาเตรียมไว้
    state = await _get_state(user_id)

    if event_type == "follow":
        await handle_follow_event(user_id, reply_token)
    elif event_type == "message":
        await handle_message_event(user_id, reply_token, event, state)

async def handle_message_event(user_id, reply_token, event, state):
    """Router สำหรับ Message: แยกตามประเภทข้อความ (Text/Image)"""
    message = event.get("message", {})
    msg_type = message.get("type")

    if msg_type == "text":
        await handle_text_logic(user_id, reply_token, message.get("text", "").strip(), state)
    elif msg_type == "image":
        await handle_image_logic(user_id, reply_token, message, state, event.get("base_url", ""))

# ---------------------------------------------------------
# TEXT LOGIC HANDLERS
# ---------------------------------------------------------

async def handle_text_logic(user_id, reply_token, text, state):
    """จัดการข้อความตัวอักษรตาม Status ของ User"""
    status = state.get("status", "idle")

    # 0. Global Reset Command
    if text == "เริ่มทำงานใหม่":
        await _save_state(user_id, {"status": "idle", "current_listing_id": None, "images_count": 0, "accumulated_text": ""})
        greeting = (
            "เริ่มต้นใหม่เรียบร้อยค่ะ 🔄\n\n"
            "พี่สามารถส่งรายละเอียดโครงการที่ต้องการขายหรือเช่าพร้อมรูปภาพไม่เกิน 5 รูปมาให้หนูได้เลยค่ะ"
        )
        await line_bot.reply_text_message(reply_token, greeting)
        return

    # 1. Global Commands (คำสั่งลัดที่ใช้ได้เกือบทุกสถานะ ยกเว้นตอนรอยืนยัน render)
    if text in ["สร้าง", "ทำ", "พอแล้ว"] and status not in ("waiting_render_confirm", "choosing_hook"):
        await trigger_hook_generation(user_id, reply_token, state)
        return

    # 2. State-based Logic
    if status == "choosing_hook":
        await process_hook_selection(user_id, reply_token, text, state)
    elif status == "waiting_render_confirm":
        await process_render_confirmation(user_id, reply_token, text, state)
    elif status == "waiting_contact_info":
        await process_contact_info(user_id, reply_token, text, state)
    else:
        # สถานะ idle หรือ waiting_info ให้ไปรวมข้อมูล Listing
        await process_listing_parsing(user_id, reply_token, text, state)

async def process_listing_parsing(user_id, reply_token, text, state):
    """วิเคราะห์ข้อมูลคอนโดจาก Text"""
    acc = state.get("accumulated_text", "")
    combined = f"{acc}\n{text}" if acc else text

    try:
        parsed_data = await parse_listing_text(combined)
    except Exception as e:
        logger.error("parse_listing_text failed: %s", e)
        await line_bot.reply_text_message(
            reply_token,
            "ขออภัยค่ะ หนูประมวลผลข้อมูลไม่ได้ช่วงนี้ รบกวนลองส่งรายละเอียดใหม่อีกครั้งนะคะ 🙏"
        )
        return

    listing_id = state.get("current_listing_id") or str(uuid.uuid4())

    try:
        await store.save_listing(listing_id, {"user_id": user_id, **parsed_data})
    except Exception as e:
        logger.error("save_listing failed: %s", e)

    # เช็กข้อมูลสำคัญ (Condo Name, Area, Price, Type)
    critical_fields = {
        "condo_name": "ชื่อโครงการ",
        "area": "ย่าน/ทำเล",
        "price": "ราคา",
        "listing_type": "ประเภท (ขาย/เช่า)",
    }

    missing = []
    for k, th_name in critical_fields.items():
        val = parsed_data.get(k)
        if val in ("Unknown", "null", "ไม่ระบุ", "None", None, ""):
            missing.append(th_name)

    if missing:
        new_state = {**state, "status": "waiting_info", "accumulated_text": combined, "current_listing_id": listing_id}
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        await line_bot.reply_text_message(reply_token, f"หนูได้ข้อมูลแล้วค่ะ แต่ยังขาดข้อมูลสำคัญ ดังนี้:\n{missing_list_str}\n\nรบกวนพิมพ์บอกเพิ่มหน่อยนะคะ!")
    else:
        new_state = {**state, "status": "collecting_images", "accumulated_text": combined, "current_listing_id": listing_id}
        await line_bot.reply_text_message(reply_token, "ข้อมูลครบค่ะ! ส่งรูปมาได้เลย (1-5 รูป) หรือพิมพ์ 'สร้าง' ได้เลยค่ะ 📸")

    await _save_state(user_id, new_state)

# ---------------------------------------------------------
# IMAGE LOGIC HANDLERS
# ---------------------------------------------------------

async def handle_image_logic(user_id, reply_token, message, state, base_url):
    """ดาวน์โหลด วิเคราะห์ และเก็บรูปภาพ"""
    listing_id = state.get("current_listing_id") or str(uuid.uuid4())

    # ดึง count จาก DB ตรงๆ เพื่อป้องกัน race condition กรณีส่งรูปหลายรูปพร้อมกัน
    try:
        current_images = await store.get_listing_images(listing_id)
        img_count = len(current_images) if current_images else 0
    except Exception:
        img_count = state.get("images_count", 0)

    if img_count >= 5:
        await trigger_hook_generation(user_id, reply_token, state)
        return

    try:
        # Download & AI Analysis
        file_path = await line_bot.download_content(message.get("id"))
        full_url = f"{base_url}/{file_path}" if base_url else file_path

        with open(file_path, "rb") as f:
            ai_label = await analyze_room_image(base64.b64encode(f.read()).decode('utf-8'))

        await store.save_image_record(listing_id, full_url, ai_label, img_count + 1)

        new_img_count = img_count + 1
        new_state = {**state, "images_count": new_img_count, "current_listing_id": listing_id, "status": "collecting_images"}

        remaining = 5 - new_img_count
        if new_img_count >= 5:
            await trigger_hook_generation(user_id, reply_token, new_state)
        elif remaining == 1:
            await line_bot.reply_text_message(
                reply_token,
                f"ได้รับรูปที่ {new_img_count} ({ai_label}) แล้วค่ะ 📸\nส่งรูปได้อีก 1 รูป หรือพิมพ์ 'สร้าง' เพื่อเริ่มสร้างวิดีโอได้เลยค่ะ!"
            )
            await _save_state(user_id, new_state)
        else:
            await line_bot.reply_text_message(
                reply_token,
                f"ได้รับรูปที่ {new_img_count} ({ai_label}) แล้วค่ะ 📸\nส่งรูปเพิ่มได้อีก {remaining} รูป หรือพิมพ์ 'สร้าง' เพื่อเริ่มสร้างวิดีโอได้เลยค่ะ!"
            )
            await _save_state(user_id, new_state)

    except Exception as e:
        logger.error("handle_image_logic error: %s", e)
        await line_bot.reply_text_message(reply_token, "หนูโหลดรูปไม่ได้ รบกวนส่งใหม่นะคะ 🙏")

# ---------------------------------------------------------
# HELPER ACTIONS
# ---------------------------------------------------------

async def trigger_hook_generation(user_id, reply_token, state):
    """เปลี่ยนสถานะไปขั้นสร้าง Hook"""
    listing_id = state.get("current_listing_id")
    if not listing_id:
        await line_bot.reply_text_message(reply_token, "ยังไม่มีข้อมูลอสังหาค่ะ รบกวนส่งรายละเอียดโครงการก่อนนะคะ 🏠")
        return

    listing = await store.get_listing(listing_id)
    if not listing:
        await line_bot.reply_text_message(reply_token, "ไม่พบข้อมูลอสังหาค่ะ รบกวนส่งรายละเอียดโครงการใหม่นะคะ 🏠")
        return

    hooks = generate_hooks(listing)

    await _save_state(user_id, {**state, "status": "choosing_hook", "hooks": hooks})
    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
    await line_bot.reply_text_message(reply_token, f"เลือกแคปชั่นที่ชอบโดยพิมพ์หมายเลขนะคะ:\n{nl}")

async def process_hook_selection(user_id, reply_token, text, state):
    """รับหมายเลข Hook ที่ user เลือก แล้วย้ายไปขั้นยืนยัน render"""
    hooks = state.get("hooks", [])
    try:
        idx = int(text.strip()) - 1
        if 0 <= idx < len(hooks):
            selected_hook = hooks[idx]
            new_state = {**state, "status": "waiting_render_confirm", "selected_hook": selected_hook}
            await _save_state(user_id, new_state)

            # บันทึก hook ที่เลือกลง listings.hook
            listing_id = state.get("current_listing_id")
            if listing_id:
                try:
                    await store.save_listing(listing_id, {"hook": selected_hook})
                except Exception as e:
                    logger.error("Failed to save hook to listing: %s", e)

            await line_bot.reply_text_message(
                reply_token,
                f"เลือก:\n\"{selected_hook}\"\n\nพิมพ์ 'ยืนยัน' เพื่อเริ่มตัดต่อวิดีโอ (ใช้ 10 เครดิต)\nหรือพิมพ์หมายเลขใหม่เพื่อเปลี่ยนแคปชั่นค่ะ"
            )
        else:
            await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์หมายเลข 1-{len(hooks)} เท่านั้นนะคะ")
    except ValueError:
        await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์ตัวเลขเพื่อเลือกแคปชั่นนะคะ (1-{len(hooks)})")

async def process_contact_info(user_id, reply_token, text, state):
    """รับข้อมูลติดต่อจาก user แล้วบันทึกและเดินหน้าต่อ"""
    await store.save_user_contact(user_id, text)
    new_state = {**state, "status": "waiting_render_confirm"}
    await _save_state(user_id, new_state)
    await line_bot.reply_text_message(
        reply_token,
        f"บันทึกข้อมูลติดต่อแล้วค่ะ 📋\nพิมพ์ 'ยืนยัน' เพื่อเริ่มตัดต่อวิดีโอ (ใช้ 10 เครดิต) ได้เลยค่ะ!"
    )

async def process_render_confirmation(user_id, reply_token, text, state):
    """ตรวจสอบเครดิตและเริ่มการเรนเดอร์"""
    if any(keyword in text for keyword in ["ยืนยัน", "สร้าง", "ทำ"]):
        # [Logic เช็ก Credit & Contact Info เดิมของพี่]
        # ... 
        await line_bot.reply_text_message(reply_token, "น้องปังกำลังตัดต่อให้พี่นะคะ รอแป๊บเดียวค่ะ ⏳")
        asyncio.create_task(_process_and_send_video_bg(user_id, state.get("current_listing_id")))
        await _save_state(user_id, {"status": "idle"})


# ---------------------------------------------------------------------------
# Background task for rendering video and sending back to LINE
# ---------------------------------------------------------------------------
async def _process_and_send_video_bg(user_id: str, listing_id: str):
    try:

        user = await store.get_user_state(user_id)
        if not user:
            await line_bot.push_text_message(user_id, "❌ ไม่พบข้อมูลผู้ใช้ของคุณ กรุณาลองทำรายการตั้้งแต่ต้นใหม่ค่ะ")
            return

        listing = await store.get_listing(listing_id)
        if not listing:
            await line_bot.push_text_message(user_id, "❌ ไม่พบข้อมูลอสังหาของคุณ กรุณาลองทำรายการตั้้งแต่ต้นใหม่ค่ะ")
            return
            
        # Deduct Credits
        if not await store.deduct_credit(user_id, listing_id, amount=10):
            await line_bot.push_text_message(user_id, "❌ ไม่สามารถสร้างวิดีโอได้ค่ะ เนื่องจากเครดิตไม่เพียงพอ (ใช้ 10 เครดิต)")
            return
        

        # Get Image URLs
        image_urls = await store.get_listing_images(listing_id)
        
        # Determine room size
        room_size = str(listing.get("room_size", ""))
        price = str(listing.get("price", ""))
        
        shotstack_payload = build_shotstack_json_v2(listing, image_urls,user)
        
        listing["storyboard_json"] = {} # deprecated
        listing["shotstack_payload"] = shotstack_payload
        
        await store.save_listing(listing_id, listing)
            
        render_result = await render_video(listing)
        render_id = render_result.get("response", {}).get("id")
        
        if not render_id:
            await line_bot.push_text_message(user_id, "❌ ระบบรับคำสั่ง Render ผิดพลาด กรุณาลองใหม่ภายหลังค่ะ")
            return
            
        # Poll and Send via LINE
        video_url = None
        for _ in range(40):
            await asyncio.sleep(10)
            status_data = await get_render_status(render_id)
            r_status = status_data.get("response", {}).get("status")
            if r_status == "done":
                video_url = status_data.get("response", {}).get("url")
                break
            elif r_status == "failed":
                break
                
        if video_url:
            await line_bot.push_video_message(user_id, video_url)
            await line_bot.push_text_message(user_id, "เสร็จเรียบร้อยค่ะ! 🎉 นี่คือวิดีโอของพี่ พร้อมให้ดาวน์โหลดนำไปโพสต์ได้เลยค่ะ\n\nทักหนูมาใหม่ได้เสมอถ้าต้องการสร้างวิดีโอเพิ่มนะคะ 😊")
        else:
            await line_bot.push_text_message(user_id, "❌ ขออภัยค่ะ ระบบประมวลผลวิดีโอขัดข้อง หรือใช้เวลานานเกินไป กรุณาติดต่อทีมงานค่ะ 🙏")
            
    except Exception as e:
        import traceback
        err_str = traceback.format_exc()
        logger.error("Failed background video process for %s: %s", user_id, err_str)
        try:
            await line_bot.push_text_message(user_id, f"❌ ระบบขัดข้อง: {e}")
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Webhook endpoint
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
    listings = {k: v for k, v in _memory_state.items() if k.startswith("listing_")}
    user_states = {k: v for k, v in _memory_state.items() if not k.startswith("listing_")}
    return {
        "user_states": user_states,
        "listings": listings,
        "total_users": len(user_states),
        "total_listings": len(listings),
    }

@router.get("/webhook/line/debug/shotstack/{user_id}")
async def debug_shotstack_json(user_id: str):
    """Debug endpoint to preview the Shotstack JSON payload for a user's current listing."""
    state = await _get_state(user_id)
    listing_id = state.get("current_listing_id")
    
    if not listing_id:
        # Fallback if they provide listing_id directly instead of user_id
        listing_id = user_id
        
    user = await store.get_user_state(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Listing not found for this user/id")
    
    listing = await store.get_listing(listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found for this user/id")
        
    image_urls = await store.get_listing_images(listing_id)
    payload = build_shotstack_json_v2(listing, image_urls,user)
    
    return payload