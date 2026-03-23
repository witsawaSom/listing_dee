"""
Shotstack API service — renders property listing videos
using images, text overlays, and music from analysis data.

Docs: https://shotstack.io/docs/api/
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

SHOTSTACK_API_URL = "https://api.shotstack.io/edit/stage"  # Use "v1" for production


def _build_timeline(analysis_data: dict[str, Any]) -> dict:
    """
    Build a Shotstack timeline JSON from analysis data.
    Uses separate tracks for images, text overlays, and audio.
    """
    video_preview = analysis_data.get("video_preview", {})
    storyboard = video_preview.get("storyboard", [])
    images = analysis_data.get("image_urls", [])
    hook_line = video_preview.get("hook_line", "")
    caption = video_preview.get("caption", "")
    music = video_preview.get("music_suggestion", "")

    scene_duration = 3  # seconds per scene
    total_duration = max(len(storyboard) * scene_duration, scene_duration)

    # ----- Track 1 (top): Text overlays -----
    text_clips = []

    # Hook text — first 3 seconds
    if hook_line:
        text_clips.append(
            {
                "asset": {
                    "type": "title",
                    "text": hook_line,
                    "style": "chunk",
                    "size": "medium",
                },
                "start": 0,
                "length": scene_duration,
                "position": "center",
                "transition": {"in": "fade", "out": "fade"},
            }
        )

    # Scene scripts
    for i, scene in enumerate(storyboard):
        start = i * scene_duration
        script_text = scene.get("script", "")
        if script_text:
            text_clips.append(
                {
                    "asset": {
                        "type": "title",
                        "text": script_text,
                        "style": "subtitle",
                        "size": "small",
                    },
                    "start": start,
                    "length": scene_duration,
                    "position": "bottom",
                }
            )

    # Caption at the end
    if caption:
        text_clips.append(
            {
                "asset": {
                    "type": "title",
                    "text": caption[:80],  # keep short
                    "style": "minimal",
                    "size": "x-small",
                },
                "start": total_duration - scene_duration,
                "length": scene_duration,
                "position": "bottom",
            }
        )

    # ----- Track 2 (bottom): Background images -----
    image_clips = []

    for i, scene in enumerate(storyboard):
        start = i * scene_duration
        # Cycle through images if fewer images than scenes
        image_url = images[i % len(images)] if images else None

        if image_url:
            image_clips.append(
                {
                    "asset": {
                        "type": "image",
                        "src": image_url,
                    },
                    "start": start,
                    "length": scene_duration,
                    "effect": "zoomIn",
                    "transition": {
                        "in": "fade",
                        "out": "fade",
                    },
                }
            )

    # ----- Build tracks array (top → bottom) -----
    tracks = []
    if text_clips:
        tracks.append({"clips": text_clips})
    if image_clips:
        tracks.append({"clips": image_clips})

    # ----- Soundtrack (optional) -----
    # If you have a hosted audio URL you can add it here:
    # tracks.append({
    #     "clips": [{
    #         "asset": {"type": "audio", "src": "https://your-cdn.com/track.mp3", "volume": 0.5},
    #         "start": 0,
    #         "length": total_duration,
    #     }]
    # })

    timeline = {
        "timeline": {
            "background": "#000000",
            "fonts": [
                {
                    "src": "https://raw.githubusercontent.com/google/fonts/main/ofl/kanit/Kanit-Medium.ttf"
                }
            ],
            "tracks": tracks,
        },
        "output": {
            "format": "mp4",
            "resolution": "hd",
            "aspectRatio": "9:16",  # TikTok vertical
        },
    }

    return timeline


async def render_video(analysis_data: dict[str, Any]) -> dict:
    """
    Send a render request to Shotstack API.
    Returns the render response including render ID.
    """
    if "shotstack_payload" in analysis_data:
        timeline = analysis_data["shotstack_payload"]
        if isinstance(timeline, str):
            import json
            try:
                timeline = json.loads(timeline)
            except json.JSONDecodeError:
                timeline = _build_timeline(analysis_data)
    else:
        timeline = _build_timeline(analysis_data)

    logger.info("Sending render request to Shotstack...")

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{SHOTSTACK_API_URL}/render",
            json=timeline,
            headers={
                "x-api-key": settings.SHOTSTACK_API_KEY,
                "Content-Type": "application/json",
            },
        )
        response.raise_for_status()
        result = response.json()

    render_id = result.get("response", {}).get("id", "unknown")
    logger.info("Shotstack render started: %s", render_id)

    return result


async def get_render_status(render_id: str) -> dict:
    """Check the status of a render job."""
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            f"{SHOTSTACK_API_URL}/render/{render_id}",
            headers={"x-api-key": settings.SHOTSTACK_API_KEY},
        )
        response.raise_for_status()
        return response.json()
