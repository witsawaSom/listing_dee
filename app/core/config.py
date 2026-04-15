from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""

    APP_NAME: str = "Listing Dee API"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = "API service for Listing Dee — property listing analysis and rendering."
    DEBUG: bool = True

    # Perplexity AI
    PERPLEXITY_API_KEY: str = ""

    # OpenAI (GPT-4o Vision)
    OPENAI_API_KEY: str = ""

    # Shotstack (Video Rendering)
    SHOTSTACK_API_KEY: str = ""

    # Supabase (Database)
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""

    # LINE Messaging API (เพิ่มทีหลัง)
    LINE_CHANNEL_ACCESS_TOKEN: str = ""
    LINE_CHANNEL_SECRET: str = ""

    # Google Maps Platform
    GOOGLE_MAPS_API_KEY: str = ""

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
