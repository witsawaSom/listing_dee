"""
LINE Webhook endpoint — handles incoming messages from LINE users.
"""

import logging
import uuid
import base64
import asyncio
import re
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
# Follow Event handler
# ---------------------------------------------------------------------------

async def handle_follow_event(user_id: str, reply_token: str) -> None:
    """ส่งข้อความต้อนรับเมื่อมีคน Follow Bot"""
    await _save_state(user_id, {"status": "idle", "images_count": 0, "accumulated_text": ""})
    welcome = (
        "สวัสดีค่ะ ยินดีต้อนรับสู่ Listing Dee! 🏠✨\n\n"
        "หนูช่วยสร้างวิดีโอโฆษณาอสังหาริมทรัพย์แบบอัตโนมัติให้พี่ได้เลยค่ะ\n\n"
        "วิธีใช้:\n"
        "1️⃣ ส่งชื่อโครงการ\n"
        "2️⃣ ส่งรูปภาพ 1-5 รูป\n"
        "3️⃣ เลือกแคปชั่น แล้วรับวิดีโอได้เลยค่ะ! 🎬\n\n"
        "เริ่มเลยค่ะ 📝 ส่งชื่อโครงการที่ต้องการโฆษณามาได้เลยนะคะ"
    )
    await line_bot.reply_text_message(reply_token, welcome)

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
    if text in ["เริ่มทำงานใหม่", "เริ่มต้นใหม่"]:
        await _save_state(user_id, {"status": "idle", "current_listing_id": None, "images_count": 0, "accumulated_text": ""})
        await line_bot.reply_text_message(
            reply_token,
            "เริ่มต้นใหม่เรียบร้อยค่ะ 🔄\n\n"
            "📝 รบกวนส่งชื่อโครงการที่ต้องการโฆษณามาได้เลยค่ะ"
        )
        return

    # 1. Global Commands (คำสั่งลัดที่ใช้ได้เกือบทุกสถานะ ยกเว้นตอนรอยืนยัน render)
    if text in ["สร้าง", "ทำ", "พอแล้ว"] and status not in ("waiting_render_confirm", "choosing_hook", "waiting_contact_info"):
        img_count = state.get("images_count", 0)
        if img_count < 1:
            await line_bot.reply_text_message(reply_token, "พี่ต้องส่งรูปภาพให้หนูอย่างน้อย 1 รูปก่อนนะคะ ถึงจะสร้างวิดีโอได้ 📸")
            return
        await trigger_hook_generation(user_id, reply_token, state)
        return

    # 2. State-based Logic
    if status == "choosing_hook":
        await process_hook_selection(user_id, reply_token, text, state)
    elif status == "waiting_contact_info":
        await process_contact_info(user_id, reply_token, text, state)
    elif status == "waiting_render_confirm":
        await process_render_confirmation(user_id, reply_token, text, state)
    elif status == "collecting_images":
        await line_bot.reply_text_message(reply_token, "ตอนนี้หนูรอรูปภาพอยู่นะคะ 📸 รบกวนส่งเป็นรูปภาพ หรือ พิมพ์ 'สร้าง' เพื่อเริ่มทำวิดีโอค่ะ")
    elif status == "waiting_info":
        # รอข้อมูลที่ขาด: user สามารถ พิมพ์ข้อมูลเพิ่ม หรือ พิมพ์ "ข้าม" เพื่อเดินหน้าต่อเลย
        if text.strip() in ["ข้าม", "skip"]:
            await _skip_missing_fields(user_id, reply_token, state)
        else:
            await process_supplemental_info(user_id, reply_token, text, state)
    else:
        # idle: รอชื่อโครงการ → research mode
        await process_project_name(user_id, reply_token, text, state)

# ---------------------------------------------------------
# RESEARCH MODE: รับชื่อโครงการ → ค้นหาข้อมูลผ่าน Perplexity
# ---------------------------------------------------------

async def process_project_name(user_id, reply_token, text, state):
    """รับชื่อโครงการจาก user แล้วใช้ parse_listing_text ซึ่ง Perplexity จะ research โครงการจากอินเตอร์เน็ตเอง"""
    await line_bot.reply_text_message(
        reply_token,
        f"⏳ กำลังค้นหาข้อมูลโครงการ '{text}' ให้พี่นะคะ รอแป๊บนึงนะคะ..."
    )

    try:
        researched = await parse_listing_text(text)
    except Exception as e:
        logger.error("parse_listing_text (project name) failed: %s", e)
        await line_bot.push_text_message(
            user_id,
            "ขอโทษด้วยนะคะ หนูค้นหาข้อมูลไม่ได้ตอนนี้ รบกวนลองอีกครั้ง หรือใส่ชื่อโครงการใหม่นะคะ 🙏"
        )
        return

    listing_id = str(uuid.uuid4())
    try:
        await store.save_listing(listing_id, {"user_id": user_id, **researched})
    except Exception as e:
        logger.error("save_listing failed: %s", e)

    await _check_and_continue(user_id, reply_token, listing_id, researched, state)


async def process_supplemental_info(user_id, reply_token, text, state):
    """รับข้อมูลเพิ่มเติมจาก user ในสถานะ waiting_info → parse และ merge กับข้อมูลเดิมใน DB"""
    await line_bot.reply_text_message(reply_token, "⏳ รับทราบแล้วค่ะ กำลังประมวลผลอยู่นะคะ...")

    listing_id = state.get("current_listing_id")
    try:
        supplement = await parse_listing_text(text)
    except Exception as e:
        logger.error("parse_listing_text failed: %s", e)
        await line_bot.push_text_message(user_id, "หนูประมวลผลไม่ได้ รบกวนลองอีกครั้งนะคะ 🙏")
        return

    # เอาเฉพาะ field ที่ไม่เป็น null ไปอัปเดต
    non_null = {k: v for k, v in supplement.items() if v not in (None, "", "null", "None", "Unknown", "ไม่ระบุ")}
    if non_null and listing_id:
        try:
            await store.save_listing(listing_id, non_null)
        except Exception as e:
            logger.error("save_listing (supplement) failed: %s", e)

    # ดึงข้อมูลสดจาก DB แล้วเช็ค missing fields
    current_listing = await store.get_listing(listing_id) or {}
    await _check_and_continue(user_id, reply_token, listing_id, current_listing, state)


async def _check_and_continue(user_id, reply_token_or_none, listing_id, listing_data, state):
    """เช็ค critical fields แล้วตัดสินใจว่าจะถามเพิ่มหรือไปขั้นรับรูป"""
    critical_fields = {
        "condo_name": "ชื่อโครงการ",
        "area": "ย่าน/ทำเล",
        "price": "ราคา",
        "listing_type": "ประเภท (ขาย/เช่า)",
    }
    missing = [
        th for k, th in critical_fields.items()
        if str(listing_data.get(k, "")).strip() in ("", "null", "None", "Unknown", "ไม่ระบุ", "None")
    ]

    def push(msg): return line_bot.push_text_message(user_id, msg)

    if missing:
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        new_state = {**state, "status": "waiting_info", "current_listing_id": listing_id}
        await _save_state(user_id, new_state)
        await push(
            f"ได้รับข้อมูลแล้วค่ะ ✅ ยังขาด field สำคัญ:\n{missing_list_str}\n\n"
            "พิมพ์โดยสรุปสั้น เช่น 'ทำเล สุขุมวิท ราคา 3500000 ประเภทขาย'\n"
            "หรือพิมพ์ 'ข้าม' เพื่อเดินหน้าเลยและเพิ่มทีหลังได้ค่ะ"
        )
    else:
        new_state = {**state, "status": "collecting_images", "current_listing_id": listing_id}
        await _save_state(user_id, new_state)
        await push("ข้อมูลครบค่ะ! ส่งรูปมาได้เลย (1-5 รูป) หรือพิมพ์ 'สร้าง' ได้เลยค่ะ 📸")


async def _skip_missing_fields(user_id, reply_token, state):
    """ข้ามข้อมูลที่ยังขาด แล้วเดินหน้าไปรับรูปเลย"""
    new_state = {**state, "status": "collecting_images"}
    await _save_state(user_id, new_state)
    await line_bot.reply_text_message(
        reply_token,
        "ได้ค่ะ! ข้ามไปเป็น ส่งรูปภาพ 1-5 รูปมาได้เลยนะคะ 📸\n"
        "(สามารถเพิ่มหรือสั่งเพิ่มภายหลังได้)"
    )


# ---------------------------------------------------------
# IMAGE LOGIC HANDLERS
# ---------------------------------------------------------

async def handle_image_logic(user_id, reply_token, message, state, base_url):
    """ดาวน์โหลด วิเคราะห์ และเก็บรูปภาพ"""
    # Guard 1: ต้องมีข้อมูลอสังหาก่อน ไม่อนุญาตให้ส่งรูปก่อนมี listing
    if not state.get("current_listing_id"):
        await line_bot.reply_text_message(reply_token, "รบกวนส่งรายละเอียดอสังหาริมทรัพย์ให้หนูก่อนนะคะ แล้วค่อยส่งรูปตามมาได้เลยค่ะ 🏠")
        return

    # Guard 2: ถ้าสถานะยังรอข้อมูลเพิ่มเติมอยู่ ให้บอกเป็นรูปจะทำให้ listing มีรูปแต่ไม่มีข้อมูลครบ
    if state.get("status") == "waiting_info":
        await line_bot.reply_text_message(
            reply_token,
            "ยังขาดข้อมูลอยู่นะคะ 📝 รบกวนพิมพ์ข้อมูลที่ขาดอยู่ให้ครบก่อน แล้วค่อยส่งรูปพร้อมกันนะคะ"
        )
        return

    listing_id = state.get("current_listing_id")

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
    await line_bot.reply_text_message(reply_token, f"เลือกแคปชั่นที่ชอบโดยพิมพ์หมายเลข 1-{len(hooks)} นะคะ:\n\n{nl}")

async def process_hook_selection(user_id, reply_token, text, state):
    """รับหมายเลข Hook ที่ user เลือก แล้วย้ายไปขั้นยืนยัน render"""
    hooks = state.get("hooks", [])

    # Guard: hooks หายหลัง server restart ให้สร้างใหม่
    if not hooks:
        await line_bot.reply_text_message(
            reply_token,
            "ขอโทษด้วยนะคะ ข้อมูลแคปชั่นแป๊ปขาดหายไป รบกวนพิมพ์ 'สร้าง' เพื่อสร้างแคปชั่นใหม่ได้เลยค่ะ"
        )
        return

    try:
        idx = int(text.strip()) - 1
        if 0 <= idx < len(hooks):
            selected_hook = hooks[idx]
            
            # บันทึก hook ที่เลือกลง listings.hook
            listing_id = state.get("current_listing_id")
            if listing_id:
                try:
                    await store.save_listing(listing_id, {"hook": selected_hook})
                except Exception as e:
                    logger.error("Failed to save hook to listing: %s", e)

            # ตรวจสอบว่ามี phone_no บันทึกในระบบแล้วหรือยัง
            user_info = await store.get_user_state(user_id)
            has_contact = user_info and user_info.get("phone_no")
            
            if has_contact:
                new_state = {**state, "status": "waiting_render_confirm", "selected_hook": selected_hook}
                await _save_state(user_id, new_state)
                await line_bot.reply_text_message(
                    reply_token,
                    f"เลือก:\n\"{selected_hook}\"\n\nพิมพ์ 'ยืนยัน' เพื่อเริ่มตัดต่อวิดีโอ (ใช้เบอร์โทรเดิม: {user_info.get('phone_no')})\nหรือพิมพ์หมายเลขแคปชั่นใหม่เพื่อเปลี่ยนค่ะ"
                )
            else:
                new_state = {**state, "status": "waiting_contact_info", "selected_hook": selected_hook}
                await _save_state(user_id, new_state)
                await line_bot.reply_text_message(
                    reply_token,
                    f"เลือก:\n\"{selected_hook}\"\n\n"
                    "รบกวนพิมพ์ข้อมูลติดต่อที่ต้องการให้แสดงในวิดีโอนะคะ ☎️\n"
                    "ตัวอย่าง:\n"
                    "0812345678\n"
                    "@mylineid"
                )
        else:
            await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์หมายเลข 1-{len(hooks)} เท่านั้นนะคะ")
    except ValueError:
        await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์ตัวเลขเพื่อเลือกแคปชั่นนะคะ (1-{len(hooks)})")


async def process_contact_info(user_id, reply_token, text, state):
    """รับข้อมูลติดต่อจาก user แล้วบันทึกและเดินหน้าต่อ"""
    # แยก phone_no และ line_address จาก text
    phone_match = re.search(r'0\d[\d\-\s]{7,10}', text)
    phone_no = re.sub(r'[\s\-]', '', phone_match.group(0)) if phone_match else ""

    line_match = re.search(r'@[\w\.\-]+', text)
    if line_match:
        line_address = line_match.group(0)
    else:
        # ถ้าไม่มี @ ให้เอาส่วนที่ไม่ใช่เบอร์โทรมาเป็น line_address
        cleaned = re.sub(r'0\d[\d\-\s]{7,10}', '', text).strip()
        line_address = cleaned if cleaned and cleaned != phone_no else ""

    # ถ้าแยกเบอร์ไม่ได้เลย เอา text ทั้งก้อนใส่ phone_no
    if not phone_no:
        phone_no = text.strip()

    await store.save_user_contact(user_id, phone_no, line_address)

    contact_summary = f"📱 เบอร์: {phone_no}"
    if line_address:
        contact_summary += f"\n💬 LINE: {line_address}"

    new_state = {**state, "status": "waiting_render_confirm"}
    await _save_state(user_id, new_state)
    await line_bot.reply_text_message(
        reply_token,
        f"บันทึกข้อมูลติดต่อแล้วค่ะ 📋\n{contact_summary}\n\nพิมพ์ 'ยืนยัน' เพื่อเริ่มตัดต่อวิดีโอ (ใช้ 10 เครดิต) ได้เลยค่ะ!"
    )

async def process_render_confirmation(user_id, reply_token, text, state):
    """ตรวจสอบเครดิตและเริ่มการเรนเดอร์"""
    if any(keyword in text for keyword in ["ยืนยัน", "สร้าง", "ทำ"]):
        # เช็กเครดิตก่อนตอบ ไม่ให้รอฟรีแล้วค่อย Error ทีหลัง
        user_info = await store.get_user_state(user_id)
        credit = user_info.get("credit_balance", 0) if user_info else 0
        if credit < 10:
            await line_bot.reply_text_message(
                reply_token,
                f"❌ เครดิตไม่เพียงพอค่ะ (มีอยู่ {credit} เครดิต ต้องการ 10 เครดิต)\n"
                "รบกวนเติมเครดิตก่อนนะคะ หรือติดต่อทีมงานเพื่อรับแพ็คเกจ 🙏"
            )
            return

        await line_bot.reply_text_message(reply_token, "น้องปังกำลังตัดต่อให้พี่นะคะ รอแป๊บเดียวค่ะ ⏳")
        asyncio.create_task(_process_and_send_video_bg(user_id, state.get("current_listing_id")))
        await _save_state(user_id, {"status": "idle"})
    else:
        await line_bot.reply_text_message(
            reply_token,
            "พิมพ์ 'ยืนยัน' เพื่อเริ่มตัดต่อวิดีโอ (ใช้ 10 เครดิต) ค่ะ\n"
            "หรือพิมพ์ 'เริ่มทำงานใหม่' ถ้าต้องการเริ่มต้นใหม่ค่ะ"
        )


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
        if not image_urls:
            await line_bot.push_text_message(user_id, "❌ ไม่พบรูปภาพของคุณ กรุณาลองทำรายการตั้้งแต่ต้นใหม่ค่ะ")
            return
        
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
        progress_sent = False
        for i, _ in enumerate(range(40)):
            await asyncio.sleep(10)
            # แจ้งความคืบหน้าที่ ~2 นาที (หลัง cycle ที่ 12)
            if i == 12 and not progress_sent:
                await line_bot.push_text_message(user_id, "🎬 ยังตัดต่ออยู่นะคะ รออีกสักครู่นะคะ ✨")
                progress_sent = True
            status_data = await get_render_status(render_id)
            r_status = status_data.get("response", {}).get("status")
            if r_status == "done":
                video_url = status_data.get("response", {}).get("url")
                break
            elif r_status == "failed":
                break
                
        if video_url:
            await line_bot.push_video_message(user_id, video_url)
            # ดึงเครดิตคงเหลือหลังหัก
            updated_user = await store.get_user_state(user_id)
            remaining_credits = updated_user.get("credit_balance", 0) if updated_user else 0
            await line_bot.push_text_message(
                user_id,
                "เสร็จเรียบร้อยค่ะ! 🎉 นี่คือวิดีโอของพี่ พร้อมให้ดาวน์โหลดนำไปโพสต์ได้เลยค่ะ\n"
                f"💳 เครดิตคงเหลือ: {remaining_credits} เครดิต\n\n"
                "ทักหนูมาใหม่ได้เสมอถ้าต้องการสร้างวิดีโอเพิ่มนะคะ 😊"
            )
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