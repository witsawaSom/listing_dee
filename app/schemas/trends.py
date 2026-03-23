from pydantic import BaseModel
from typing import List


class VisualTrend(BaseModel):
    style_name: str
    description: str
    shotstack_motion_suggestion: str


class HookLibrary(BaseModel):
    category: str
    thai_example: str
    psychological_trigger: str


class AudioTrends(BaseModel):
    vibe: str
    recommended_genres: List[str]


class TrendsResponse(BaseModel):
    """Response for GET /trends — structured TikTok trend data."""

    last_updated: str
    market_vibe: str
    visual_trends: List[VisualTrend]
    hook_library: List[HookLibrary]
    audio_trends: AudioTrends
    trending_hashtags: List[str]
