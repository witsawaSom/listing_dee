from __future__ import annotations
"""
Step 4: เลือก Hook / Hook Type / Style Type
"""

import logging

from app.services import store, line_bot
from app.services.hooks import generate_hooks
from app.bot import state, messages

logger = logging.getLogger(__name__)


async def transition_to_choosing_hook(user_id: str, reply_token, current_state: dict) -> None:
    """สร้าง Hooks แล้วให้ user เลือก"""
    listing_id = current_state.get("current_listing_id")
    listing = await store.get_listing(listing_id) or {}

    hooks = generate_hooks(listing)

    new_state = {**current_state, "status": "choosing_hook", "hooks": hooks}
    await state.save_state(user_id, new_state)

    hooks_str = "\n".join([f"{i+1}. {h}" for i, h in enumerate(hooks)])
    msg = messages.choose_hook(hooks_str, len(hooks))

    if reply_token:
        await line_bot.reply_text_message(reply_token, msg)
    else:
        await line_bot.push_text_message(user_id, msg)


async def process_hook_selection(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """รับหมายเลข Hook ที่ user เลือก"""
    hooks = current_state.get("hooks", [])

    if not hooks:
        await line_bot.reply_text_message(reply_token, messages.HOOK_SESSION_LOST)
        return

    try:
        idx = int(text.strip()) - 1
        if 0 <= idx < len(hooks):
            selected_hook = hooks[idx]

            listing_id = current_state.get("current_listing_id")
            if listing_id:
                try:
                    await store.save_listing(listing_id, {"hook": selected_hook})
                except Exception as e:
                    logger.error("Failed to save hook: %s", e)

            new_state = {**current_state, "status": "choosing_hook_type", "selected_hook": selected_hook}
            await state.save_state(user_id, new_state)
            await line_bot.reply_text_message(reply_token, messages.hook_selected(selected_hook))
        else:
            await line_bot.reply_text_message(reply_token, messages.invalid_hook_range(len(hooks)))
    except ValueError:
        await line_bot.reply_text_message(reply_token, messages.invalid_hook_type(len(hooks)))


async def process_hook_type_selection(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """รับหมายเลข hook_type 1-3"""
    try:
        hook_type = int(text.strip())
        if hook_type not in (1, 2, 3):
            await line_bot.reply_text_message(reply_token, messages.INVALID_HOOK_NUM)
            return

        new_state = {**current_state, "status": "choosing_style_type", "hook_type": hook_type}
        await state.save_state(user_id, new_state)
        await line_bot.reply_text_message(reply_token, messages.hook_type_selected(hook_type))
    except ValueError:
        await line_bot.reply_text_message(reply_token, messages.INVALID_HOOK_NUM)


async def process_style_type_selection(user_id: str, reply_token: str, text: str, current_state: dict) -> None:
    """รับหมายเลข style_type 1-3 แล้วแสดงสรุป"""
    from app.bot.steps.step5_summary import show_summary

    try:
        style_type = int(text.strip())
        if style_type not in (1, 2, 3):
            await line_bot.reply_text_message(reply_token, messages.INVALID_HOOK_NUM)
            return

        new_state = {**current_state, "status": "confirming", "style_type": style_type}
        await state.save_state(user_id, new_state)

        await show_summary(user_id, reply_token, new_state)
    except ValueError:
        await line_bot.reply_text_message(reply_token, messages.INVALID_HOOK_NUM)
