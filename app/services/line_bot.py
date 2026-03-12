"""
LINE Messaging API service — sends push messages to users.

Docs: https://developers.line.biz/en/docs/messaging-api/
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

LINE_API_URL = "https://api.line.me/v2/bot/message/push"


async def push_text_message(user_id: str, text: str) -> None:
    """Send a text push message to a LINE user."""
    payload = {
        "to": user_id,
        "messages": [{"type": "text", "text": text}],
    }

    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            LINE_API_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {settings.LINE_CHANNEL_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
        )
        response.raise_for_status()

    logger.info("LINE push message sent to user: %s", user_id)


async def push_video_message(user_id: str, video_url: str, preview_url: str | None = None) -> None:
    """Send a video push message to a LINE user."""
    payload = {
        "to": user_id,
        "messages": [
            {
                "type": "video",
                "originalContentUrl": video_url,
                "previewImageUrl": preview_url or video_url,
            }
        ],
    }

    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            LINE_API_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {settings.LINE_CHANNEL_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
        )
        response.raise_for_status()

    logger.info("LINE video message sent to user: %s", user_id)
