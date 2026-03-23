"""
LINE Webhook endpoint — handles incoming messages from LINE users.

State machine flow:
  idle → waiting_info → waiting_confirm → waiting_media → waiting_hooks → waiting_optional → complete
"""

import json
import logging
import re
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, BackgroundTasks

from app.services import store, line_bot
from app.services.perplexity import enrich_property

router = APIRouter()
logger = logging.getLogger(__name__)

# In-memory fallback state (used when Supabase is unavailable)
_memory_state: dict[str, dict[str, Any]] = {}


async def _get_state(user_id: str) -> dict:
    """Get user state, falling back to in-memory if Supabase fails."""
    try:
        state = await store.get_user_state(user_id)
        if state is not None:
            return state
    except Exception:
        logger.warning("Supabase unavailable, using in-memory state for %s", user_id)
    return _memory_state.get(user_id, {})


async def _save_state(user_id: str, data: dict) -> None:
    """Save user state, falling back to in-memory if Supabase fails."""
    _memory_state[user_id] = data
    try:
        await store.save_user_state(user_id, data)
    except Exception:
        logger.warning("Supabase unavailable, saved to in-memory for %s", user_id)


async def _save_listing(user_id: str, listing_data: dict) -> None:
    """Save the final listing data to database (Supabase or in-memory)."""
    listing_id = f"listing_{user_id}"
    listing_data["listing_id"] = listing_id
    listing_data["line_user_id"] = user_id
    try:
        await store.save_analysis(listing_id, listing_data)
        logger.info("Listing saved to DB: %s for user %s", listing_id, user_id)
    except Exception as exc:
        _memory_state[listing_id] = listing_data
        logger.warning("DB save failed, saved listing in-memory: %s", exc)


# ---------------------------------------------------------------------------
# Event handler
# ---------------------------------------------------------------------------


async def handle_message_event(event: dict) -> None:
    """Process a single message event from LINE."""
    if event.get("type") != "message":
        return

    message = event.get("message", {})
    msg_type = message.get("type")  # text, image, video
    user_id = event.get("source", {}).get("userId")
    reply_token = event.get("replyToken")

    if not user_id or not reply_token:
        return

    state = await _get_state(user_id)
    status = state.get("status", "idle")

    try:
        # ==============================================================
        # idle → ถามชื่อคอนโด + ทำเล
        # ==============================================================
        if status == "idle":
            await _save_state(user_id, {
                "status": "waiting_info",
                "accumulated_text": message.get("text", ""),
            })
            await line_bot.reply_text_message(reply_token, (
                "สวัสดีครับ! 🏢✨\n"
                "ยินดีช่วยสร้างวิดีโอคอนโดให้ครับ\n\n"
                "รบกวนส่งข้อมูลมาให้หน่อยนะครับ:\n"
                "1️⃣ ชื่อโครงการ (เช่น ดีคอนโด รามคำแหง 9)\n"
                "2️⃣ ทำเล/ย่าน (เช่น รามคำแหง, หัวหมาก)\n\n"
                "พิมพ์มาในข้อความเดียวได้เลยครับ 😊"
            ))
            return

        # ==============================================================
        # waiting_info → เรียก enrich API
        # ==============================================================
        if status == "waiting_info":
            if msg_type != "text":
                await line_bot.reply_text_message(reply_token,
                    "ตอนนี้ต้องการข้อมูลชื่อโครงการกับทำเลก่อนนะครับ\n"
                    "รบกวนพิมพ์เป็นข้อความให้หน่อยครับ 😊")
                return

            user_text = message["text"].strip()
            acc = state.get("accumulated_text", "")
            combined = f"{acc}\n{user_text}" if acc else user_text

            enrich_result = await enrich_property(combined)
            ext = enrich_result.get("extracted_data", {})
            name = ext.get("condo_name")
            area = ext.get("area")
            name_ok = name and name not in ("Unknown", "null", "ไม่ระบุ", "")
            area_ok = area and area not in ("Unknown", "null", "ไม่ระบุ", "")

            if not name_ok or not area_ok:
                missing = []
                if not name_ok: missing.append("'ชื่อโครงการ'")
                if not area_ok: missing.append("'ทำเล/ย่าน'")
                await _save_state(user_id, {"status": "waiting_info", "accumulated_text": combined})
                await line_bot.reply_text_message(reply_token,
                    f"ข้อมูลยังไม่ครบนะครับ 😅\nยังขาด: {', '.join(missing)}\n\n"
                    "รบกวนส่งข้อมูลเพิ่มเติมมาอีกนิดนะครับ")
                return

            # ข้อมูลครบ → แสดงสรุป แล้วไป waiting_confirm
            transport = enrich_result.get("transportation", {})
            selling_point = enrich_result.get("key_selling_point", "")
            room_api = enrich_result.get("project_info", {}).get("room_size_range", "")

            await _save_state(user_id, {
                "status": "waiting_confirm",
                "enrich_result": enrich_result,
                "condo_name": name,
                "area": area,
                "media_files": [],
                "confirm_step": 1,
            })

            parts = [
                "✅ ได้ข้อมูลโครงการแล้วครับ!\n",
                f"🏢 โครงการ: {name}",
                f"📍 ทำเล: {area}",
            ]
            if selling_point:
                parts.append(f"⭐ จุดเด่น: {selling_point}")
            for k, lbl in [("bts","🚈 BTS"),("mrt","🚇 MRT"),("arl","✈️ ARL")]:
                t = transport.get(k, {})
                if t and t.get("name"):
                    parts.append(f"{lbl}: {t['name']} ({t.get('distance_meters','?')}m)")
            if room_api:
                parts.append(f"📐 ขนาดห้อง (จาก API): {room_api}")

            parts.append(
                "\n❓ ขั้นตอนถัดไป: ยืนยันรายละเอียดห้องครับ\n"
                "คอนโดนี้ต้องการ 'ขาย' หรือ 'ปล่อยเช่า' ครับ?\n\n"
                "พิมพ์ตอบ:\n• ขาย\n• เช่า\n• ขาย+เช่า (ทั้งสองแบบ)"
            )
            await line_bot.reply_text_message(reply_token, "\n".join(parts))
            return

        # ==============================================================
        # waiting_confirm → ถาม ขาย/เช่า → ราคา → ขนาดห้อง → ชั้น
        # ==============================================================
        if status == "waiting_confirm":
            if msg_type != "text":
                await line_bot.reply_text_message(reply_token,
                    "รบกวนพิมพ์เป็นข้อความตอบคำถามครับ 😊")
                return

            user_text = message["text"].strip()
            step = state.get("confirm_step", 1)

            # ---- Step 1: ขายหรือเช่า ----
            if step == 1:
                low = user_text.lower()
                if "ขาย" in low and "เช่า" in low:
                    lt = "ขาย+เช่า"
                elif "ขาย" in low:
                    lt = "ขาย"
                elif "เช่า" in low or "rent" in low:
                    lt = "เช่า"
                else:
                    lt = user_text

                await _save_state(user_id, {**state, "confirm_step": 2, "listing_type": lt})

                if lt == "ขาย+เช่า":
                    ex = "• ขาย 2.5 ล้าน เช่า 12,000/เดือน"
                elif lt == "เช่า":
                    ex = "• 12,000/เดือน\n• เช่าเพียง 15,000"
                else:
                    ex = "• 2.5 ล้าน\n• ขายแค่ 3,200,000"

                await line_bot.reply_text_message(reply_token,
                    f"📋 ประเภท: {lt}\n\n💰 ราคาที่ต้องการเท่าไหร่ครับ?\n\nตัวอย่าง:\n{ex}")
                return

            # ---- Step 2: ราคา ----
            if step == 2:
                await _save_state(user_id, {**state, "confirm_step": 3, "price_info": user_text})
                room_api = state.get("enrich_result", {}).get("project_info", {}).get("room_size_range", "")

                msg = f"💰 ราคา: {user_text}\n\n📐 ห้องที่ต้องการขาย/เช่า ขนาดเท่าไหร่ครับ?\n\nตัวอย่าง:\n• 28 ตร.ม.\n• 35 ตารางเมตร"
                if room_api:
                    msg += f"\n• หรือพิมพ์ 'ตาม API' (ขนาดจาก API: {room_api})"

                await line_bot.reply_text_message(reply_token, msg)
                return

            # ---- Step 3: ขนาดห้อง ----
            if step == 3:
                room_api = state.get("enrich_result", {}).get("project_info", {}).get("room_size_range", "")
                if any(kw in user_text.lower() for kw in ["ตาม api", "ตาม", "เหมือนกัน"]) and room_api:
                    rs = room_api
                else:
                    rs = user_text

                await _save_state(user_id, {**state, "confirm_step": 4, "room_size": rs})
                await line_bot.reply_text_message(reply_token,
                    f"📐 ขนาดห้อง: {rs}\n\n"
                    "🏗️ ห้องอยู่ชั้นไหนครับ?\n\nตัวอย่าง:\n• ชั้น 15\n• ชั้น 8 วิวสวน\n• พิมพ์ 'ไม่ระบุ' ถ้าไม่ต้องการใส่")
                return

            # ---- Step 4: ชั้น → ไป waiting_media ----
            if step == 4:
                skip = ["ไม่ระบุ", "ข้าม", "skip", "ไม่มี", "-"]
                floor = "" if any(kw in user_text.lower() for kw in skip) else user_text

                await _save_state(user_id, {**state, "status": "waiting_media", "floor_info": floor})

                parts = [
                    "✅ ยืนยันข้อมูลเรียบร้อยครับ!\n",
                    f"🏢 โครงการ: {state.get('condo_name','')}",
                    f"📍 ทำเล: {state.get('area','')}",
                    f"📋 ประเภท: {state.get('listing_type','')}",
                    f"💰 ราคา: {state.get('price_info','')}",
                    f"📐 ขนาดห้อง: {state.get('room_size','')}",
                ]
                if floor:
                    parts.append(f"🏗️ ชั้น: {floor}")
                parts.append(
                    "\n📸 ขั้นตอนถัดไป: ส่งรูปภาพหรือวิดีโอของห้อง/โครงการมาได้เลยครับ"
                    "\n(ส่งได้หลายรูป พร้อมแล้วพิมพ์ 'ต่อไป')"
                )
                await line_bot.reply_text_message(reply_token, "\n".join(parts))
                return

            return

        # ==============================================================
        # waiting_media → รับรูป/วิดีโอ
        # ==============================================================
        if status == "waiting_media":
            files = state.get("media_files", [])

            if msg_type in ("image", "video"):
                mid = message.get("id")
                try:
                    fp = await line_bot.download_content(mid)
                    base_url = event.get("base_url", "")
                    full_url = f"{base_url}/{fp}" if base_url else fp
                    files.append({"type": msg_type, "path": fp, "url": full_url, "message_id": mid})
                    await _save_state(user_id, {**state, "media_files": files})
                    label = "รูปภาพ" if msg_type == "image" else "วิดีโอ"
                    await line_bot.reply_text_message(reply_token,
                        f"📥 ได้รับ{label}แล้วครับ ({len(files)} ไฟล์)\n"
                        "ส่งเพิ่มได้อีก หรือพิมพ์ 'ต่อไป' เพื่อไปขั้นตอนถัดไปครับ")
                except Exception as e:
                    logger.error("Failed to download content %s: %s", mid, e)
                    await line_bot.reply_text_message(reply_token,
                        "ขออภัยครับ ดาวน์โหลดไฟล์ไม่สำเร็จ ลองส่งใหม่อีกครั้งครับ 🙏")
                return

            if msg_type == "text":
                txt = message["text"].strip().lower()
                done_kw = ["เสร็จแล้ว", "ต่อไป", "ถัดไป", "next", "done", "ไม่มีแล้ว", "พอแล้ว"]

                if any(kw in txt for kw in done_kw):
                    if not files:
                        await line_bot.reply_text_message(reply_token,
                            "ยังไม่ได้รับรูปหรือวิดีโอเลยนะครับ 😅\n"
                            "รบกวนส่งมาอย่างน้อย 1 รูปก่อนครับ")
                        return

                    # → แสดง marketing hooks
                    hooks = state.get("enrich_result", {}).get("marketing_hooks", [])
                    await _save_state(user_id, {**state, "status": "waiting_hooks"})

                    hp = ["🎯 Marketing Hooks จาก AI ครับ:\n"]
                    for i, h in enumerate(hooks, 1):
                        hp.append(
                            f"{i}. [{h.get('category','')}]\n"
                            f"   📌 {h.get('headline','')}\n"
                            f"   📝 {h.get('sub_headline','')}"
                        )
                    hp.append(
                        "\n✅ เลือก hook โดยพิมพ์ตัวเลข (เช่น 1,3)\n"
                        "หรือพิมพ์ 'ทั้งหมด' เพื่อเลือกทั้ง 4 ตัว\n"
                        "หรือพิมพ์ 'ต่อไป' เพื่อข้ามไปขั้นตอนถัดไป"
                    )
                    await line_bot.reply_text_message(reply_token, "\n".join(hp))
                else:
                    await line_bot.reply_text_message(reply_token,
                        "📸 รบกวนส่งรูปภาพหรือวิดีโอมาได้เลยครับ\n"
                        "หรือพิมพ์ 'ต่อไป' ถ้าส่งรูปครบแล้วครับ")
            return

        # ==============================================================
        # waiting_hooks → เลือก hooks
        # ==============================================================
        if status == "waiting_hooks":
            if msg_type != "text":
                await line_bot.reply_text_message(reply_token,
                    "รบกวนพิมพ์ตัวเลข hook ที่ต้องการ หรือพิมพ์ 'ทั้งหมด' ครับ 😊")
                return

            user_text = message["text"].strip()
            hooks = state.get("enrich_result", {}).get("marketing_hooks", [])
            selected = []
            skip_kw = ["ต่อไป", "ถัดไป", "next", "ข้าม", "skip"]

            if any(kw in user_text.lower() for kw in skip_kw):
                selected = hooks
            elif "ทั้งหมด" in user_text or "all" in user_text.lower():
                selected = hooks
            else:
                nums = re.findall(r'\d+', user_text)
                for n in nums:
                    idx = int(n) - 1
                    if 0 <= idx < len(hooks):
                        selected.append(hooks[idx])

            if not selected and hooks:
                selected = hooks

            await _save_state(user_id, {**state, "status": "waiting_optional", "selected_hooks": selected})
            await line_bot.reply_text_message(reply_token,
                f"✅ เลือก {len(selected)} hooks แล้วครับ!\n\n"
                "📝 ขั้นตอนสุดท้ายครับ! ถ้ามีข้อมูลเพิ่มเติม ส่งมาได้เลย:\n\n"
                "🛏️ รูปแบบห้อง (เช่น 1 นอน แต่งครบ)\n"
                "📌 รายละเอียดเพิ่มเติม (เช่น วิวสวย ฟอร์นิเจอร์ครบ)\n\n"
                "พิมพ์ข้อมูลมาได้เลย หรือพิมพ์ 'ข้าม' ถ้าไม่มีข้อมูลเพิ่มครับ 😊")
            return

        # ==============================================================
        # waiting_optional → ข้อมูลเพิ่มเติม แล้วบันทึกลง DB
        # ==============================================================
        if status == "waiting_optional":
            if msg_type != "text":
                await line_bot.reply_text_message(reply_token,
                    "รบกวนพิมพ์เป็นข้อความ หรือพิมพ์ 'ข้าม' ครับ 😊")
                return

            user_text = message["text"].strip()
            skip_kw = ["ข้าม", "skip", "ไม่มี", "พอแล้ว", "เสร็จ", "จบ", "done"]
            optional_info = state.get("optional_info", "")

            if any(kw in user_text.lower() for kw in skip_kw):
                pass  # ข้ามไปเลย
            else:
                optional_info = f"{optional_info}\n{user_text}" if optional_info else user_text
                await _save_state(user_id, {**state, "optional_info": optional_info})
                await line_bot.reply_text_message(reply_token,
                    "📝 ได้รับข้อมูลเพิ่มเติมแล้วครับ!\n"
                    "ส่งเพิ่มได้อีก หรือพิมพ์ 'เสร็จ' เพื่อไปขั้นตอนสุดท้ายครับ")
                return

            # ไปขั้นตอน CTA (รอข้อมูลติดต่อ)
            await _save_state(user_id, {**state, "status": "waiting_cta", "optional_info": optional_info})
            await line_bot.reply_text_message(reply_token,
                "📞 ขั้นตอนสุดท้ายก่อนสร้างวิดีโอครับ!\n"
                "รบกวนขอข้อมูลติดต่อ (เบอร์โทร หรือ LINE ID) สำหรับใส่ท้ายคลิปวิดีโอ (CTA) ครับ\n\n"
                "ตัวอย่าง:\n"
                "• โทร 081-234-5678, Line: @condoforu\n"
                "• หรือพิมพ์ 'ข้าม' ถ้าไม่ต้องการใส่ข้อมูลติดต่อครับ 😊")
            return

        # ==============================================================
        # waiting_cta → ข้อมูลติดต่อ แล้วบันทึกลง DB
        # ==============================================================
        if status == "waiting_cta":
            if msg_type != "text":
                await line_bot.reply_text_message(reply_token,
                    "รบกวนพิมพ์เป็นข้อความ หรือพิมพ์ 'ข้าม' ครับ 😊")
                return

            user_text = message["text"].strip()
            skip_kw = ["ข้าม", "skip", "ไม่มี", "-", "ไม่มีเบอร์"]
            contact_info = "" if any(kw in user_text.lower() for kw in skip_kw) else user_text

            # ---- บันทึกข้อมูลทั้งหมดลง DB ----
            enrich_result = state.get("enrich_result", {})
            media_files = state.get("media_files", [])
            selected_hooks = state.get("selected_hooks", [])
            price_info = state.get("price_info", "")
            listing_type = state.get("listing_type", "")
            room_size = state.get("room_size", "")
            floor_info = state.get("floor_info", "")
            optional_info = state.get("optional_info", "")

            listing_data = {
                "condo_name": state.get("condo_name", ""),
                "area": state.get("area", ""),
                "listing_type": listing_type,
                "price_info": price_info,
                "room_size": room_size,
                "floor_info": floor_info,
                "enrich_result": json.dumps(enrich_result, ensure_ascii=False),
                "media_files": json.dumps(media_files, ensure_ascii=False),
                "selected_hooks": json.dumps(selected_hooks, ensure_ascii=False),
                "optional_info": optional_info,
                "contact_info": contact_info,
                "status": "complete",
            }
            await _save_listing(user_id, listing_data)
            await _save_state(user_id, {"status": "waiting_render_confirm"})

            # สรุปผล
            parts = [
                "🎉 บันทึกข้อมูลครบถ้วนแล้วครับ!\n",
                f"🏢 โครงการ: {state.get('condo_name','')}",
                f"📍 ทำเล: {state.get('area','')}",
                f"📋 ประเภท: {listing_type}",
                f"💰 ราคา: {price_info}" if price_info else None,
                f"📐 ขนาดห้อง: {room_size}" if room_size else None,
                f"🏗️ ชั้น: {floor_info}" if floor_info else None,
                f"📞 ติดต่อ: {contact_info}" if contact_info else None,
                f"📸 ไฟล์สื่อ: {len(media_files)} ไฟล์",
                f"🎯 Marketing hooks: {len(selected_hooks)} ตัว",
            ]
            if optional_info:
                parts.append(f"📝 เพิ่มเติม: {optional_info}")
            if selected_hooks:
                parts.append("\n--- Hooks ที่เลือก ---")
                for i, h in enumerate(selected_hooks, 1):
                    parts.append(f"{i}. {h.get('headline','')}")
            parts.append(
                "\nคุณต้องการให้ระบบสร้างวิดีโอจากข้อมูลนี้เลยไหมครับ? 🎬\n"
                "(พิมพ์ 'สร้าง' หรือ 'ไม่สร้าง')"
            )
            await line_bot.reply_text_message(reply_token,
                "\n".join(p for p in parts if p is not None))
            return

        # ==============================================================
        # waiting_render_confirm → สั่งสร้างวิดีโอ
        # ==============================================================
        if status == "waiting_render_confirm":
            user_text = message.get("text", "").strip()
            if "ไม่" in user_text or "ข้าม" in user_text:
                await _save_state(user_id, {"status": "idle"})
                await line_bot.reply_text_message(reply_token, "บันทึกข้อมูลเรียบร้อยครับ หากต้องการสร้างวิดีโอภายหลังสามารถทักมาใหม่ได้เลยครับ 😊")
                return
            elif "สร้าง" in user_text or "ทำ" in user_text:
                await _save_state(user_id, {"status": "idle"})
                await line_bot.reply_text_message(reply_token, "กำลังเรียบเรียงบทและตรวจสอบคิวเรนเดอร์ รอสักครู่นะครับ ⏳\n(ใช้เวลาประมาณ 1-3 นาที จะมีวิดีโอส่งกลับมาให้ครับ)")
                
                # Trigger background task using asyncio
                import asyncio
                asyncio.create_task(_process_and_send_video_bg(user_id))
                return
            else:
                await line_bot.reply_text_message(reply_token, "พิมพ์ 'สร้าง' หรือ 'ไม่สร้าง' ครับ 😊")
                return

        # ==============================================================
        # complete → reset
        # ==============================================================
        if status == "complete":
            await _save_state(user_id, {"status": "idle"})
            await handle_message_event(dict(event))
            return

    except Exception as e:
        logger.error("Error processing LINE message for user %s: %s", user_id, e)
        try:
            await line_bot.reply_text_message(reply_token,
                "ขออภัยครับ ระบบประมวลผลเกิดข้อผิดพลาด กรุณาลองใหม่อีกครั้ง 🙏")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Background task for rendering video and sending back to LINE
# ---------------------------------------------------------------------------
async def _process_and_send_video_bg(user_id: str):
    import json
    import asyncio
    from app.services.storyboard import generate_storyboard
    from app.services.shotstack_builder import build_shotstack_json
    from app.services import store, line_bot
    from app.services.shotstack import render_video, get_render_status

    try:
        listing_key = f"listing_{user_id}"
        listing = await store.get_analysis(listing_key)
        if not listing:
            listing = _memory_state.get(listing_key)
            
        if not listing:
            await line_bot.push_text_message(user_id, "❌ ไม่พบข้อมูล Listing กรุณาลองทำรายการตั้้งแต่ต้นใหม่ครับ")
            return
            
        # 1. Generate Storyboard JSON
        raw_hooks = listing.get("selected_hooks", "[]")
        selected_hooks = json.loads(raw_hooks) if isinstance(raw_hooks, str) else raw_hooks
        raw_media = listing.get("media_files", "[]")
        media_files = json.loads(raw_media) if isinstance(raw_media, str) else raw_media
        
        selected_hook = selected_hooks[0] if selected_hooks else {}
        image_urls = [f.get("url", f.get("path", "")) for f in media_files if f.get("url") or f.get("path")]
        
        storyboard = await generate_storyboard(
            selected_hook=selected_hook,
            condo_name=listing.get("condo_name", ""),
            location=listing.get("area", ""),
            price=listing.get("price_info", ""),
            room_size=listing.get("room_size", ""),
            image_urls=image_urls,
            contact_phone="",
            contact_line="",
            contact_info=listing.get("contact_info", ""),
        )
        
        # 2. Build Shotstack Payload
        shotstack_payload = build_shotstack_json(storyboard)
        
        # 3. Request Render
        listing["storyboard_json"] = storyboard
        listing["shotstack_payload"] = shotstack_payload
        
        try:
            await store.save_analysis(listing_key, listing)
        except Exception:
            _memory_state[listing_key] = listing
            
        render_result = await render_video(listing)
        render_id = render_result.get("response", {}).get("id")
        
        if not render_id:
            await line_bot.push_text_message(user_id, "❌ ระบบรับคำสั่ง Render ผิดพลาด กรุณาลองใหม่ภายหลังครับ")
            return
            
        # 4. Poll and Send via LINE
        video_url = None
        for _ in range(40):  # Wait max ~6.5 minutes
            await asyncio.sleep(10)
            status_data = await get_render_status(render_id)
            status = status_data.get("response", {}).get("status")
            if status == "done":
                video_url = status_data.get("response", {}).get("url")
                break
            elif status == "failed":
                break
                
        if video_url:
            await line_bot.push_video_message(user_id, video_url)
            await line_bot.push_text_message(user_id, "เสร็จเรียบร้อยครับ! 🎉 นี่คือวิดีโอของคุณ พร้อมให้ดาวน์โหลดนำไปโพสต์ได้เลยครับ\n\nทักมาใหม่ได้เสมอถ้าต้องการสร้างวิดีโอรายการอื่นเพิ่มนะครับ 😊")
        else:
            await line_bot.push_text_message(user_id, "❌ ขออภัยครับ ระบบประมวลผลวิดีโอขัดข้อง หรือใช้เวลานานเกินไป กรุณาติดต่อทีมงานครับ 🙏")
            
    except Exception as e:
        import traceback
        err_str = traceback.format_exc()
        logger.error("Failed background video process for %s: %s", user_id, err_str)
        try:
            await line_bot.push_text_message(user_id, f"❌ ระบบขัดข้อง: {e}\n\n{err_str[:400]}")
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
    """Webhook endpoint to receive events from LINE Messaging API."""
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
            background_tasks.add_task(handle_message_event, event)
    except Exception as e:
        logger.error("Error parsing LINE webhook payload: %s", e)
        raise HTTPException(status_code=400, detail="Bad request payload")

    return "OK"


@router.get("/webhook/line/debug/data")
async def debug_data():
    """Debug endpoint to view in-memory state and saved listings."""
    listings = {k: v for k, v in _memory_state.items() if k.startswith("listing_")}
    user_states = {k: v for k, v in _memory_state.items() if not k.startswith("listing_")}
    return {
        "user_states": user_states,
        "listings": listings,
        "total_users": len(user_states),
        "total_listings": len(listings),
    }
