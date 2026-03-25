"""
LINE Webhook endpoint — handles incoming messages from LINE users.
"""

import json
import logging
import re
import uuid
import base64
import asyncio
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import store, line_bot
from app.services.perplexity import parse_listing_text
from app.services.vision import analyze_room_image
from app.services.storyboard import generate_storyboard
from app.services.shotstack_builder import build_shotstack_json, build_shotstack_json_v2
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
    """Process a single event from LINE."""
    event_type = event.get("type")
    user_id = event.get("source", {}).get("userId")
    reply_token = event.get("replyToken")

    if not user_id or not reply_token:
        return

    # 1. Handle Follow Event (Greeting)
    if event_type == "follow":
        profile = await line_bot.get_profile(user_id)
        display_name = profile.get("displayName", "ลูกค้า") if profile else "ลูกค้า"
        greeting = (
            f"สวัสดีค่ะ คุณ {display_name} หนูคือน้องปังผู้ช่วยตัดต่อคลิปสั้นสำหรับอสังหาของพี่ค่ะ\n\n"
            "พี่สามารถส่งรายละเอียดโครงการที่ต้องการขายหรือเช่าพร้อมรูปภาพไม่เกิน 5 รูป หนูจะทำให้สวยใน 3 นาที"
        )
        await _save_state(user_id, {"status": "idle", "display_name": display_name})
        await line_bot.reply_text_message(reply_token, greeting)
        return

    # Only process messages from here
    if event_type != "message":
        return

    message = event.get("message", {})
    msg_type = message.get("type")
    
    state = await _get_state(user_id)
    status = state.get("status", "idle")
    current_listing_id = state.get("current_listing_id")

    try:
        # A. User sends Text
        if msg_type == "text":
            user_text = message["text"].strip()
            
            # Action: 1. Check if user wants to render
            if user_text == "สร้าง" or user_text == "ทำ" or user_text == "พอแล้ว":
                if status == "collecting_images" and current_listing_id:
                    listing = await store.get_listing(current_listing_id)
                    from app.services.hooks import generate_hooks
                    hooks = generate_hooks(listing)
                    await _save_state(user_id, {**state, "status": "choosing_hook", "hooks": hooks})
                    
                    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                    reply_msg = f"น้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                    await line_bot.reply_text_message(reply_token, reply_msg)
                    return
                elif status == "choosing_hook":
                    pass # Let it fall through
                elif status == "waiting_render_confirm":
                    pass # Let it fall through to render section
                else:
                    await line_bot.reply_text_message(reply_token, "หนูยังไม่ได้ข้อมูลหรือรูปภาพครบเลยค่ะ ลองส่งมาก่อนนะคะ 😊")
                    return

            # Action: 1.5. Hook Selection
            if status == "choosing_hook":
                hooks_list = state.get("hooks", [])
                chosen_hook = None
                
                if user_text.isdigit():
                    idx = int(user_text) - 1
                    if 0 <= idx < len(hooks_list):
                        chosen_hook = hooks_list[idx]
                else:
                    chosen_hook = user_text
                    
                if not chosen_hook:
                    await line_bot.reply_text_message(reply_token, "พิมพ์เลขแคปชั่นที่ชอบ หรือถ้าอยากแต่งเองพิมพ์มาได้เลยค่ะ 😊")
                    return
                    
                listing = await store.get_listing(current_listing_id)
                listing["hook"] = chosen_hook
                await store.save_listing(current_listing_id, listing)
                
                await _save_state(user_id, {**state, "status": "waiting_render_confirm"})
                await line_bot.reply_text_message(reply_token, f"เลือกแคปชั่น: '{chosen_hook}' เรียบร้อยค่ะ 🎉\n\nยืนยันสร้างวิดีโอมั้ยคะ? (ใช้ 10 เครดิต)\nพิมพ์ 'ยืนยัน' หรือ 'สร้าง' เพื่อเริ่มได้เลยค่ะ")
                return

            # Action: 1.6 Render Confirm
            if status == "waiting_render_confirm":
                if "ยืนยัน" in user_text or "สร้าง" in user_text or "ทำ" in user_text:
                    # check for contact details before proceeding
                    listing = await store.get_listing(current_listing_id)
                    contact_phone = listing.get("contact_phone") or ""
                    contact_line = listing.get("contact_line") or ""
                    
                    user_db = await store.get_user_state(user_id)
                    if user_db:
                        phone_no = user_db.get("phone_no") or ""
                        line_address = user_db.get("line_address") or ""
                    else:
                        phone_no = ""
                        line_address = ""
                        
                    final_phone = contact_phone or phone_no
                    final_line = contact_line or line_address
                    
                    if not final_phone and (not final_line or final_line in ("Unknown", "null", "-", "ไม่ระบุ")):
                        await _save_state(user_id, {**state, "status": "waiting_contact_info"})
                        await line_bot.reply_text_message(reply_token, "พี่ลืมแจ้งข้อมูลติดต่อนะคะ รบกวนพิมพ์เบอร์โทร และ/หรือ Line ID ให้หนูหน่อยค่ะ เพื่อใส่ท้ายคลิป 📞")
                        return
                        
                    # Save context if fetched from user profile
                    if final_phone != contact_phone or final_line != contact_line:
                        listing["contact_phone"] = final_phone
                        listing["contact_line"] = final_line
                        await store.save_listing(current_listing_id, listing)
                        
                    if not user_db:
                        # Automatically create user with 100 free test credits if missing
                        await store.save_user_state(user_id, {"credit_balance": 100, "status": "waiting_render_confirm"})
                        current_credits = 100
                    else:
                        current_credits = user_db.get("credit_balance", 0)
                        if current_credits == 0:
                            # Auto-refill for testing
                            await store.save_user_state(user_id, {"credit_balance": 100})
                            current_credits = 100
                    if current_credits < 10:
                        await line_bot.reply_text_message(reply_token, "⚠️ เครดิตของพี่ไม่เพียงพอค่ะ กรุณาเติมแพ็กเกจก่อนสร้างวิดีโอนะคะ (ใช้ 10 เครดิต/วิดีโอ)")
                        return
                        
                    await _save_state(user_id, {"status": "idle", "current_listing_id": None, "images_count": 0, "accumulated_text": ""})
                    await line_bot.reply_text_message(reply_token, "หนูกำลังเรียบเรียงและตัดต่อวิดีโอให้พี่นะคะ รอสัก 1-3 นาทีค่ะ ⏳🎬")
                    import asyncio
                    asyncio.create_task(_process_and_send_video_bg(user_id, current_listing_id))
                    return
                else:
                    await line_bot.reply_text_message(reply_token, "พิมพ์ 'ยืนยัน' เพื่อสร้างวิดีโอ หรือ 'ยกเลิก' เพื่อทำรายการใหม่ค่ะ")
                    return

            # Action: 1.7 Collect Contact Info
            if status == "waiting_contact_info":
                parsed_data = await parse_listing_text(user_text)
                contact_phone = parsed_data.get("contact_phone") or ""
                contact_line = parsed_data.get("contact_line") or ""
                
                # Crude fallback if Perplexity fails
                if not contact_phone and not contact_line:
                    contact_phone = user_text[:50]
                    
                listing = await store.get_listing(current_listing_id)
                listing["contact_phone"] = contact_phone
                listing["contact_line"] = contact_line
                await store.save_listing(current_listing_id, listing)
                
                await _save_state(user_id, {**state, "status": "waiting_render_confirm"})
                await store.save_user_state(user_id, {"phone_no": contact_phone, "line_address": contact_line})
                
                await line_bot.reply_text_message(reply_token, "บันทึกข้อมูลติดต่อเรียบร้อยค่ะ ยืนยันสร้างวิดีโอมั้ยคะ? (ใช้ 10 เครดิต)\nพิมพ์ 'ยืนยัน' หรือ 'สร้าง' เพื่อเริ่มได้เลยค่ะ")
                return

            # Action: 2. Parse property text
            acc = state.get("accumulated_text", "")
            combined = f"{acc}\n{user_text}" if acc else user_text
            
            parsed_data = await parse_listing_text(combined)
            
            # Ensure listing_id exists to save data
            if not current_listing_id:
                current_listing_id = str(uuid.uuid4())
                await _save_state(user_id, {**state, "current_listing_id": current_listing_id})
                
            db_data = {"user_id": user_id, **parsed_data}
            await store.save_listing(current_listing_id, db_data)
            
            # Check essential fields
            condo_name = parsed_data.get("condo_name")
            area = parsed_data.get("area")
            price = parsed_data.get("price")
            l_type = parsed_data.get("listing_type")
            
            missing = []
            if not condo_name or condo_name in ("Unknown", "null", "ไม่ระบุ"): missing.append("ชื่อโครงการ")
            if not area or area in ("Unknown", "null", "ไม่ระบุ"): missing.append("ที่อยู่/ทำเล")
            if not price or price in ("Unknown", "null", "ไม่ระบุ"): missing.append("ราคา")
            if not l_type or l_type in ("Unknown", "null", "ไม่ระบุ"): missing.append("ประเภท (ขาย/เช่า)")
            
            if missing:
                await _save_state(user_id, {**state, "status": "waiting_info", "accumulated_text": combined})
                await line_bot.reply_text_message(reply_token, 
                    f"หนูได้ข้อมูลแล้ว แต่ยังขาด {', '.join(missing)} รบกวนพี่พิมพ์บอกหนูหน่อยนะคะ!")
            else:
                await _save_state(user_id, {**state, "status": "collecting_images", "accumulated_text": combined})
                images_count = state.get("images_count", 0)
                if images_count == 0:
                    await line_bot.reply_text_message(reply_token, 
                        "ข้อมูลครบถ้วนค่ะ! รบกวนพี่ส่งรูปภาพมาได้เลย (1-5 รูป)\nถ้ารูปครบตามต้องการแล้วพิมพ์คำว่า 'พอแล้ว' หรือ 'สร้าง' ได้เลยนะคะ 📸")
                else:
                    await line_bot.reply_text_message(reply_token, 
                        f"อัปเดตข้อมูลให้แล้วค่ะ ตอนนี้มีรูป {images_count}/5 รูป พิมพ์ 'พอแล้ว' ได้เลยค่ะ หรือจะส่งรูปเพิ่มก็ได้นะคะ")
            return

        # B. User sends an Image
        if msg_type == "image":
            if not current_listing_id:
                current_listing_id = str(uuid.uuid4())
                await _save_state(user_id, {**state, "current_listing_id": current_listing_id})
                db_data = {"user_id": user_id}
                await store.save_listing(current_listing_id, db_data)
                
            images_count = state.get("images_count", 0)
            if images_count >= 5:
                # Limit hit, auto transition to choosing_hook
                listing = await store.get_listing(current_listing_id)
                from app.services.hooks import generate_hooks
                hooks = generate_hooks(listing)
                await _save_state(user_id, {**state, "images_count": images_count, "status": "choosing_hook", "hooks": hooks})
                nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                reply_msg = f"รูปภาพครบ 5 รูปแล้วค่ะ\n\nน้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                await line_bot.reply_text_message(reply_token, reply_msg)
                return
                
            mid = message.get("id")
            try:
                # Download
                fp = await line_bot.download_content(mid)
                base_url = event.get("base_url", "")
                full_url = f"{base_url}/{fp}" if base_url else fp
                
                # Analyze Vision
                with open(fp, "rb") as image_file:
                    encoded_string = base64.b64encode(image_file.read()).decode('utf-8')
                ai_label = await analyze_room_image(encoded_string)
                
                # Save DB
                await store.save_image_record(current_listing_id, full_url, ai_label, images_count + 1)
                
                # Update State
                images_count += 1
                await _save_state(user_id, {**state, "images_count": images_count, "status": "collecting_images"})
                
                if images_count >= 5:
                    listing = await store.get_listing(current_listing_id)
                    from app.services.hooks import generate_hooks
                    hooks = generate_hooks(listing)
                    await _save_state(user_id, {**state, "images_count": images_count, "status": "choosing_hook", "hooks": hooks})
                    
                    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                    reply_msg = f"ได้รับรูปภาพครบ 5 รูปแล้วค่ะ\n\nน้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                else:
                    reply_msg = f"ได้รับรูปภาพแล้วค่ะ ({images_count}/5) รูปนี้หนูคิดว่าเป็น '{ai_label}' ค่ะ\nส่งรูปเพิ่มได้อีก ไม่เกิน 5 รูปนะคะ หรือถ้าพอแล้วให้พิมพ์ 'พอแล้ว' หรือ 'สร้าง' เพื่อไปต่อได้เลยค่ะ"
                    
                await line_bot.reply_text_message(reply_token, reply_msg)
            except Exception as e:
                logger.error("Failed to process image %s: %s", mid, e)
                await line_bot.reply_text_message(reply_token, "ขออภัยค่ะ หนูโหลดรูปนี้ไม่ได้ รบกวนส่งใหม่อีกครั้งนะคะ 🙏")
            return

    except Exception as e:
        logger.error("Error processing LINE message for user %s: %s", user_id, e)
        try:
            await line_bot.reply_text_message(reply_token, "ขออภัยค่ะ ระบบประมวลผลเกิดข้อผิดพลาด กรุณาลองใหม่อีกครั้งนะคะ 🙏")
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Background task for rendering video and sending back to LINE
# ---------------------------------------------------------------------------
async def _process_and_send_video_bg(user_id: str, listing_id: str):
    try:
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
        
        shotstack_payload = build_shotstack_json_v2(listing, image_urls)
        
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
        
    listing = await store.get_listing(listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail="Listing not found for this user/id")
        
    image_urls = await store.get_listing_images(listing_id)
    payload = build_shotstack_json_v2(listing, image_urls)
    
    return payload

async def handle_line_event_v2(event: dict) -> None:
    """Process a single event from LINE."""
    event_type = event.get("type")
    user_id = event.get("source", {}).get("userId")
    reply_token = event.get("replyToken")

    if not user_id or not reply_token:
        return

    # 1. Handle Follow Event (Greeting)
    if event_type == "follow":
        profile = await line_bot.get_profile(user_id)
        display_name = profile.get("displayName", "ลูกค้า") if profile else "ลูกค้า"
        greeting = (
            f"สวัสดีค่ะ คุณ {display_name} หนูคือน้องปังผู้ช่วยตัดต่อคลิปสั้นสำหรับอสังหาของพี่ค่ะ\n\n"
            "พี่สามารถส่งรายละเอียดโครงการที่ต้องการขายหรือเช่าพร้อมรูปภาพไม่เกิน 5 รูป หนูจะทำให้สวยใน 3 นาที"
        )
        await _save_state(user_id, {"status": "idle", "display_name": display_name})
        await line_bot.reply_text_message(reply_token, greeting)
        return

    # Only process messages from here
    if event_type != "message":
        return

    message = event.get("message", {})
    msg_type = message.get("type")
    
    state = await _get_state(user_id)
    status = state.get("status", "idle")
    current_listing_id = state.get("current_listing_id")

    try:
        # A. User sends Text
        if msg_type == "text":
            user_text = message["text"].strip()
            
            # Action: 1. Check if user wants to render
            if user_text == "สร้าง" or user_text == "ทำ" or user_text == "พอแล้ว":
                if status == "collecting_images" and current_listing_id:
                    listing = await store.get_listing(current_listing_id)
                    from app.services.hooks import generate_hooks
                    hooks = generate_hooks(listing)
                    await _save_state(user_id, {**state, "status": "choosing_hook", "hooks": hooks})
                    
                    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                    reply_msg = f"น้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                    await line_bot.reply_text_message(reply_token, reply_msg)
                    return
                elif status == "choosing_hook":
                    pass # Let it fall through
                elif status == "waiting_render_confirm":
                    pass # Let it fall through to render section
                else:
                    await line_bot.reply_text_message(reply_token, "หนูยังไม่ได้ข้อมูลหรือรูปภาพครบเลยค่ะ ลองส่งมาก่อนนะคะ 😊")
                    return

            # Action: 1.5. Hook Selection
            if status == "choosing_hook":
                hooks_list = state.get("hooks", [])
                chosen_hook = None
                
                if user_text.isdigit():
                    idx = int(user_text) - 1
                    if 0 <= idx < len(hooks_list):
                        chosen_hook = hooks_list[idx]
                else:
                    chosen_hook = user_text
                    
                if not chosen_hook:
                    await line_bot.reply_text_message(reply_token, "พิมพ์เลขแคปชั่นที่ชอบ หรือถ้าอยากแต่งเองพิมพ์มาได้เลยค่ะ 😊")
                    return
                    
                listing = await store.get_listing(current_listing_id)
                listing["hook"] = chosen_hook
                await store.save_listing(current_listing_id, listing)
                
                await _save_state(user_id, {**state, "status": "waiting_render_confirm"})
                await line_bot.reply_text_message(reply_token, f"เลือกแคปชั่น: '{chosen_hook}' เรียบร้อยค่ะ 🎉\n\nยืนยันสร้างวิดีโอมั้ยคะ? (ใช้ 10 เครดิต)\nพิมพ์ 'ยืนยัน' หรือ 'สร้าง' เพื่อเริ่มได้เลยค่ะ")
                return

            # Action: 1.6 Render Confirm
            if status == "waiting_render_confirm":
                if "ยืนยัน" in user_text or "สร้าง" in user_text or "ทำ" in user_text:
                    # check for contact details before proceeding
                    listing = await store.get_listing(current_listing_id)
                    contact_phone = listing.get("contact_phone") or ""
                    contact_line = listing.get("contact_line") or ""
                    
                    user_db = await store.get_user_state(user_id)
                    if user_db:
                        phone_no = user_db.get("phone_no") or ""
                        line_address = user_db.get("line_address") or ""
                    else:
                        phone_no = ""
                        line_address = ""
                        
                    final_phone = contact_phone or phone_no
                    final_line = contact_line or line_address
                    
                    if not final_phone and (not final_line or final_line in ("Unknown", "null", "-", "ไม่ระบุ")):
                        await _save_state(user_id, {**state, "status": "waiting_contact_info"})
                        await line_bot.reply_text_message(reply_token, "พี่ลืมแจ้งข้อมูลติดต่อนะคะ รบกวนพิมพ์เบอร์โทร และ/หรือ Line ID ให้หนูหน่อยค่ะ เพื่อใส่ท้ายคลิป 📞")
                        return
                        
                    # Save context if fetched from user profile
                    if final_phone != contact_phone or final_line != contact_line:
                        listing["contact_phone"] = final_phone
                        listing["contact_line"] = final_line
                        await store.save_listing(current_listing_id, listing)
                        
                    if not user_db:
                        # Automatically create user with 100 free test credits if missing
                        await store.save_user_state(user_id, {"credit_balance": 100, "status": "waiting_render_confirm"})
                        current_credits = 100
                    else:
                        current_credits = user_db.get("credit_balance", 0)
                        if current_credits == 0:
                            # Auto-refill for testing
                            await store.save_user_state(user_id, {"credit_balance": 100})
                            current_credits = 100
                    if current_credits < 10:
                        await line_bot.reply_text_message(reply_token, "⚠️ เครดิตของพี่ไม่เพียงพอค่ะ กรุณาเติมแพ็กเกจก่อนสร้างวิดีโอนะคะ (ใช้ 10 เครดิต/วิดีโอ)")
                        return
                        
                    await _save_state(user_id, {"status": "idle", "current_listing_id": None, "images_count": 0, "accumulated_text": ""})
                    await line_bot.reply_text_message(reply_token, "หนูกำลังเรียบเรียงและตัดต่อวิดีโอให้พี่นะคะ รอสัก 1-3 นาทีค่ะ ⏳🎬")
                    import asyncio
                    asyncio.create_task(_process_and_send_video_bg(user_id, current_listing_id))
                    return
                else:
                    await line_bot.reply_text_message(reply_token, "พิมพ์ 'ยืนยัน' เพื่อสร้างวิดีโอ หรือ 'ยกเลิก' เพื่อทำรายการใหม่ค่ะ")
                    return

            # Action: 1.7 Collect Contact Info
            if status == "waiting_contact_info":
                parsed_data = await parse_listing_text(user_text)
                contact_phone = parsed_data.get("contact_phone") or ""
                contact_line = parsed_data.get("contact_line") or ""
                
                # Crude fallback if Perplexity fails
                if not contact_phone and not contact_line:
                    contact_phone = user_text[:50]
                    
                listing = await store.get_listing(current_listing_id)
                listing["contact_phone"] = contact_phone
                listing["contact_line"] = contact_line
                await store.save_listing(current_listing_id, listing)
                
                await _save_state(user_id, {**state, "status": "waiting_render_confirm"})
                await store.save_user_state(user_id, {"phone_no": contact_phone, "line_address": contact_line})
                
                await line_bot.reply_text_message(reply_token, "บันทึกข้อมูลติดต่อเรียบร้อยค่ะ ยืนยันสร้างวิดีโอมั้ยคะ? (ใช้ 10 เครดิต)\nพิมพ์ 'ยืนยัน' หรือ 'สร้าง' เพื่อเริ่มได้เลยค่ะ")
                return

            # Action: 2. Parse property text
            acc = state.get("accumulated_text", "")
            combined = f"{acc}\n{user_text}" if acc else user_text
            
            parsed_data = await parse_listing_text(combined)
            
            # Ensure listing_id exists to save data
            if not current_listing_id:
                current_listing_id = str(uuid.uuid4())
                await _save_state(user_id, {**state, "current_listing_id": current_listing_id})
                
            db_data = {"user_id": user_id, **parsed_data}
            await store.save_listing(current_listing_id, db_data)
            
            # Check essential fields
            condo_name = parsed_data.get("condo_name")
            area = parsed_data.get("area")
            price = parsed_data.get("price")
            l_type = parsed_data.get("listing_type")
            
            missing = []
            if not condo_name or condo_name in ("Unknown", "null", "ไม่ระบุ"): missing.append("ชื่อโครงการ")
            if not area or area in ("Unknown", "null", "ไม่ระบุ"): missing.append("ที่อยู่/ทำเล")
            if not price or price in ("Unknown", "null", "ไม่ระบุ"): missing.append("ราคา")
            if not l_type or l_type in ("Unknown", "null", "ไม่ระบุ"): missing.append("ประเภท (ขาย/เช่า)")
            
            if missing:
                await _save_state(user_id, {**state, "status": "waiting_info", "accumulated_text": combined})
                await line_bot.reply_text_message(reply_token, 
                    f"หนูได้ข้อมูลแล้ว แต่ยังขาด {', '.join(missing)} รบกวนพี่พิมพ์บอกหนูหน่อยนะคะ!")
            else:
                await _save_state(user_id, {**state, "status": "collecting_images", "accumulated_text": combined})
                images_count = state.get("images_count", 0)
                if images_count == 0:
                    await line_bot.reply_text_message(reply_token, 
                        "ข้อมูลครบถ้วนค่ะ! รบกวนพี่ส่งรูปภาพมาได้เลย (1-5 รูป)\nถ้ารูปครบตามต้องการแล้วพิมพ์คำว่า 'พอแล้ว' หรือ 'สร้าง' ได้เลยนะคะ 📸")
                else:
                    await line_bot.reply_text_message(reply_token, 
                        f"อัปเดตข้อมูลให้แล้วค่ะ ตอนนี้มีรูป {images_count}/5 รูป พิมพ์ 'พอแล้ว' ได้เลยค่ะ หรือจะส่งรูปเพิ่มก็ได้นะคะ")
            return

        # B. User sends an Image
        if msg_type == "image":
            if not current_listing_id:
                current_listing_id = str(uuid.uuid4())
                await _save_state(user_id, {**state, "current_listing_id": current_listing_id})
                db_data = {"user_id": user_id}
                await store.save_listing(current_listing_id, db_data)
                
            images_count = state.get("images_count", 0)
            if images_count >= 5:
                # Limit hit, auto transition to choosing_hook
                listing = await store.get_listing(current_listing_id)
                from app.services.hooks import generate_hooks
                hooks = generate_hooks(listing)
                await _save_state(user_id, {**state, "images_count": images_count, "status": "choosing_hook", "hooks": hooks})
                nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                reply_msg = f"รูปภาพครบ 5 รูปแล้วค่ะ\n\nน้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                await line_bot.reply_text_message(reply_token, reply_msg)
                return
                
            mid = message.get("id")
            try:
                # Download
                fp = await line_bot.download_content(mid)
                base_url = event.get("base_url", "")
                full_url = f"{base_url}/{fp}" if base_url else fp
                
                # Analyze Vision
                with open(fp, "rb") as image_file:
                    encoded_string = base64.b64encode(image_file.read()).decode('utf-8')
                ai_label = await analyze_room_image(encoded_string)
                
                # Save DB
                await store.save_image_record(current_listing_id, full_url, ai_label, images_count + 1)
                
                # Update State
                images_count += 1
                await _save_state(user_id, {**state, "images_count": images_count, "status": "collecting_images"})
                
                if images_count >= 5:
                    listing = await store.get_listing(current_listing_id)
                    from app.services.hooks import generate_hooks
                    hooks = generate_hooks(listing)
                    await _save_state(user_id, {**state, "images_count": images_count, "status": "choosing_hook", "hooks": hooks})
                    
                    nl = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
                    reply_msg = f"ได้รับรูปภาพครบ 5 รูปแล้วค่ะ\n\nน้องปังเตรียมแคปชั่นปังๆ ไว้ให้แล้ว พี่ชอบอันไหนพิมพ์เลขมาได้เลยนะคะ\n{nl}"
                else:
                    reply_msg = f"ได้รับรูปภาพแล้วค่ะ ({images_count}/5) รูปนี้หนูคิดว่าเป็น '{ai_label}' ค่ะ\nส่งรูปเพิ่มได้อีก ไม่เกิน 5 รูปนะคะ หรือถ้าพอแล้วให้พิมพ์ 'พอแล้ว' หรือ 'สร้าง' เพื่อไปต่อได้เลยค่ะ"
                    
                await line_bot.reply_text_message(reply_token, reply_msg)
            except Exception as e:
                logger.error("Failed to process image %s: %s", mid, e)
                await line_bot.reply_text_message(reply_token, "ขออภัยค่ะ หนูโหลดรูปนี้ไม่ได้ รบกวนส่งใหม่อีกครั้งนะคะ 🙏")
            return

    except Exception as e:
        logger.error("Error processing LINE message for user %s: %s", user_id, e)
        try:
            await line_bot.reply_text_message(reply_token, "ขออภัยค่ะ ระบบประมวลผลเกิดข้อผิดพลาด กรุณาลองใหม่อีกครั้งนะคะ 🙏")
        except Exception:
            pass
