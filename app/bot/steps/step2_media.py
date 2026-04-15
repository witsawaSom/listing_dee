from __future__ import annotations
"""
Step 2: รับรูปภาพ 1-5 รูป + Batch Vision Analysis
"""

import logging

from app.services import store, line_bot
from app.services.vision import batch_analyze_images
from app.bot import state, messages

logger = logging.getLogger(__name__)


async def handle_image_logic(user_id: str, reply_token: str, message: dict, current_state: dict, base_url: str) -> None:
    """ดาวน์โหลดและเก็บรูปภาพ"""
    status = current_state.get("status", "idle")

    if not current_state.get("current_listing_id"):
        await line_bot.reply_text_message(reply_token, messages.ASK_PROJECT_FIRST)
        return

    if status not in ("collecting_media",):
        if status == "idle":
            await line_bot.reply_text_message(reply_token, messages.ASK_PROJECT_FIRST)
            return

    listing_id = current_state.get("current_listing_id")

    # ดึง count จาก DB
    try:
        current_images = await store.get_listing_images(listing_id)
        img_count = len(current_images) if current_images else 0
    except Exception:
        img_count = current_state.get("images_count", 0)

    if img_count >= 5:
        await transition_to_waiting_info(user_id, reply_token, current_state)
        return

    try:
        file_path = await line_bot.download_content(message.get("id"))
        full_url = f"{base_url}/{file_path}" if base_url else file_path

        await store.save_image_record(listing_id, full_url, "รอวิเคราะห์", img_count + 1, local_path=file_path)

        new_img_count = img_count + 1
        new_state = {**current_state, "images_count": new_img_count, "current_listing_id": listing_id, "status": "collecting_media"}
        remaining = 5 - new_img_count

        await line_bot.reply_text_message(reply_token, messages.received_image(new_img_count, remaining))
        await state.save_state(user_id, new_state)

        if new_img_count >= 5:
            await transition_to_waiting_info(user_id, None, new_state)

    except Exception as e:
        logger.error("handle_image_logic error: %s", e)
        await line_bot.reply_text_message(reply_token, messages.IMAGE_DOWNLOAD_FAIL)


async def transition_to_waiting_info(user_id: str, reply_token, current_state: dict) -> None:
    """Batch analyze รูปทั้งหมด → เช็ค critical fields + contact → ถามถ้ายังขาด"""
    from app.bot.steps.step3_info import get_missing_fields
    from app.bot.steps.step4_hook import transition_to_choosing_hook

    listing_id = current_state.get("current_listing_id")

    # --- Batch analyze images (1 Vision API call) ---
    images = await store.get_listing_images(listing_id)
    local_paths = [img.get("local_path", "") for img in images if img.get("local_path")]

    if local_paths:
        await line_bot.push_text_message(user_id, messages.ANALYZING_IMAGES)
        analysis = await batch_analyze_images(local_paths)
        labels = analysis.get("labels", [])
        best_index = analysis.get("best_index", 0)

        await store.update_image_labels(listing_id, labels, best_index)
        current_state = {**current_state, "best_image_index": best_index}

        labels_str = ", ".join([f"{i+1}.{l}" for i, l in enumerate(labels)])
        await line_bot.push_text_message(user_id, messages.analysis_result(labels_str, best_index))

    # --- เช็ค missing fields ---
    listing = await store.get_listing(listing_id) or {}
    user_info = await store.get_user_state(user_id) or {}
    missing = get_missing_fields(listing, user_info)

    if missing:
        missing_list_str = "\n".join([f"- {m}" for m in missing])
        new_state = {**current_state, "status": "waiting_info", "current_listing_id": listing_id}
        await state.save_state(user_id, new_state)
        await line_bot.push_text_message(user_id, messages.ask_missing_fields(missing_list_str))
    else:
        await transition_to_choosing_hook(user_id, reply_token, current_state)
