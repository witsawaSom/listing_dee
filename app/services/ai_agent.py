import base64
import json
import logging
from typing import List, Optional

import requests
from openai import AsyncOpenAI
from pydantic import BaseModel, Field
from tenacity import retry, wait_exponential, stop_after_attempt

from app.core.config import settings

logger = logging.getLogger(__name__)

# Initialize OpenAI Client
aclient = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

# ---------------------------------------------------------------------------
# Pydantic Models for Structured Output
# ---------------------------------------------------------------------------

class LocationData(BaseModel):
    condo_name: str = Field(description="Name of the condo")
    pet_friendly: bool = Field(description="Is the condo pet friendly?")
    facilities: List[str] = Field(description="List of facilities available")
    nearby_transport: List[str] = Field(description="Nearby BTS/MRT/ARL stations with distance")
    highlights: List[str] = Field(description="Key highlights of the location")

class HookOption(BaseModel):
    hook_text: str = Field(description="The short, catchy text for the video hook (max 10 words)")
    style_description: str = Field(description="Description of the video style and tone")
    visual_suggestion: str = Field(description="What should be shown visually during this hook")

class HookResponse(BaseModel):
    hooks: List[HookOption] = Field(description="List of exactly 5 hook options", min_length=5, max_length=5)

# ---------------------------------------------------------------------------
# Perplexity AI Integration
# ---------------------------------------------------------------------------

@retry(wait=wait_exponential(multiplier=1, min=4, max=10), stop=stop_after_attempt(3))
async def analyze_location_with_perplexity(condo_name: str) -> LocationData:
    """Query Perplexity AI to get location data and rules for a condo."""
    logger.info("Querying Perplexity for condo: %s", condo_name)
    
    url = "https://api.perplexity.ai/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.PERPLEXITY_API_KEY}",
        "Content-Type": "application/json"
    }
    
    prompt = f"""
    You are a real estate expert in Thailand. Provide detailed information about the condominium named '{condo_name}'.
    Answer in Thai language.
    Please format the response strictly as a JSON object with the following schema:
    {{
        "condo_name": "string",
        "pet_friendly": boolean,
        "facilities": ["string", "string"],
        "nearby_transport": ["string", "string"],
        "highlights": ["string", "string"]
    }}
    Do not include markdown blocks, just the JSON string.
    """
    
    payload = {
        "model": "sonar-pro",
        "messages": [
            {"role": "system", "content": "You are a precise JSON-generating assistant."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1
    }
    
    response = requests.post(url, json=payload, headers=headers, timeout=30)
    response.raise_for_status()
    
    data = response.json()
    content = data["choices"][0]["message"]["content"]
    
    # Clean up content if it contains markdown code blocks
    if content.startswith("```json"):
        content = content[7:-3]
    elif content.startswith("```"):
        content = content[3:-3]
        
    try:
        json_data = json.loads(content)
        return LocationData(**json_data)
    except Exception as e:
        logger.error("Failed to parse Perplexity JSON: %s. Content: %s", e, content)
        # Fallback to empty data
        return LocationData(
            condo_name=condo_name,
            pet_friendly=False,
            facilities=[],
            nearby_transport=[],
            highlights=[]
        )

# ---------------------------------------------------------------------------
# GPT-4o Vision + Creative Integration
# ---------------------------------------------------------------------------

@retry(wait=wait_exponential(multiplier=1, min=4, max=10), stop=stop_after_attempt(3))
async def generate_hooks_from_images(images_grid_bytes: bytes, condo_info: dict) -> List[dict]:
    """Analyze the image grid and generate 5 creative hooks using GPT-4o."""
    logger.info("Generating hooks with GPT-4o for condo: %s", condo_info.get("condo_name"))
    
    # Convert bytes to base64
    base64_image = base64.b64encode(images_grid_bytes).decode('utf-8')
    image_url = f"data:image/jpeg;base64,{base64_image}"
    
    prompt = f"""
    You are an expert short-form video creator (TikTok, Reels, Shorts) specializing in real estate.
    
    I have provided an image grid containing 4-6 photos of a condo room and its facilities.
    Condo Information:
    - Name: {condo_info.get('condo_name')}
    - Pet Friendly: {"Yes" if condo_info.get('pet_friendly') else "No"}
    - Highlights: {", ".join(condo_info.get('highlights', []))}
    - Transport: {", ".join(condo_info.get('nearby_transport', []))}
    
    Your task:
    1. Analyze the photos in the grid.
    2. Create exactly 5 catchy, engaging hooks in Thai (max 10 words each) for a short-form video.
    3. The hooks should highlight the best features visible in the photos or mentioned in the info.
    """
    
    try:
        # Use Pydantic structured output parsing with beta parse
        response = await aclient.beta.chat.completions.parse(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_url,
                                "detail": "high"
                            }
                        }
                    ]
                }
            ],
            response_format=HookResponse,
            temperature=0.7,
        )
        
        # Access the parsed pydantic model
        result = response.choices[0].message.parsed
        return [hook.model_dump() for hook in result.hooks]
        
    except Exception as e:
        logger.error("Failed to generate hooks with GPT-4o: %s", e)
        # Return fallback hooks if AI fails
        return [
            {"hook_text": f"พาชมห้องสวย {condo_info.get('condo_name')}", "style_description": "Modern and clean", "visual_suggestion": "Pan across the living room"},
            {"hook_text": "ห้องนี้ตกแต่งครบ หิ้วกระเป๋าเข้าอยู่ได้เลย", "style_description": "Cozy and welcoming", "visual_suggestion": "Show the bedroom and wardrobe"},
            {"hook_text": "วิวหลักล้านกลางใจเมือง", "style_description": "Cinematic", "visual_suggestion": "Show the balcony view"},
            {"hook_text": "ส่วนกลางจัดเต็ม ตอบโจทย์ทุกไลฟ์สไตล์", "style_description": "Energetic", "visual_suggestion": "Show pool or gym"},
            {"hook_text": "คอนโดทำเลทอง เดินทางสะดวกมาก", "style_description": "Fast-paced", "visual_suggestion": "Show nearby transport or street view"}
        ]
