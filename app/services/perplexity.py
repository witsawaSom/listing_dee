"""
Perplexity AI service — calls the Chat Completions API (OpenAI-compatible)
to fetch real-time TikTok trends and enrich property data.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone, timedelta

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Bangkok timezone
TH_TZ = timezone(timedelta(hours=7))

PERPLEXITY_API_URL = "https://api.perplexity.ai/chat/completions"


# ---- prompt templates -------------------------------------------------------


def _build_prompt() -> str:
    today = datetime.now(TH_TZ).strftime("%B %d, %Y")
    return (
        f"Date: {today}. Context: Extract the most current 'Listing to Reel' trends for the Thai property market (Condos and Houses).\n"
        "Instructions:\n"
        "- Identify 3 distinct Visual Styles currently viral (e.g., POV Walking, Fast-cut Aesthetic, Cinematic Drone-like panning).\n"
        "- List 5 high-converting Hook Categories with specific Thai examples (e.g., Budget-focused, FOMO-driven, Luxury-aspiring).\n"
        "- Identify Trending Audio Vibes and specific song genres popular for property content in Thailand right now.\n"
        "- List 5-7 Effective Hashtags that are currently boosting reach in the Thai real estate niche.\n\n"
        "Output Constraint: Return the results in the following JSON structure without any other text:\n"
        "{\n"
        '  "last_updated": "YYYY-MM-DD",\n'
        '  "market_vibe": "Summary of current buyer sentiment in Thailand",\n'
        '  "visual_trends": [\n'
        "    {\n"
        '      "style_name": "string",\n'
        '      "description": "string",\n'
        '      "shotstack_motion_suggestion": "string"\n'
        "    }\n"
        "  ],\n"
        '  "hook_library": [\n'
        "    {\n"
        '      "category": "string",\n'
        '      "thai_example": "string",\n'
        '      "psychological_trigger": "string"\n'
        "    }\n"
        "  ],\n"
        '  "audio_trends": {\n'
        '    "vibe": "string",\n'
        '    "recommended_genres": ["string"]\n'
        "  },\n"
        '  "trending_hashtags": ["string"]\n'
        "}"
    )

def _build_enrich_prompt(user_raw_input: str) -> str:
    today = datetime.now(TH_TZ).strftime("%B %d, %Y")
    return (
        f'User Input Context: "{user_raw_input}"\n'
        f"Date: {today}\n\n"
        "Task:\n"
        "1. Analyze the input to extract official Project Name and Area.\n"
        "2. Research specific project details including pet policy, transportation, and nearby landmarks.\n"
        '3. Generate 4 Marketing Hooks based on the found data. Ensure headlines are under 10 words in Thai.\n\n'
        "Return this exact JSON structure:\n"
        "{\n"
        '  "extracted_data": {\n'
        '    "condo_name": "string (Official Thai Name)",\n'
        '    "area": "string (General Zone)"\n'
        "  },\n"
        '  "project_info": {\n'
        '    "is_pet_friendly": boolean,\n'
        '    "room_size_range": "string",\n'
        '    "typical_units": ["string"]\n'
        "  },\n"
        '  "transportation": {\n'
        '    "bts": { "name": "string or null", "distance_meters": number or null },\n'
        '    "mrt": { "name": "string or null", "distance_meters": number or null },\n'
        '    "arl": { "name": "string or null", "distance_meters": number or null }\n'
        "  },\n"
        '  "nearby_places": {\n'
        '    "education": { "name": "string", "distance_km": number },\n'
        '    "shopping": { "name": "string", "distance_km": number }\n'
        "  },\n"
        '  "marketing_hooks": [\n'
        "    {\n"
        '      "category": "string (e.g., Pet Friendly, Near BTS, Near Uni, Price)",\n'
        '      "headline": "ข้อความพาดหัวสั้นๆ กระแทกใจ (e.g., ทาสเฮ! คอนโดเลี้ยงสัตว์ได้ติด MRT)",\n'
        '      "sub_headline": "ข้อความรองสั้นๆ (e.g., ผ่อนถูกกว่าเช่า เพียง X,XXX/ด.)"\n'
        "    }\n"
        "  ],\n"
        '  "key_selling_point": "สรุปจุดเด่นสั้นๆ ไม่เกิน 15 คำ"\n'
        "}"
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


async def _call_perplexity(system_prompt: str, user_prompt: str) -> dict:
    """Call the Perplexity Chat Completions API and return parsed JSON."""
    headers = {
        "Authorization": f"Bearer {settings.PERPLEXITY_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "sonar",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(PERPLEXITY_API_URL, json=payload, headers=headers)
        response.raise_for_status()

    data = response.json()
    raw_text = data["choices"][0]["message"]["content"]
    logger.info("Perplexity response length: %d chars", len(raw_text))

    return _extract_json(raw_text)


# ---- public API -------------------------------------------------------------


async def fetch_trends() -> dict:
    """Call Perplexity to get real-time TikTok trends for Thai real estate."""
    system_prompt = (
        "You are a Real-time Social Media Analyst specialized in Thai Real Estate "
        "trends on TikTok and Instagram Reels. Return ONLY valid JSON."
    )
    return await _call_perplexity(system_prompt, _build_prompt())


async def enrich_property(user_raw_input: str) -> dict:
    """Call Perplexity to enrich property data from user input."""
    system_prompt = (
        "You are a Thai Real Estate Marketing Expert & Data Scientist. "
        "Your goal is to parse messy user input, research property highlights, "
        'and generate 4 high-conversion marketing hooks for "Fast-cut Aesthetic" '
        "Reels (max 24 seconds). You must return ONLY a JSON object.\n\n"
        "Logic for Hooks:\n"
        "- Create punchy, short, and attention-grabbing Thai headlines.\n"
        "- Prioritize these categories: Pet Friendly, Near BTS/MRT, Near University, "
        "Lifestyle/Shopping, and Value for Money.\n"
        '- Use "Sarcastic yet helpful" or "Urgent" tones where appropriate.'
    )
    return await _call_perplexity(system_prompt, _build_enrich_prompt(user_raw_input))


def _build_parse_listing_prompt(user_text: str) -> str:
    return (
        f'User Input Context: "{user_text}"\n\n'
        "Task:\n"
        "Extract exactly the following fields from the user input into a flat JSON format.\n"
        "If a field is missing, set it to null.\n"
        "Return EXACTLY this JSON structure without markdown formatting:\n"
        "{\n"
        '  "condo_name": "string",\n'
        '  "status": "string",\n'
        '  "area": "string",\n'
        '  "room_size": "string",\n'
        '  "floor_info": "string",\n'
        '  "listing_type": "string",\n'
        '  "near_bts": "string",\n'
        '  "distance_bts": "string",\n'
        '  "near_mrt": "string",\n'
        '  "distance_mrt": "string",\n'
        '  "near_apl": "string",\n'
        '  "distance_apl": "string",\n'
        '  "price": "string",\n'
        '  "pet": boolean,\n'
        '  "learning": "string",\n'
        '  "distance_learning": "string"\n'
        "}"
    )

async def parse_listing_text(user_text: str) -> dict:
    """Parse raw listing text into exactly 18 structure fields via Perplexity."""
    system_prompt = (
        "You are a Thai Real Estate Data Extractor. "
        "Your goal is to parse messy user input into the strict JSON schema provided. "
        "Do not include any extra text or conversational fillers. ONLY output JSON."
    )
    return await _call_perplexity(system_prompt, _build_parse_listing_prompt(user_text))
