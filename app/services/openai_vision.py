"""
OpenAI GPT-4o Vision service — analyzes property images + details + trends
to generate a TikTok-style video preview plan.
"""

from __future__ import annotations

import json
import logging
import re

from openai import AsyncOpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---- prompt builder ---------------------------------------------------------

SYSTEM_PROMPT = """\
You are a professional TikTok Creative Strategist specializing in Thai Real Estate content.

Your job is to analyze property images and details, then create a compelling \
"Listing to Reel" video plan that will go viral on TikTok Thailand.

You MUST respond with a strictly valid JSON object only — no markdown fences, \
no explanation text before or after the JSON.

Required JSON Structure:
{
  "hook_line": "A catchy Thai hook line that stops scrolling (ประโยคหยุดนิ้ว)",
  "storyboard": [
    {
      "scene": 1,
      "visual": "What the viewer sees (in Thai)",
      "script": "Voiceover or text overlay script (in Thai)"
    }
  ],
  "mood_and_tone": "Overall aesthetic description",
  "music_suggestion": "Specific song or audio type recommendation",
  "caption": "TikTok caption with emoji (in Thai)",
  "hashtags": ["#hashtag1", "#hashtag2", "..."]
}

Guidelines:
- The hook_line MUST be in Thai and designed to stop scrolling within 1 second
- Storyboard should have 3-5 scenes
- Reference the current TikTok trends if provided
- Music suggestion should match trending audio in Thailand
- Hashtags should mix Thai and English, 4-7 tags
- Make the content feel authentic, not overly promotional
- Use the property's real strengths from the images and details
"""


def _build_user_content(
    image_urls: list[str],
    property_details: dict | None,
    current_trend: dict | None,
) -> list[dict]:
    """Build the multi-modal user message content array."""

    content: list[dict] = []

    # Text part with property info and trends
    text_parts = ["วิเคราะห์รูปภาพอสังหาริมทรัพย์ต่อไปนี้ แล้วสร้าง TikTok video plan:\n"]

    if property_details:
        text_parts.append(f"Property Details: {json.dumps(property_details, ensure_ascii=False)}\n")

    if current_trend:
        text_parts.append(
            f"Current TikTok Trends (ใช้อ้างอิงสำหรับ hook, เพลง, hashtag): "
            f"{json.dumps(current_trend, ensure_ascii=False)}\n"
        )

    content.append({"type": "text", "text": "\n".join(text_parts)})

    # Image parts
    for url in image_urls:
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": url, "detail": "auto"},
            }
        )

    return content


# ---- JSON extraction --------------------------------------------------------

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*\n?(.*?)```", re.DOTALL)


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from the model's response."""
    # try fenced code block first
    m = _JSON_BLOCK_RE.search(text)
    if m:
        return json.loads(m.group(1).strip())

    # try raw JSON
    start = text.find("{")
    end = text.rfind("}") + 1
    if start != -1 and end > start:
        return json.loads(text[start:end])

    raise ValueError("No JSON object found in GPT-4o response")


# ---- public API -------------------------------------------------------------


async def analyze_property_images(
    image_urls: list[str],
    property_details: dict | None = None,
    current_trend: dict | None = None,
) -> dict:
    """
    Call GPT-4o Vision to analyze property images and generate
    a TikTok video preview plan.
    """

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

    user_content = _build_user_content(image_urls, property_details, current_trend)

    try:
        response = await client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.7,
            max_tokens=2000,
        )

        raw_text = response.choices[0].message.content or ""
        logger.info("GPT-4o response length: %d chars", len(raw_text))

        return _extract_json(raw_text)

    finally:
        await client.close()
