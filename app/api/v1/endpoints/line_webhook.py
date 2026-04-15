"""
LINE Webhook endpoint — handles incoming messages from LINE users.

Flow (6 steps):
1. ถามชื่อโครงการ           (idle → collecting_media)
2. ถามรูป 1-5 รูป           (collecting_media → waiting_info)
3. ถามข้อมูลจำเป็นที่ขาด     (waiting_info → choosing_hook)
4. ถาม style ที่ต้องการ      (choosing_hook → choosing_hook_type → choosing_style_type → confirming)
5. สรุปที่จะทำ              (confirming → render)
6. ส่ง video, caption, hashtag
"""

import logging
import uuid
import asyncio
import re
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import store, line_bot
from app.services.perplexity import parse_listing_text
from app.services.hooks import generate_hooks, format_price
from app.services.vision import batch_analyze_images
from app.services.hook_shotstack_builder import build_hook_shotstack_json
from app.services.shotstack import render_video, get_render_status
from app.services.caption_generator import generate_caption_and_hashtags

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory fallback state
_memory_state: dict[str, dict[str, Any]] = {}

# Per-user lock เพื่อไม่ให้ events ชนกันเวลาส่งรูปหลายรูปพร้อมกัน
_user_locks: dict[str, asyncio.Lock] = {}

def _get_lock(user_id: str) -> asyncio.Lock:
    if user_id not in _user_locks:
        _user_locks[user_id] = asyncio.Lock()
    return _user_locks[user_id]

async def _get_state(user_id: str) -> dict:
    """Get user state by merging DB (persistent) + memory (session).
    
    In-memory state has priority because it contains session fields
    like current_listing_id, images_count, hooks, etc. that are NOT
    stored in the Supabase users table.
    
    If DB has a non-idle status but memory has no session data
    (e.g. after server restart), reset to idle to prevent stale state.
    """
    mem_state = _memory_state.get(user_id, {})

    # Get persistent fields from Supabase (phone_no, credit_balance, etc.)
    db_state = None
    try:
        db_state = await store.get_user_state(user_id)
    except Exception:
        pass

    if db_state is None:
        return mem_state

    # Guard: if DB has active status but memory has no session → stale state
    # This happens after server restart. Reset to idle.
    db_status = db_state.get("status", "idle")
    if db_status != "idle" and not mem_state.get("current_listing_id"):
        db_state["status"] = "idle"

    # Merge: DB as base, memory overrides (session data takes priority)
    merged = {**db_state, **mem_state}
    return merged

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
        "3️⃣ เลือกสไตล์ แล้วรับวิดีโอ + แคปชั่น + แฮชแท็กได้เลยค่ะ! 🎬\n\n"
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

    # ใช้ lock per user เพื่อป้องกัน race condition ตอนส่งรูปหลายรูปพร้อมกัน
    async with _get_lock(user_id):
        # ดึง State ปัจจุบันออกมาเตรียมไว้ (ภายใต้ lock เพื่อให้ได้ค่าล่าสุด)
        state = await _get_state(user_id)

        # DEBUG: trace state
        print(f"[DEBUG] user={user_id[-6:]}, event={event_type}, status={state.get('status','?')}, listing_id={state.get('current_listing_id','None')}, imgs={state.get('images_count',0)}")

        if event_type == "follow":
            await handle_follow_event(user_id, reply_token)
        elif event_type == "message":
            msg = event.get("message", {})
            print(f"[DEBUG] msg_type={msg.get('type')}, text={msg.get('text', '')[:30] if msg.get('type') == 'text' else 'N/A'}")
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

    # 1. Global "พอแล้ว/สร้าง" — เฉพาะตอน collecting_media
    if text in ["สร้าง", "ทำ", "พอแล้ว"] and status == "collecting_media":
        img_count = state.get("images_count", 0)
        if img_count < 1:
            await line_bot.reply_text_message(reply_token, "พี่ต้องส่งรูปภาพให้หนูอย่างน้อย 1 รูปก่อนนะคะ ถึงจะสร้างวิดีโอได้ 📸")
            return
        await _transition_to_waiting_info(user_id, reply_token, state)
        return

    # 2. State-based Logic
    if status == "collecting_media":
        await line_bot.reply_text_message(reply_token, "ตอนนี้หนูรอรูปภาพอยู่นะคะ 📸 รบกวนส่งเป็นรูปภาพ หรือ พิมพ์ 'พอแล้ว' เพื่อไปขั้นตอนถัดไปค่ะ")
    elif status == "waiting_info":
        if text.strip() in ["ข้าม", "skip"]:
            await _skip_missing_fields(user_id, reply_token, state)
        else:
            await process_supplemental_info(user_id, reply_token, text, state)
    elif status == "choosing_hook":
        await process_hook_selection(user_id, reply_token, text, state)
    elif status == "choosing_hook_type":
        await process_hook_type_selection(user_id, reply_token, text, state)
    elif status == "choosing_style_type":
        await process_style_type_selection(user_id, reply_token, text, state)
    elif status == "confirming":
        await process_confirmation(user_id, reply_token, text, state)
    else:
        # idle: รอชื่อโครงการ
        await process_project_name(user_id, reply_token, text, state)

# ---------------------------------------------------------
# STEP 1: รับชื่อโครงการ → Perplexity research → ไปรับรูปเลย
# ---------------------------------------------------------

async def process_project_name(user_id, reply_token, text, state):
    """รับชื่อโครงการจาก user แล้วใช้ Perplexity parse + research → ไป collecting_media เลย"""
    await line_bot.reply_text_message(
        reply_token,
        f"⏳ กำลังค้นหาข้อมูล '{text}' ให้พี่นะคะ รอแป๊บนึงนะคะ..."
    )

    try:
        researched = await parse_listing_text(text)
        print(f"[DEBUG] Perplexity parsed: {researched}")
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
        print(f"[DEBUG] Listing saved: {listing_id}")
    except Exception as e:
        logger.error("save_listing failed: %s", e)
        # ถ้า save ไม่ได้ ยังเดินหน้าต่อด้วยข้อมูลใน memory
        print(f"[DEBUG] save_listing FAILED but continuing: {e}")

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

    new_state = {**state, "status": "collecting_media", "current_listing_id": listing_id, "images_count": 0}
    await _save_state(user_id, new_state)
    await line_bot.push_text_message(
        user_id,
        f"✅ พบข้อมูล:\n{info_str}\n\n"
        "📸 ขั้นตอนถัดไป: ส่งรูปภาพ 1-5 รูป\n"
        "ส่งรูปห้องต่างๆ มาได้เลยค่ะ (ห้องนอน, ห้องน้ำ, วิว ฯลฯ)\n"
        "เสร็จแล้วพิมพ์ 'พอแล้ว' ได้เลยนะคะ"
    )

# ---------------------------------------------------------
# STEP 2: รับรูปภาพ 1-5 รูป
# ---------------------------------------------------------

async def handle_image_logic(user_id, reply_token, message, state, base_url):
    """ดาวน์โหลด วิเคราะห์ และเก็บรูปภาพ"""
    status = state.get("status", "idle")

    # Guard: ต้องอยู่ในสถานะ collecting_media หรือมี listing
    if not state.get("current_listing_id"):
        await line_bot.reply_text_message(reply_token, "รบกวนส่งชื่อโครงการให้หนูก่อนนะคะ แล้วค่อยส่งรูปตามมาได้เลยค่ะ 🏠")
        return

    # ถ้ายังไม่ได้อยู่ใน collecting_media → เปลี่ยนสถานะให้
    if status not in ("collecting_media",):
        if status == "idle":
            await line_bot.reply_text_message(reply_token, "รบกวนส่งชื่อโครงการให้หนูก่อนนะคะ แล้วค่อยส่งรูปตามมาได้เลยค่ะ 🏠")
            return

    listing_id = state.get("current_listing_id")

    # ดึง count จาก DB
    try:
        current_images = await store.get_listing_images(listing_id)
        img_count = len(current_images) if current_images else 0
    except Exception:
        img_count = state.get("images_count", 0)

    if img_count >= 5:
        await _transition_to_waiting_info(user_id, reply_token, state)
        return

    try:
        # Download only — ยังไม่เรียก Vision API (จะ batch analyze ทีเดียวตอน transition)
        file_path = await line_bot.download_content(message.get("id"))
        full_url = f"{base_url}/{file_path}" if base_url else file_path

        # Save with placeholder label + local_path
        await store.save_image_record(listing_id, full_url, "รอวิเคราะห์", img_count + 1, local_path=file_path)

        new_img_count = img_count + 1
        new_state = {**state, "images_count": new_img_count, "current_listing_id": listing_id, "status": "collecting_media"}

        remaining = 5 - new_img_count
        if new_img_count >= 5:
            await line_bot.reply_text_message(
                reply_token,
                f"ได้รับรูปที่ {new_img_count} แล้วค่ะ 📸 ครบ 5 รูปแล้ว!\n\n⏳ กำลังวิเคราะห์รูปทั้งหมดค่ะ..."
            )
            await _save_state(user_id, new_state)
            # Auto-transition: batch analyze → waiting_info
            await _transition_to_waiting_info(user_id, None, new_state)
        elif remaining == 1:
            await line_bot.reply_text_message(
                reply_token,
                f"ได้รับรูปที่ {new_img_count} แล้วค่ะ 📸\nส่งรูปได้อีก 1 รูป หรือพิมพ์ 'พอแล้ว' ได้เลยค่ะ!"
            )
            await _save_state(user_id, new_state)
        else:
            await line_bot.reply_text_message(
                reply_token,
                f"ได้รับรูปที่ {new_img_count} แล้วค่ะ 📸\nส่งรูปเพิ่มได้อีก {remaining} รูป หรือพิมพ์ 'พอแล้ว' ได้เลยค่ะ!"
            )
            await _save_state(user_id, new_state)

    except Exception as e:
        logger.error("handle_image_logic error: %s", e)
        await line_bot.reply_text_message(reply_token, "หนูโหลดรูปไม่ได้ รบกวนส่งใหม่นะคะ 🙏")

# ---------------------------------------------------------
# STEP 3: ถามข้อมูลจำเป็นที่ขาด (critical fields + contact)
# ---------------------------------------------------------

async def _transition_to_waiting_info(user_id, reply_token, state):
    """Batch analyze รูปทั้งหมด → เช็ค critical fields + contact → ถามถ้ายังขาด"""
    listing_id = state.get("current_listing_id")

    # --- Batch analyze images (1 Vision API call) ---
    images = await store.get_listing_images(listing_id)
    local_paths = [img.get("local_path", "") for img in images if img.get("local_path")]

    if local_paths:
        await line_bot.push_text_message(user_id, "🔍 กำลังวิเคราะห์รูปภาพทั้งหมดด้วย AI...")
        analysis = await batch_analyze_images(local_paths)
        labels = analysis.get("labels", [])
        best_index = analysis.get("best_index", 0)

        # Update labels + best in DB
        await store.update_image_labels(listing_id, labels, best_index)

        # Save best_image_index ใน state สำหรับใช้ตอน render
        state = {**state, "best_image_index": best_index}

        # แจ้ง user
        labels_str = ", ".join([f"{i+1}.{l}" for i, l in enumerate(labels)])
        await line_bot.push_text_message(
            user_id,
            f"✅ วิเคราะห์รูปเสร็จแล้วค่ะ!\n"
            f"📸 {labels_str}\n"
            f"⭐ รูปที่สวยที่สุด: รูปที่ {best_index + 1}"
        )

    # --- เช็ค missing fields ---
    listing = await store.get_listing(listing_id) or {}
    user_info = await store.get_user_state(user_id) or {}
    missing = _get_missing_fields(listing, user_info)

    if missing:
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        new_state = {**state, "status": "waiting_info", "current_listing_id": listing_id}
        await _save_state(user_id, new_state)
        msg = (
            f"📝 ข้อมูลบางส่วนยังไม่ครบค่ะ:\n{missing_list_str}\n\n"
            "พิมพ์ข้อมูลมาได้เลยค่ะ เช่น:\n"
            "'ราคา 3500000 ประเภทขาย เบอร์ 0812345678'\n\n"
            "หรือพิมพ์ 'ข้าม' เพื่อเดินหน้าเลยค่ะ"
        )
        await line_bot.push_text_message(user_id, msg)
    else:
        # ข้อมูลครบ → ไปเลือก Hook
        await _transition_to_choosing_hook(user_id, reply_token, state)


def _get_missing_fields(listing: dict, user_info: dict) -> list[str]:
    """เช็ค critical fields + contact info"""
    critical_fields = {
        "condo_name": "ชื่อโครงการ",
        "area": "ย่าน/ทำเล",
        "price": "ราคา",
        "listing_type": "ประเภท (ขาย/เช่า)",
    }
    missing = []
    for k, th in critical_fields.items():
        val = str(listing.get(k, "")).strip()
        if val in ("", "null", "None", "Unknown", "ไม่ระบุ"):
            missing.append(th)

    # เช็คข้อมูลติดต่อจากตาราง users
    phone = str(user_info.get("phone_no", "")).strip()
    if not phone or phone in ("None", "null", ""):
        missing.append("เบอร์โทรศัพท์")

    return missing


async def process_supplemental_info(user_id, reply_token, text, state):
    """รับข้อมูลเพิ่มเติม — parse ทั้ง listing info และ contact info"""
    await line_bot.reply_text_message(reply_token, "⏳ รับทราบแล้วค่ะ กำลังประมวลผลอยู่นะคะ...")

    listing_id = state.get("current_listing_id")

    # พยายาม parse เบอร์โทร + LINE ID จาก text
    phone_match = re.search(r'0\d[\d\-\s]{7,10}', text)
    line_match = re.search(r'@[\w\.\-]+', text)

    if phone_match:
        phone_no = re.sub(r'[\s\-]', '', phone_match.group(0))
        line_address = line_match.group(0) if line_match else ""
        await store.save_user_contact(user_id, phone_no, line_address)

    # Parse listing info via Perplexity
    # ตัดส่วนที่เป็นเบอร์โทร/LINE ออก แล้ว parse ที่เหลือ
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
    missing = _get_missing_fields(listing, user_info)

    if missing:
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        await line_bot.push_text_message(
            user_id,
            f"ขอบคุณค่ะ! ยังขาดข้อมูล:\n{missing_list_str}\n\n"
            "พิมพ์เพิ่มเติม หรือพิมพ์ 'ข้าม' ได้เลยค่ะ"
        )
    else:
        await _transition_to_choosing_hook(user_id, None, state)


async def _skip_missing_fields(user_id, reply_token, state):
    """ข้ามข้อมูลที่ยังขาด"""
    await _transition_to_choosing_hook(user_id, reply_token, state)

# ---------------------------------------------------------
# STEP 4a: เลือก Hook (แคปชั่นในวิดีโอ)
# ---------------------------------------------------------

async def _transition_to_choosing_hook(user_id, reply_token, state):
    """สร้าง Hooks แล้วให้ user เลือก"""
    listing_id = state.get("current_listing_id")
    listing = await store.get_listing(listing_id) or {}

    hooks = generate_hooks(listing)

    new_state = {**state, "status": "choosing_hook", "hooks": hooks}
    await _save_state(user_id, new_state)

    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
    msg = f"✏️ เลือกแคปชั่นสำหรับวิดีโอ โดยพิมพ์หมายเลข 1-{len(hooks)} ค่ะ:\n\n{nl}"

    if reply_token:
        await line_bot.reply_text_message(reply_token, msg)
    else:
        await line_bot.push_text_message(user_id, msg)


async def process_hook_selection(user_id, reply_token, text, state):
    """รับหมายเลข Hook ที่ user เลือก"""
    hooks = state.get("hooks", [])

    if not hooks:
        await line_bot.reply_text_message(
            reply_token,
            "ขอโทษด้วยนะคะ ข้อมูลแคปชั่นหายไป รบกวนพิมพ์ 'เริ่มทำงานใหม่' นะคะ"
        )
        return

    try:
        idx = int(text.strip()) - 1
        if 0 <= idx < len(hooks):
            selected_hook = hooks[idx]

            # บันทึก hook ลง listings
            listing_id = state.get("current_listing_id")
            if listing_id:
                try:
                    await store.save_listing(listing_id, {"hook": selected_hook})
                except Exception as e:
                    logger.error("Failed to save hook: %s", e)

            # ไปเลือก hook_type
            new_state = {**state, "status": "choosing_hook_type", "selected_hook": selected_hook}
            await _save_state(user_id, new_state)
            await line_bot.reply_text_message(
                reply_token,
                f"✅ เลือก: \"{selected_hook}\"\n\n"
                "🎬 เลือก Hook Template (สไตล์ช่วง 3 วินาทีแรก):\n\n"
                "1. 🎯 Basic — ข้อความกลางจอ + รูปพื้นหลัง\n"
                "2. ✨ Dynamic — (เร็วๆนี้)\n"
                "3. 🔥 Impact — (เร็วๆนี้)\n\n"
                "พิมพ์หมายเลข 1-3 ค่ะ (แนะนำ: 1)"
            )
        else:
            await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์หมายเลข 1-{len(hooks)} เท่านั้นนะคะ")
    except ValueError:
        await line_bot.reply_text_message(reply_token, f"กรุณาพิมพ์ตัวเลขเพื่อเลือกแคปชั่นนะคะ (1-{len(hooks)})")

# ---------------------------------------------------------
# STEP 4b: เลือก Hook Type (template 3 วินาทีแรก)
# ---------------------------------------------------------

async def process_hook_type_selection(user_id, reply_token, text, state):
    """รับหมายเลข hook_type 1-3"""
    try:
        hook_type = int(text.strip())
        if hook_type not in (1, 2, 3):
            await line_bot.reply_text_message(reply_token, "กรุณาพิมพ์ 1, 2 หรือ 3 ค่ะ")
            return

        new_state = {**state, "status": "choosing_style_type", "hook_type": hook_type}
        await _save_state(user_id, new_state)
        await line_bot.reply_text_message(
            reply_token,
            f"✅ Hook Template: {hook_type}\n\n"
            "🎨 เลือก Style Template (สไตล์ส่วนเนื้อหา + CTA):\n\n"
            "1. 📋 Classic — Label + รูปสลับฉาก\n"
            "2. 🌟 Modern — (เร็วๆนี้)\n"
            "3. 💎 Premium — (เร็วๆนี้)\n\n"
            "พิมพ์หมายเลข 1-3 ค่ะ (แนะนำ: 1)"
        )
    except ValueError:
        await line_bot.reply_text_message(reply_token, "กรุณาพิมพ์ตัวเลข 1, 2 หรือ 3 ค่ะ")

# ---------------------------------------------------------
# STEP 4c: เลือก Style Type (template body + CTA)
# ---------------------------------------------------------

async def process_style_type_selection(user_id, reply_token, text, state):
    """รับหมายเลข style_type 1-3 แล้วแสดงสรุป"""
    try:
        style_type = int(text.strip())
        if style_type not in (1, 2, 3):
            await line_bot.reply_text_message(reply_token, "กรุณาพิมพ์ 1, 2 หรือ 3 ค่ะ")
            return

        new_state = {**state, "status": "confirming", "style_type": style_type}
        await _save_state(user_id, new_state)

        # แสดงสรุป
        await _show_summary(user_id, reply_token, new_state)
    except ValueError:
        await line_bot.reply_text_message(reply_token, "กรุณาพิมพ์ตัวเลข 1, 2 หรือ 3 ค่ะ")

# ---------------------------------------------------------
# STEP 5: สรุปที่จะทำ
# ---------------------------------------------------------

async def _show_summary(user_id, reply_token, state):
    """แสดงสรุปข้อมูลทั้งหมดก่อนยืนยัน"""
    listing_id = state.get("current_listing_id")
    
    # Guard: ถ้าไม่มี listing_id → ดึงข้อมูลไม่ได้
    listing = {}
    if listing_id:
        try:
            listing = await store.get_listing(listing_id) or {}
        except Exception as e:
            print(f"[DEBUG] get_listing failed for {listing_id}: {e}")
    
    user_info = await _get_state(user_id)  # ใช้ merged state แทน เพื่อได้ข้อมูลครบ

    def _val(d, key, default="-"):
        v = d.get(key)
        if v is None or str(v).strip() in ("", "null", "None", "ไม่ระบุ", "Unknown"):
            return default
        return v

    condo_name = _val(listing, "condo_name")
    area = _val(listing, "area")
    price = _val(listing, "price")
    if price != "-":
        try:
            price = format_price(price)
        except Exception:
            pass
    listing_type = _val(listing, "listing_type")
    selected_hook = state.get("selected_hook", "-")
    hook_type = state.get("hook_type", 1)
    style_type = state.get("style_type", 1)
    img_count = state.get("images_count", 0)
    phone = _val(user_info, "phone_no")
    line_addr = _val(user_info, "line_address")

    hook_labels = {1: "Basic", 2: "Dynamic", 3: "Impact"}
    style_labels = {1: "Classic", 2: "Modern", 3: "Premium"}

    summary = (
        "📋 สรุปข้อมูลก่อนสร้างวิดีโอ:\n"
        "━━━━━━━━━━━━━━━━\n"
        f"🏠 โครงการ: {condo_name}\n"
        f"📍 ทำเล: {area}\n"
        f"💰 ราคา: {price}\n"
        f"📌 ประเภท: {listing_type}\n"
        f"📸 รูปภาพ: {img_count} รูป\n"
        f"✏️ แคปชั่น: \"{selected_hook}\"\n"
        f"🎬 Hook: {hook_labels.get(hook_type, '-')}\n"
        f"🎨 Style: {style_labels.get(style_type, '-')}\n"
        f"📱 เบอร์: {phone}\n"
        f"💬 LINE: {line_addr}\n"
        "━━━━━━━━━━━━━━━━\n"
        "💳 ใช้เครดิต: 10 เครดิต\n\n"
        "พิมพ์ 'ยืนยัน' เพื่อเริ่มสร้างวิดีโอค่ะ\n"
        "หรือพิมพ์ 'เริ่มทำงานใหม่' เพื่อเริ่มต้นใหม่"
    )

    if reply_token:
        await line_bot.reply_text_message(reply_token, summary)
    else:
        await line_bot.push_text_message(user_id, summary)


async def process_confirmation(user_id, reply_token, text, state):
    """ตรวจสอบเครดิตและเริ่มการเรนเดอร์"""
    if any(keyword in text for keyword in ["ยืนยัน", "สร้าง", "ทำ", "ตกลง"]):
        # เช็กเครดิต
        user_info = await store.get_user_state(user_id)
        credit = user_info.get("credit_balance", 0) if user_info else 0
        if credit < 10:
            await line_bot.reply_text_message(
                reply_token,
                f"❌ เครดิตไม่เพียงพอค่ะ (มีอยู่ {credit} เครดิต ต้องการ 10 เครดิต)\n"
                "รบกวนเติมเครดิตก่อนนะคะ หรือติดต่อทีมงานเพื่อรับแพ็คเกจ 🙏"
            )
            return

        await line_bot.reply_text_message(reply_token, "น้องปังกำลังสร้างวิดีโอ + แคปชั่น + แฮชแท็กให้พี่นะคะ รอแป๊บเดียวค่ะ ⏳🎬")
        asyncio.create_task(_process_and_send_video_bg(user_id, state))
        await _save_state(user_id, {"status": "idle"})
    else:
        await line_bot.reply_text_message(
            reply_token,
            "พิมพ์ 'ยืนยัน' เพื่อเริ่มสร้างวิดีโอ (ใช้ 10 เครดิต) ค่ะ\n"
            "หรือพิมพ์ 'เริ่มทำงานใหม่' ถ้าต้องการเริ่มต้นใหม่ค่ะ"
        )

# ---------------------------------------------------------------------------
# STEP 6: Background task — render video + generate caption/hashtag
# ---------------------------------------------------------------------------
async def _process_and_send_video_bg(user_id: str, state: dict):
    try:
        listing_id = state.get("current_listing_id")
        hook_type = state.get("hook_type", 1)
        style_type = state.get("style_type", 1)
        selected_hook = state.get("selected_hook", "")

        user = await store.get_user_state(user_id)
        if not user:
            await line_bot.push_text_message(user_id, "❌ ไม่พบข้อมูลผู้ใช้ของคุณ กรุณาลองทำรายการตั้งแต่ต้นใหม่ค่ะ")
            return

        listing = await store.get_listing(listing_id)
        if not listing:
            await line_bot.push_text_message(user_id, "❌ ไม่พบข้อมูลอสังหาของคุณ กรุณาลองทำรายการตั้งแต่ต้นใหม่ค่ะ")
            return

        # Deduct Credits
        if not await store.deduct_credit(user_id, listing_id, amount=10):
            await line_bot.push_text_message(user_id, "❌ ไม่สามารถสร้างวิดีโอได้ค่ะ เนื่องจากเครดิตไม่เพียงพอ (ใช้ 10 เครดิต)")
            return

        # Get Image URLs
        image_urls = await store.get_listing_images(listing_id)
        if not image_urls:
            await line_bot.push_text_message(user_id, "❌ ไม่พบรูปภาพของคุณ กรุณาลองทำรายการตั้งแต่ต้นใหม่ค่ะ")
            return

        # Build Shotstack payload with user-selected hook_type + style_type
        shotstack_payload = build_hook_shotstack_json(
            listing, image_urls, user,
            hook_type=hook_type,
            style_type=style_type,
        )

        listing["storyboard_json"] = {}  # deprecated
        listing["shotstack_payload"] = shotstack_payload
        await store.save_listing(listing_id, listing)

        # Start render + generate caption simultaneously
        try:
            render_task = asyncio.create_task(_render_video_task(listing))
            caption_task = asyncio.create_task(generate_caption_and_hashtags(listing, selected_hook))
            render_result, caption_data = await asyncio.gather(render_task, caption_task)
        except Exception as render_err:
            err_msg = str(render_err)
            print(f"[ERROR] Render/Caption failed: {err_msg}")
            if "403" in err_msg or "401" in err_msg:
                await line_bot.push_text_message(user_id, "❌ Shotstack API Key หมดอายุหรือไม่ถูกต้องค่ะ กรุณาติดต่อทีมงานเพื่ออัปเดต API Key 🔑")
            else:
                await line_bot.push_text_message(user_id, f"❌ ระบบ Render ขัดข้อง: {err_msg[:100]}")
            return

        render_id = render_result.get("response", {}).get("id")

        if not render_id:
            await line_bot.push_text_message(user_id, "❌ ระบบรับคำสั่ง Render ผิดพลาด กรุณาลองใหม่ภายหลังค่ะ")
            return

        # Poll for render completion
        video_url = None
        progress_sent = False
        for i in range(40):
            await asyncio.sleep(10)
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
            # ส่งวิดีโอ
            await line_bot.push_video_message(user_id, video_url)

            # ส่งแคปชั่น + แฮชแท็ก
            caption = caption_data.get("caption", "")
            hashtags = caption_data.get("hashtags", [])
            hashtag_str = " ".join(hashtags)

            await line_bot.push_text_message(
                user_id,
                f"📝 แคปชั่นพร้อมโพสต์:\n\n{caption}\n\n{hashtag_str}"
            )

            # แจ้งเครดิตคงเหลือ
            updated_user = await store.get_user_state(user_id)
            remaining_credits = updated_user.get("credit_balance", 0) if updated_user else 0
            await line_bot.push_text_message(
                user_id,
                "เสร็จเรียบร้อยค่ะ! 🎉\n"
                "คัดลอกแคปชั่นด้านบนไปโพสต์คู่กับวิดีโอได้เลยค่ะ\n\n"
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


async def _render_video_task(listing: dict) -> dict:
    """Helper to call render_video (for asyncio.gather)."""
    return await render_video(listing)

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
        listing_id = user_id

    user = await store.get_user_state(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Listing not found for this user/id")

    listing = await store.get_listing(listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found for this user/id")

    image_urls = await store.get_listing_images(listing_id)
    payload = build_hook_shotstack_json(listing, image_urls, user, hook_type=1, style_type=1)

    return payload