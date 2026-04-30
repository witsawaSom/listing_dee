"""
Converts the GPT storyboard JSON into a Shotstack API compatible JSON payload.
Supports multiple hook types (first 3 seconds) and style types (body + CTA).
"""

from typing import Any, Dict, List
from app.services.shotstack_builder import (
    _create_clip,
    _create_hook_text_clip,
    _create_sub_hook_text_clip,
    _create_label_text_clip,
    _create_sub_label_text_clip,
    _create_cta_text_clip,
    _create_scene_clip,
    _create_sfx_clip,
    _create_sfx_url,
)

# ============================================================
#  FONT / OUTPUT CONFIG (shared)
# ============================================================
FONT_SRC = "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kmb-6zhbe-kb1s7-tqs6w-mxga3t/source.ttf"

OUTPUT_CONFIG = {
    "format": "mp4",
    "fps": 25,
    "size": {
        "width": 576,
        "height": 1024,
    },
}


# ============================================================
#  MAIN ENTRY POINT
# ============================================================
def build_hook_shotstack_json(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
    user: Dict[str, Any],
    hook_type: int = 1,
    style_type: int = 1,
) -> Dict[str, Any]:
    """
    Build a Shotstack JSON payload.

    Parameters
    ----------
    listing     : dict with at least a "hook" key
    image_urls  : list of dicts, each with "storage_url" and "ai_label"
    user        : dict with "phone_no" and "line_address"
    hook_type   : 1 | 2 | 3  – selects the hook template (first 3 seconds)
    style_type  : 1 | 2 | 3  – selects the style template (body + CTA)
    """

    # --- Build hook (first ~3 seconds) ---
    hook_builders = {
        1: _build_hook_1,
        2: _build_hook_2,
        3: _build_hook_3,
    }
    build_hook = hook_builders.get(hook_type, _build_hook_1)
    hook_tracks, hook_image_clips, time_cursor, text_cursor = build_hook(listing, image_urls)

    # --- Build style (body scenes + CTA) ---
    style_builders = {
        1: _build_style_1,
        2: _build_style_2,
        3: _build_style_3,
    }
    build_style = style_builders.get(style_type, _build_style_1)
    style_tracks, style_image_clips = build_style(
        listing, image_urls, user, time_cursor, text_cursor
    )

    # --- Combine ---
    all_image_clips = hook_image_clips + style_image_clips
    tracks = hook_tracks + style_tracks
    tracks.append(_create_clip(all_image_clips))

    payload = {
        "timeline": {
            "fonts": [{"src": FONT_SRC}],
            "background": "#F8F8F8",
            "tracks": tracks,
        },
        "output": OUTPUT_CONFIG,
    }

    return payload


# ============================================================
#  HOOK TEMPLATES  (first ~3 seconds)
#  Each returns: (tracks, image_clips, time_cursor, text_cursor)
# ============================================================

def _build_hook_1(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
):
    """Hook Type 1 — Basic: text hook centered + last image as background."""
    tracks = []
    image_clips = []
    time_cursor = 0.0
    text_cursor = 0.0

    # Text
    tracks.append(_create_clip(_create_hook_text_clip(listing.get("hook", ""))))
    text_cursor += 3.2

    # Sound Effect
    tracks.append(_create_sfx_clip(_create_sfx_url("pop"), time_cursor, 3.2))

    # Image
    image_clips.append(_create_scene_clip(image_urls[-1]["storage_url"], time_cursor, 3))
    
    # Sound Effect
    tracks.append(_create_sfx_clip(_create_sfx_url("woosh"), time_cursor, 3))   

    time_cursor += 3

    return tracks, image_clips, time_cursor, text_cursor


def _build_hook_2(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
):
    """Hook Type 2 — TODO: Customize this template."""
    tracks = []
    image_clips = []
    time_cursor = 0.0
    text_cursor = 0.0

    # Text
    tracks.append(_create_clip(_create_hook_text_clip(listing.get("hook", ""))))
    text_cursor += 3.2

    # Image
    image_clips.append(_create_scene_clip(image_urls[-1]["storage_url"], time_cursor, 3))
    time_cursor += 3

    return tracks, image_clips, time_cursor, text_cursor


def _build_hook_3(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
):
    """Hook Type 3 — TODO: Customize this template."""
    tracks = []
    image_clips = []
    time_cursor = 0.0
    text_cursor = 0.0

    # Text
    tracks.append(_create_clip(_create_hook_text_clip(listing.get("hook", ""))))
    text_cursor += 3.2

    # Image
    image_clips.append(_create_scene_clip(image_urls[-1]["storage_url"], time_cursor, 3))
    time_cursor += 3

    return tracks, image_clips, time_cursor, text_cursor


# ============================================================
#  STYLE TEMPLATES  (body scenes + CTA)
#  Each returns: (tracks, image_clips)
# ============================================================

def _build_style_1(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
    user: Dict[str, Any],
    time_cursor: float,
    text_cursor: float,
):
    """Style Type 1 — Basic: label per image, then CTA card."""
    tracks = []
    image_clips = []

    for item in image_urls:
        # Label text
        tracks.append(
            _create_clip(_create_label_text_clip(item.get("ai_label", ""), text_cursor, 3))
        )

        # Sound Effect
        tracks.append(_create_sfx_clip(_create_sfx_url("pop"), time_cursor, 3))
        
        text_cursor += 3
        # Scene image
        image_clips.append(
            _create_scene_clip(item.get("storage_url", ""), time_cursor, 3)
        )

        # Sound Effect
        tracks.append(_create_sfx_clip(_create_sfx_url("woosh"), time_cursor, 3))

        time_cursor += 3

    # CTA
    image_clips.append(_create_scene_clip(image_urls[0]["storage_url"], time_cursor, 3.2))
   
     # Sound Effect
    tracks.append(_create_sfx_clip(_create_sfx_url("woosh"), time_cursor, 3.2))

    tracks.append(
        _create_clip(
            _create_cta_text_clip(
                user.get("phone_no", ""),
                user.get("line_address", ""),
                text_cursor,
                3,
            )
        )
    )
    # Sound Effect
    tracks.append(_create_sfx_clip(_create_sfx_url("ding"), time_cursor, 3))

    return tracks, image_clips


def _build_style_2(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
    user: Dict[str, Any],
    time_cursor: float,
    text_cursor: float,
):
    """Style Type 2 — TODO: Customize this template."""
    tracks = []
    image_clips = []

    for item in image_urls:
        # Label text
        tracks.append(
            _create_clip(_create_label_text_clip(item.get("ai_label", ""), text_cursor, 3))
        )
        text_cursor += 3
        # Scene image
        image_clips.append(
            _create_scene_clip(item.get("storage_url", ""), time_cursor, 3)
        )
        time_cursor += 3

    # CTA
    image_clips.append(_create_scene_clip(image_urls[0]["storage_url"], time_cursor, 3.2))
    tracks.append(
        _create_clip(
            _create_cta_text_clip(
                user.get("phone_no", ""),
                user.get("line_address", ""),
                text_cursor,
                3,
            )
        )
    )

    return tracks, image_clips


def _build_style_3(
    listing: Dict[str, Any],
    image_urls: List[Dict[str, Any]],
    user: Dict[str, Any],
    time_cursor: float,
    text_cursor: float,
):
    """Style Type 3 — TODO: Customize this template."""
    tracks = []
    image_clips = []

    for item in image_urls:
        # Label text
        tracks.append(
            _create_clip(_create_label_text_clip(item.get("ai_label", ""), text_cursor, 3))
        )
        text_cursor += 3
        # Scene image
        image_clips.append(
            _create_scene_clip(item.get("storage_url", ""), time_cursor, 3)
        )
        time_cursor += 3

    # CTA
    image_clips.append(_create_scene_clip(image_urls[0]["storage_url"], time_cursor, 3.2))
    tracks.append(
        _create_clip(
            _create_cta_text_clip(
                user.get("phone_no", ""),
                user.get("line_address", ""),
                text_cursor,
                3,
            )
        )
    )

    return tracks, image_clips
