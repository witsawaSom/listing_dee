from __future__ import annotations
"""
Step 6: ยืนยัน → Deduct Credit → Render Video → ส่ง Caption + Hashtag
"""

import asyncio
import logging
import traceback

from app.services import store, line_bot
from app.services.hook_shotstack_builder import build_hook_shotstack_json
from app.services.shotstack import render_video, get_render_status
from app.services.caption_generator import generate_caption_and_hashtags
from app.bot import state, messages

logger = logging.getLogger(__name__)


async def process_confirmation(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """ตรวจสอบเครดิตและเริ่มการเรนเดอร์"""
    if any(keyword in text for keyword in ["ยืนยัน", "สร้าง", "ทำ", "ตกลง"]):
        user_info = await store.get_user_state(user_id)
        credit = user_info.get("credit_balance", 0) if user_info else 0
        if credit < 10:
            await line_bot.reply_text_message(reply_token, messages.not_enough_credit(credit))
            return

        await line_bot.reply_text_message(reply_token, messages.RENDERING)
        asyncio.create_task(_process_and_send_video_bg(user_id, current_state))
        await state.save_state(user_id, {"status": "idle"})
    else:
        await line_bot.reply_text_message(reply_token, messages.CONFIRM_PROMPT)


async def _process_and_send_video_bg(user_id: str, current_state: dict) -> None:
    """Background task: render video + generate caption/hashtag"""
    try:
        listing_id = current_state.get("current_listing_id")
        hook_type = current_state.get("hook_type", 1)
        style_type = current_state.get("style_type", 1)
        selected_hook = current_state.get("selected_hook", "")

        user = await store.get_user_state(user_id)
        if not user:
            await line_bot.push_text_message(user_id, messages.RENDER_NO_USER)
            return

        listing = await store.get_listing(listing_id)
        if not listing:
            await line_bot.push_text_message(user_id, messages.RENDER_NO_LISTING)
            return

        # Deduct Credits
        if not await store.deduct_credit(user_id, listing_id, amount=10):
            await line_bot.push_text_message(user_id, messages.RENDER_NO_CREDIT)
            return

        # Get Image URLs
        image_urls = await store.get_listing_images(listing_id)
        if not image_urls:
            await line_bot.push_text_message(user_id, messages.RENDER_NO_IMAGES)
            return

        # Build Shotstack payload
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
            logger.error("Render/Caption failed: %s", err_msg)
            if "403" in err_msg or "401" in err_msg:
                await line_bot.push_text_message(user_id, messages.RENDER_API_KEY_ERROR)
            else:
                await line_bot.push_text_message(user_id, messages.render_error(err_msg))
            return

        render_id = render_result.get("response", {}).get("id")
        if not render_id:
            await line_bot.push_text_message(user_id, messages.RENDER_NO_ID)
            return

        # Poll for render completion
        video_url = await _poll_render_status(user_id, render_id)

        if video_url:
            await line_bot.push_video_message(user_id, video_url)

            caption = caption_data.get("caption", "")
            hashtags = caption_data.get("hashtags", [])
            hashtag_str = " ".join(hashtags)
            await line_bot.push_text_message(user_id, messages.caption_result(caption, hashtag_str))

            updated_user = await store.get_user_state(user_id)
            remaining_credits = updated_user.get("credit_balance", 0) if updated_user else 0
            await line_bot.push_text_message(user_id, messages.render_done(remaining_credits))
        else:
            await line_bot.push_text_message(user_id, messages.RENDER_TIMEOUT)

    except Exception as e:
        err_str = traceback.format_exc()
        logger.error("Failed background video process for %s: %s", user_id, err_str)
        try:
            await line_bot.push_text_message(user_id, messages.render_error(str(e)))
        except Exception:
            pass


async def _render_video_task(listing: dict) -> dict:
    """Helper to call render_video (for asyncio.gather)."""
    return await render_video(listing)


async def _poll_render_status(user_id: str, render_id: str) -> str:
    """Poll Shotstack API for render completion. Returns video URL or None."""
    progress_sent = False
    for i in range(40):
        await asyncio.sleep(10)
        if i == 12 and not progress_sent:
            await line_bot.push_text_message(user_id, messages.RENDER_PROGRESS)
            progress_sent = True
        status_data = await get_render_status(render_id)
        r_status = status_data.get("response", {}).get("status")
        if r_status == "done":
            return status_data.get("response", {}).get("url")
        elif r_status == "failed":
            return None
    return None
