import logging
from openai import AsyncOpenAI
from app.core.config import settings

logger = logging.getLogger(__name__)

async def analyze_room_image(base64_image: str) -> str:
    """Analyze a base64 encoded image and return a short Thai label (e.g. ห้องนอน, ห้องน้ำ)."""
    if not settings.OPENAI_API_KEY:
        logger.warning("OPENAI_API_KEY not set. Cannot run vision API.")
        return "ไม่ทราบ"
        
    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "ภาพนี้คือส่วนไหนของห้อง/บ้าน? ตอบสั้นๆ เป็นภาษาไทย 1 คำหรือวลีสั้นๆ เช่น ห้องนอน, ห้องน้ำ, ห้องนั่งเล่น, ห้องครัว, ระเบียง, สระว่ายน้ำ, ฟิตเนส, ภายนอกอาคาร, วิว, หรือ อื่นๆ"},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=20
        )
        label = response.choices[0].message.content.strip()
        return label
    except Exception as exc:
        logger.error("Vision API failed: %s", exc)
        return "ไม่ทราบ"
