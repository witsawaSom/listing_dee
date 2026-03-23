"""
Storyboard generation service — calls OpenAI GPT to create a 32-second
video storyboard (8 scenes × 4 seconds) from listing data.
"""

from __future__ import annotations

import json
import logging
import re

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"

SYSTEM_PROMPT = (
    "You are a Real Estate Video Director. Your task is to transform property data "
    "and images into a structured 24-second video storyboard (6 scenes x 4 seconds).\n"
    "CRITICAL RULE: EVERY text string you generate MUST NOT exceed 15 characters in length (except for the 'cta' scene).\n"
    "Scene Logic:\n"
    '- Scene "hook": Break the selected hook into 3 punchy lines (max 15 chars each). '
    "Line 2 is ALWAYS the highlight (Color: yellow).\n"
    '- Scene "detail": Summarize Condo Name, Zone, or Price (max 15 chars).\n'
    '- Scene "image1-3": Generate a short label for each image (max 15 chars) '
    '(e.g., "หรูหรา", "กว้างขวาง").\n'
    '- Scene "cta": Use the EXACT formatted text from the template for contact info.\n'
    "Return ONLY a valid JSON object. Use Thai language for text."
)


def _build_user_prompt(
    selected_hook: dict,
    condo_name: str,
    location: str,
    price: str,
    room_size: str,
    image_urls: list[str],
    contact_phone: str = "",
    contact_line: str = "",
    contact_info: str = "",
) -> str:
    """Build the user prompt for storyboard generation."""

    # Pad image list to exactly 5 entries
    imgs = list(image_urls or [])
    while len(imgs) < 5:
        imgs.append(imgs[0] if imgs else "")

    hook_text = selected_hook.get("headline", "") if isinstance(selected_hook, dict) else str(selected_hook)

    if contact_info:
        contact_line_str = f"Contact Setup: Use exact string 'สนใจติดต่อ\\n{contact_info}' for cta\\n\n"
        cta_text = f"สนใจติดต่อ\\n{contact_info}"
    else:
        contact_line_str = f"Contact Setup: Use exact string 'สนใจติดต่อ\\nโทร : {contact_phone}\\nline : {contact_line}' for cta\\n\n"
        cta_text = f"สนใจติดต่อ\\nโทร : {contact_phone}\\nline : {contact_line}"

    return (
        "Input Data:\n"
        f'Selected Hook: "{hook_text}"\n'
        f"Condo Info: {condo_name} at {location}\n"
        f"Price: {price}\n"
        f"Room Size: {room_size}\n"
        f"Images (URLs): [{', '.join(imgs[:5])}]\n"
        f"{contact_line_str}"
        "Task: Generate the video storyboard JSON following the exact structure provided. "
        "Ensure colors for the hook scene are exactly [white, yellow, white]. "
        "For image scenes, create labels that sound professional and inviting.\n\n"
        "Required JSON Structure:\n"
        "{\n"
        '  "scene": [\n'
        '    {\n'
        '      "time": 4,\n'
        '      "name": "hook",\n'
        f'      "image": "{imgs[0]}",\n'
        '      "title": [\n'
        '        { "text": "Line 1 (Intro)", "color": "white" },\n'
        '        { "text": "Line 2 (Highlight)", "color": "yellow" },\n'
        '        { "text": "Line 3 (Price/Offer)", "color": "white" }\n'
        "      ]\n"
        "    },\n"
        '    {\n'
        '      "time": 4,\n'
        '      "name": "detail",\n'
        f'      "image": "{imgs[0]}",\n'
        '      "title": [\n'
        '        { "text": "ชื่อคอนโด + ราคา", "color": "white" }\n'
        "      ]\n"
        "    },\n"
    ) + "".join(
        '    {\n'
        '      "time": 4,\n'
        f'      "name": "image{i+1}",\n'
        f'      "image": "{imgs[i]}",\n'
        '      "title": [\n'
        f'        {{ "text": "คำอธิบายรูป {i+1}", "color": "white" }}\n'
        "      ]\n"
        "    },\n"
        for i in range(3)
    ) + (
        '    {\n'
        '      "time": 4,\n'
        '      "name": "cta",\n'
        f'      "image": "{imgs[0]}",\n'
        '      "title": [\n'
        f'        {{ "text": "{cta_text}", "color": "white" }}\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}"
    )


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*\n?(.*?)```", re.DOTALL)


def _extract_json(raw: str) -> dict:
    """Extract JSON from GPT response, handling code fences."""
    m = _JSON_BLOCK_RE.search(raw)
    text = m.group(1).strip() if m else raw.strip()
    return json.loads(text)


async def generate_storyboard(
    selected_hook: dict,
    condo_name: str,
    location: str,
    price: str,
    room_size: str,
    image_urls: list[str],
    contact_phone: str = "",
    contact_line: str = "",
    contact_info: str = "",
) -> dict:
    """Call OpenAI GPT to generate a video storyboard."""
    if not settings.OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY is not configured")

    user_prompt = _build_user_prompt(
        selected_hook=selected_hook,
        condo_name=condo_name,
        location=location,
        price=price,
        room_size=room_size,
        image_urls=image_urls,
        contact_phone=contact_phone,
        contact_line=contact_line,
        contact_info=contact_info,
    )

    payload = {
        "model": "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 2000,
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            OPENAI_CHAT_URL,
            json=payload,
            headers={
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
        )

        if resp.status_code != 200:
            logger.error("OpenAI API error %s: %s", resp.status_code, resp.text)
            raise RuntimeError(f"OpenAI API error: {resp.status_code}")

        data = resp.json()

    raw_content = data["choices"][0]["message"]["content"]
    logger.info("GPT storyboard raw response length: %d chars", len(raw_content))

    try:
        result = _extract_json(raw_content)
    except json.JSONDecodeError:
        logger.error("Failed to parse storyboard JSON: %s", raw_content[:500])
        raise ValueError("GPT returned invalid JSON for storyboard")

    return result
