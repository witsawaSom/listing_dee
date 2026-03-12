from pydantic import BaseModel


class RenderRequest(BaseModel):
    """Request body for POST /confirm-render."""

    analysis_id: str
    line_user_id: str | None = None  # เก็บไว้ใช้ตอนเพิ่ม LINE ทีหลัง
    confirmed_template_id: str | None = "template_modern_01"


class ConfirmRenderResponse(BaseModel):
    """Response for POST /confirm-render."""

    status: str
    message: str
    estimated_time: str
