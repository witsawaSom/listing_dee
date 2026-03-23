import asyncio
import logging
from pathlib import Path

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException

from app.schemas.confirm_render import ConfirmRenderResponse, RenderRequest
from app.services import store
from app.services.shotstack import render_video, get_render_status

router = APIRouter()
logger = logging.getLogger(__name__)

# โฟลเดอร์เก็บวิดีโอที่ render เสร็จแล้ว
VIDEOS_DIR = Path("rendered_videos")
VIDEOS_DIR.mkdir(exist_ok=True)


async def _download_video(video_url: str, analysis_id: str) -> Path:
    """Download rendered video from Shotstack CDN to local folder."""
    filename = f"{analysis_id}.mp4"
    filepath = VIDEOS_DIR / filename

    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream("GET", video_url) as response:
            response.raise_for_status()
            with open(filepath, "wb") as f:
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    f.write(chunk)

    file_size_mb = filepath.stat().st_size / (1024 * 1024)
    logger.info("📥 Video downloaded: %s (%.1f MB)", filepath, file_size_mb)
    return filepath


async def render_in_background(analysis_data: dict, analysis_id: str) -> None:
    """
    Background task:
    1. Call Shotstack API to render video
    2. Poll for render completion
    3. Download video to local folder
    4. Update status in store
    """
    try:
        # Update status → rendering
        await store.update_analysis(analysis_id, {"render_status": "rendering"})

        # 1. Submit render to Shotstack
        render_result = await render_video(analysis_data)
        render_id = render_result.get("response", {}).get("id")

        if not render_id:
            logger.error("No render ID returned from Shotstack")
            await store.update_analysis(analysis_id, {"render_status": "failed"})
            return

        await store.update_analysis(analysis_id, {"render_id": render_id})
        logger.info("Shotstack render started — render_id: %s", render_id)

        # 2. Poll for completion (max 5 minutes)
        video_url = None
        for _ in range(30):  # 30 attempts * 10 seconds = 5 minutes
            await asyncio.sleep(10)
            status_data = await get_render_status(render_id)
            status = status_data.get("response", {}).get("status")

            if status == "done":
                video_url = status_data.get("response", {}).get("url")
                break
            elif status == "failed":
                logger.error("Shotstack render failed: %s", render_id)
                await store.update_analysis(analysis_id, {"render_status": "failed"})
                return

        # 3. Download video to local folder
        if video_url:
            filepath = await _download_video(video_url, analysis_id)
            await store.update_analysis(analysis_id, {
                "render_status": "done",
                "video_url": video_url,
                "video_path": str(filepath),
            })
            logger.info(
                "✅ Video render complete — analysis_id: %s, saved: %s",
                analysis_id,
                filepath,
            )
        else:
            await store.update_analysis(analysis_id, {"render_status": "timeout"})
            logger.error("❌ Video render timed out — analysis_id: %s", analysis_id)

    except Exception as exc:
        logger.error("render_in_background error: %s", exc)
        try:
            await store.update_analysis(analysis_id, {"render_status": "failed"})
        except Exception:
            pass


@router.post(
    "/confirm-render",
    response_model=ConfirmRenderResponse,
    summary="Confirm and start video rendering",
    description=(
        "ยืนยันการสร้างวิดีโอ — ระบบจะเริ่ม render ผ่าน Shotstack API ในเบื้องหลัง"
    ),
)
async def confirm_render(
    payload: RenderRequest,
    background_tasks: BackgroundTasks,
):
    # 1. ดึงข้อมูล analysis จาก store
    analysis_data = await store.get_analysis(payload.analysis_id)
    
    # Fallback to memory
    if not analysis_data:
        from app.api.v1.endpoints.line_webhook import _memory_state
        analysis_data = _memory_state.get(payload.analysis_id)

    if not analysis_data:
        raise HTTPException(
            status_code=404,
            detail=f"Analysis '{payload.analysis_id}' not found. "
            "Please call generate-storyboard first.",
        )

    # 2. ป้องกัน render ซ้ำ
    current_status = analysis_data.get("render_status")
    if current_status in ("processing", "rendering"):
        raise HTTPException(
            status_code=409,
            detail="Video is already being rendered. "
            "Use GET /api/v1/render-status/{analysis_id} to check progress.",
        )
    if current_status == "done":
        raise HTTPException(
            status_code=409,
            detail="Video has already been rendered. "
            f"File: {analysis_data.get('video_path', 'N/A')}",
        )

    # 3. เพิ่ม template info + mark as processing
    analysis_data["confirmed_template_id"] = payload.confirmed_template_id
    analysis_data["render_status"] = "processing"
    
    try:
        await store.save_analysis(payload.analysis_id, analysis_data)
    except Exception:
        from app.api.v1.endpoints.line_webhook import _memory_state
        _memory_state[payload.analysis_id] = analysis_data

    # 4. สั่งงานเบื้องหลัง (Shotstack render)
    background_tasks.add_task(
        render_in_background,
        analysis_data,
        payload.analysis_id,
    )

    # 5. ตอบกลับทันที
    return ConfirmRenderResponse(
        status="processing",
        message="เริ่มกระบวนการสร้างวิดีโอแล้ว รอประมาณ 15-30 นาที",
        estimated_time="15-30 minutes",
    )


@router.get(
    "/render-status/{analysis_id}",
    summary="Check video render status",
    description="เช็คสถานะการ render วิดีโอ โดยใช้ analysis_id ที่ได้จาก analyze-property",
)
async def render_status(analysis_id: str):
    data = await store.get_analysis(analysis_id)
    
    # Fallback to memory
    if not data:
        from app.api.v1.endpoints.line_webhook import _memory_state
        data = _memory_state.get(analysis_id)

    if not data:
        raise HTTPException(
            status_code=404,
            detail=f"Analysis '{analysis_id}' not found.",
        )

    return {
        "analysis_id": analysis_id,
        "render_status": data.get("render_status", "not_started"),
        "render_id": data.get("render_id"),
        "video_url": data.get("video_url"),
        "video_path": data.get("video_path"),
    }
