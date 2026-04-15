"""
Vision AI service — analyzes property images using OpenAI Vision API.
Supports both single-image and batch (grid composite) analysis.
"""

import logging
import io
import base64
from typing import Any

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


# ============================================================
#  BATCH ANALYSIS — รวมรูปเป็น grid แล้ววิเคราะห์ครั้งเดียว
# ============================================================

def _create_image_grid(image_paths: list[str]) -> str:
    """
    รวมรูปหลายรูปเป็น grid เดียว แล้ว return เป็น base64 string.

    Layout:
    - 1 รูป: ใช้เลย
    - 2 รูป: 2 columns x 1 row
    - 3-4 รูป: 2 columns x 2 rows
    - 5 รูป: 3 columns x 2 rows
    """
    from PIL import Image

    images = []
    for path in image_paths:
        try:
            img = Image.open(path)
            img = img.convert("RGB")
            images.append(img)
        except Exception as e:
            logger.warning("Cannot open image %s: %s", path, e)

    if not images:
        raise ValueError("No valid images to create grid")

    n = len(images)

    if n == 1:
        cols, rows = 1, 1
    elif n == 2:
        cols, rows = 2, 1
    elif n <= 4:
        cols, rows = 2, 2
    else:
        cols, rows = 3, 2

    # resize ทุกรูปให้ขนาดเท่ากัน (ประหยัด token + สวย)
    cell_w, cell_h = 400, 400
    for i, img in enumerate(images):
        images[i] = img.resize((cell_w, cell_h), Image.LANCZOS)

    # สร้าง canvas
    grid_w = cols * cell_w
    grid_h = rows * cell_h
    grid = Image.new("RGB", (grid_w, grid_h), color=(240, 240, 240))

    for idx, img in enumerate(images):
        col = idx % cols
        row = idx // cols
        grid.paste(img, (col * cell_w, row * cell_h))

    # เพิ่มหมายเลขลงบนรูป
    try:
        from PIL import ImageDraw, ImageFont
        draw = ImageDraw.Draw(grid)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 36)
        except Exception:
            font = ImageFont.load_default()

        for idx in range(n):
            col = idx % cols
            row = idx // cols
            x = col * cell_w + 10
            y = row * cell_h + 10
            label = str(idx + 1)
            # วาดพื้นหลังสี่เหลี่ยมดำ
            draw.rectangle([(x, y), (x + 40, y + 40)], fill="black")
            draw.text((x + 8, y + 2), label, fill="white", font=font)
    except Exception as e:
        logger.warning("Could not draw numbers on grid: %s", e)

    # convert to base64
    buf = io.BytesIO()
    grid.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


async def batch_analyze_images(image_paths: list[str]) -> dict[str, Any]:
    """
    รวมรูปทั้งหมดเป็น grid เดียว แล้วเรียก Vision API ครั้งเดียว.

    Returns
    -------
    {
        "labels": ["ห้องนอน", "ห้องน้ำ", ...],   # label ตาม sequence
        "best_index": 0                             # index ของรูปที่สวยที่สุด (0-based)
    }
    """
    n = len(image_paths)

    if not settings.OPENAI_API_KEY:
        logger.warning("OPENAI_API_KEY not set.")
        return {"labels": ["ไม่ทราบ"] * n, "best_index": 0}

    try:
        grid_b64 = _create_image_grid(image_paths)
    except Exception as e:
        logger.error("Failed to create image grid: %s", e)
        return {"labels": ["ไม่ทราบ"] * n, "best_index": 0}

    prompt = (
        f"ภาพนี้เป็น grid ที่มีรูปภาพ {n} รูป หมายเลข 1-{n} (เรียงซ้ายไปขวา บนลงล่าง)\n\n"
        "ทำ 2 อย่าง:\n"
        "1. สำหรับแต่ละรูป (1 ถึง " + str(n) + ") บอกว่าเป็นส่วนไหนของห้อง/บ้าน ตอบสั้นๆ ภาษาไทย "
        "(เช่น ห้องนอน, ห้องน้ำ, ห้องนั่งเล่น, ห้องครัว, ระเบียง, สระว่ายน้ำ, ฟิตเนส, วิว, ภายนอก)\n"
        "2. เลือกรูปที่สวยที่สุด ดูจากองค์ประกอบ แสง และความน่าสนใจ\n\n"
        "ตอบเป็น JSON เท่านั้น ห้ามมี text อื่น:\n"
        "{\n"
        '  "labels": ["label1", "label2", ...],\n'
        '  "best": หมายเลขรูปที่สวยที่สุด (1-' + str(n) + ')\n'
        "}"
    )

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{grid_b64}"
                            }
                        }
                    ]
                }
            ],
            max_tokens=200,
        )

        raw = response.choices[0].message.content.strip()
        logger.info("Batch vision response: %s", raw)

        # parse JSON
        import json, re
        # ลอง parse JSON ตรงๆ ก่อน
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            # ลองหา { ... }
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                data = json.loads(m.group(0))
            else:
                raise ValueError(f"Cannot parse vision JSON: {raw}")

        labels = data.get("labels", ["ไม่ทราบ"] * n)
        best = data.get("best", 1)

        # pad labels ถ้าได้มาไม่ครบ
        while len(labels) < n:
            labels.append("ไม่ทราบ")

        return {
            "labels": labels[:n],
            "best_index": max(0, min(int(best) - 1, n - 1)),  # convert 1-based to 0-based
        }

    except Exception as exc:
        logger.error("Batch vision API failed: %s", exc)
        return {"labels": ["ไม่ทราบ"] * n, "best_index": 0}
