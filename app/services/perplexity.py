"""
Perplexity AI service — calls the Agent API with web search
to fetch real-time TikTok trends for Thai real estate.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone, timedelta

from perplexity import AsyncPerplexity

from app.core.config import settings

logger = logging.getLogger(__name__)

# Bangkok timezone
TH_TZ = timezone(timedelta(hours=7))

# ---- prompt template --------------------------------------------------------


def _build_prompt() -> str:
    today = datetime.now(TH_TZ).strftime("%B %d, %Y")
    return (
        f"Context: Today is {today}.\n"
        "Task: Search and analyze the latest TikTok trends for the "
        '"Thai Real Estate" (Property for sale/rent in Thailand) '
        "during March 2026.\n\n"
        "Search Instructions:\n\n"
        "Look for high-engagement videos from top Thai real estate creators "
        "(e.g., Living Insider, Think of Living, Nestopa, or popular individual agents).\n\n"
        'Focus on "Listing to Reel" styles that are currently viral.\n\n'
        "Identify specific viral background music "
        "(Thai or trending global audio in Thailand).\n\n"
        "Analyze common editing techniques used "
        "(e.g., transitions, text overlays, POV).\n\n"
        "Output Constraint: Provide the result in a strictly valid JSON format only, "
        "with no conversational preamble or post-analysis text.\n\n"
        "Required JSON Structure:\n"
        "{\n"
        '  "market_trend_2026": {\n'
        '    "editing_style": "Detailed description of trending transitions and visuals in Thai",\n'
        '    "audio_trending": "Specific song names or types of audio popular for property reels",\n'
        '    "effective_hashtags": ["list", "of", "5-7", "hashtags"],\n'
        '    "top_hooks": ["Hook 1 (Thai)", "Hook 2 (Thai)", "Hook 3 (Thai)"]\n'
        "  },\n"
        '  "trending_video_examples": [\n'
        "    {\n"
        '      "video_url": "Verified TikTok URL",\n'
        '      "creator_name": "Name of the creator",\n'
        '      "key_success_factor": "Why this video is viral (in Thai)",\n'
        '      "content_type": "Specific category (e.g., Luxury, Budget, POV Tour)"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        'Verification: Ensure the "video_url" links are currently active '
        "and related to Thai Real Estate. Provide at least 3 examples."
    )


# ---- helpers ----------------------------------------------------------------

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*\n?(.*?)```", re.DOTALL)


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from the model's response text."""
    # try fenced code block first
    m = _JSON_BLOCK_RE.search(text)
    if m:
        return json.loads(m.group(1).strip())

    # try raw JSON
    start = text.find("{")
    end = text.rfind("}") + 1
    if start != -1 and end > start:
        return json.loads(text[start:end])

    raise ValueError("No JSON object found in Perplexity response")


# ---- public API -------------------------------------------------------------


async def fetch_trends() -> dict:
    """Call Perplexity Agent API with web search and return parsed JSON."""

    client = AsyncPerplexity(api_key=settings.PERPLEXITY_API_KEY)

    try:
        response = await client.responses.create(
            model="sonar-pro",
            input=_build_prompt(),
            tools=[{"type": "web_search"}],
            temperature=0.1,
        )

        raw_text = response.output_text
        logger.info("Perplexity response length: %d chars", len(raw_text))

        return _extract_json(raw_text)

    finally:
        await client.close()
