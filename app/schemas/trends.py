from pydantic import BaseModel


class MarketTrend2026(BaseModel):
    """Market trend analysis for 2026."""

    editing_style: str
    audio_trending: str
    effective_hashtags: list[str]
    top_hooks: list[str]


class TrendingVideoExample(BaseModel):
    """A viral TikTok video case study."""

    video_url: str
    creator_name: str
    key_success_factor: str
    content_type: str


class TrendsResponse(BaseModel):
    """Response for GET /trends — structured TikTok trend data."""

    market_trend_2026: MarketTrend2026
    trending_video_examples: list[TrendingVideoExample]
