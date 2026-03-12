from pydantic import BaseModel


# ---- Request models ---------------------------------------------------------


class PropertyDetails(BaseModel):
    """Details about the property being analyzed."""

    location: str | None = None
    price_per_month: float | None = None
    highlights: str | None = None


class AnalyzePropertyRequest(BaseModel):
    """Request body for POST /analyze-property."""

    image_urls: list[str] = []
    property_details: PropertyDetails | None = None
    current_trend: dict | None = None


# ---- Response models --------------------------------------------------------


class StoryboardScene(BaseModel):
    """A single scene in the video storyboard."""

    scene: int
    visual: str
    script: str


class VideoPreview(BaseModel):
    """AI-generated video preview plan."""

    hook_line: str
    storyboard: list[StoryboardScene]
    mood_and_tone: str
    music_suggestion: str
    caption: str
    hashtags: list[str]


class AnalyzePropertyResponse(BaseModel):
    """Response for POST /analyze-property."""

    analysis_id: str
    video_preview: VideoPreview
