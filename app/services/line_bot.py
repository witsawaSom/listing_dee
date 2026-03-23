"""
LINE Messaging API service — sends push messages to users.

Docs: https://developers.line.biz/en/docs/messaging-api/
"""

from __future__ import annotations

import logging

import httpx

import base64
import hashlib
import hmac
from typing import Any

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


async def reply_text_message(reply_token: str, text: str) -> None:
    """Send a text reply message using a reply_token."""
    payload = {
        "replyToken": reply_token,
        "messages": [{"type": "text", "text": text}],
    }
    
    # We use https://api.line.me/v2/bot/message/reply
    reply_url = "https://api.line.me/v2/bot/message/reply"

    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            reply_url,
            json=payload,
            headers={
                "Authorization": f"Bearer {settings.LINE_CHANNEL_ACCESS_TOKEN}",
                "Content-Type": "application/json",
            },
        )
        if response.status_code != 200:
            logger.error("Failed to send reply message: %s - %s", response.status_code, response.text)
        response.raise_for_status()

    logger.info("LINE reply message sent using reply_token: %s", reply_token)


def verify_signature(body: bytes, signature: str) -> bool:
    """Verify the signature from LINE."""
    if not settings.LINE_CHANNEL_SECRET:
        logger.warning("LINE_CHANNEL_SECRET is not configured.")
        return False
        
    hash_value = hmac.new(
        settings.LINE_CHANNEL_SECRET.encode("utf-8"), body, hashlib.sha256
    ).digest()
    expected_signature = base64.b64encode(hash_value).decode("utf-8")
    return hmac.compare_digest(signature, expected_signature)


async def download_content(message_id: str, save_dir: str = "uploaded_media") -> str:
    """Download content (image/video) from LINE and save to local folder.
    
    Returns the local file path.
    """
    import os
    from pathlib import Path

    content_url = f"https://api-data.line.me/v2/bot/message/{message_id}/content"
    save_path = Path(save_dir)
    save_path.mkdir(exist_ok=True)

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(
            content_url,
            headers={
                "Authorization": f"Bearer {settings.LINE_CHANNEL_ACCESS_TOKEN}",
            },
        )
        response.raise_for_status()

        # Determine extension from content-type
        content_type = response.headers.get("content-type", "")
        ext = ".jpg"
        if "video" in content_type:
            ext = ".mp4"
        elif "png" in content_type:
            ext = ".png"

        filepath = save_path / f"{message_id}{ext}"
        with open(filepath, "wb") as f:
            f.write(response.content)

    file_size_kb = filepath.stat().st_size / 1024
    logger.info("LINE content downloaded: %s (%.1f KB)", filepath, file_size_kb)
    return str(filepath)

async def get_profile(user_id: str) -> dict | None:
    """Fetch user profile from LINE."""
    url = f"https://api.line.me/v2/bot/profile/{user_id}"
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(
            url,
            headers={
                "Authorization": f"Bearer {settings.LINE_CHANNEL_ACCESS_TOKEN}",
            },
        )
        if response.status_code == 200:
            return response.json()
    return None
