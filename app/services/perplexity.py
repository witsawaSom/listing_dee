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
_BRACE_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from the model's response text."""
    # try fenced code block first
    m = _JSON_BLOCK_RE.search(text)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass

    # try outermost { ... } via regex (handles trailing text after closing brace)
    m2 = _BRACE_RE.search(text)
    if m2:
        try:
            return json.loads(m2.group(0))
        except json.JSONDecodeError:
            pass

    # last resort: naive slice from first { to last }
    start = text.find("{")
    end = text.rfind("}") + 1
    if start != -1 and end > start:
        return json.loads(text[start:end])

    raise ValueError("No JSON object found in Perplexity response")


async def _call_perplexity(system_prompt: str, user_prompt: str, retries: int = 2) -> dict:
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

    last_err = None
    for attempt in range(retries + 1):
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(PERPLEXITY_API_URL, json=payload, headers=headers)
            response.raise_for_status()

        data = response.json()
        raw_text = data["choices"][0]["message"]["content"]
        logger.info("Perplexity response length: %d chars (attempt %d)", len(raw_text), attempt + 1)

        try:
            return _extract_json(raw_text)
        except (json.JSONDecodeError, ValueError) as e:
            last_err = e
            logger.warning("JSON parse failed on attempt %d: %s", attempt + 1, e)

    raise ValueError(f"Failed to parse Perplexity JSON after {retries + 1} attempts: {last_err}")


# ---- public API -------------------------------------------------------------

def _build_parse_listing_prompt(user_text: str) -> str:
    return (
        f"""
            User Input Context: "{user_text}"
            Task:
            1. Extract exactly the following fields from the user input into a flat JSON format. If a field is missing, set it to null.
            2. Analyze the input to extract official Project Name and Area.
            3. Research specific project details including pet policy, transportation, and nearby landmarks.
            4. Generate 4 Marketing Hooks based on the found data. Ensure headlines are under 10 words in Thai.
            Return EXACTLY this JSON structure without markdown formatting:
            {{
                    "condo_name": "string",
                    "status": "string",
                    "area": "string",
                    "room_size": "string",
                    "floor_info": "string",
                    "listing_type": "string (ขาย/เช่า)",
                    "near_bts": "string",
                    "meter_bts": int,
                    "near_mrt": "string",
                    "meter_mrt": int,
                    "near_arl": "string",
                    "meter_arl": int,
                    "price": int,
                    "pet": boolean,
                    "learning": "string",
                    "meter_learning": int,
                    "new": boolean (true=มือหนึ่ง, false=มือสอง, null=ไม่มีข้อมูล)
            }}
        """
    )

async def parse_listing_text(user_text: str) -> dict:
    """Parse raw listing text into exactly 18 structure fields via Perplexity."""
    system_prompt = (
        """
        You are a Thai Real Estate Data Extractor.
        Your goal is to parse messy user input into the strict JSON schema provided. 
        Do not include any extra text or conversational fillers. ONLY output JSON.
        """
    )
    return await _call_perplexity(system_prompt, _build_parse_listing_prompt(user_text))


# ---------------------------------------------------------------------------
# Research mode: ค้นหาข้อมูลโครงการจากชื่อจริง (ไม่ใช่แค่ parse text)
# ---------------------------------------------------------------------------

def _build_research_prompt(project_name: str) -> str:
    """สร้าง prompt ให้ Perplexity ค้นหาข้อมูลโครงการจากชื่อในอินเทอร์เน็ต"""
    return (
        f"""
        Project Name: "{project_name}"

        Task: Research this Thai real estate project from the internet and return verified data.
        - Find the official project name, area/district, and location details
        - Look up BTS / MRT / Airport Rail Link proximity (prefer BTS line first)
        - Find price range (ราคาเริ่มต้น or typical price, as integer THB)
        - Find room size range (e.g. "30-65 ตร.ม.")
        - Check pet policy (true=อนุญาต, false=ไม่อนุญาต, null=ไม่ทราบ)
        - Find the closest school or university and distance
        - If data is not available from internet, return null for that field

        Return EXACTLY this flat JSON structure without markdown or extra text:
        {{
            "condo_name": "official project name in Thai or English",
            "area": "general zone or district in Thai e.g. สุขุมวิท, ลาดพร้าว",
            "listing_type": null,
            "price": starting price as integer (THB) or null,
            "room_size": "e.g. 30-65 ตร.ม." or null,
            "floor_info": null,
            "status": null,
            "near_bts": "closest BTS station name Thai" or null,
            "meter_bts": distance in meters as integer or null,
            "near_mrt": "closest MRT station name Thai" or null,
            "meter_mrt": distance in meters as integer or null,
            "near_arl": "closest Airport Rail Link station Thai" or null,
            "meter_arl": distance in meters as integer or null,
            "pet": true/false/null,
            "learning": "closest school or university name Thai" or null,
            "meter_learning": distance in meters as integer or null,
            "new": null
        }}
        """
    )


async def research_listing_by_name(project_name: str) -> dict:
    """ค้นหาข้อมูลโครงการอสังหาฯ จากชื่อโครงการผ่าน Perplexity (research mode)."""
    system_prompt = (
        "You are a Thai Real Estate Researcher with access to the internet. "
        "Research the given project name and return accurate data from real sources. "
        "ONLY output valid JSON. Do NOT include markdown, commentary, or extra text."
    )
    return await _call_perplexity(system_prompt, _build_research_prompt(project_name))

