"""
Supabase-based persistent store for analysis results.
Stores each analysis as a row in the Supabase 'analyses' table.
"""

from __future__ import annotations

import logging
from typing import Any

from supabase import Client, create_client

from app.core.config import settings

logger = logging.getLogger(__name__)

# Initialize Supabase client
supabase: Client | None = None
if settings.SUPABASE_URL and settings.SUPABASE_KEY:
    supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
else:
    logger.warning("Supabase URL or Key is missing. Storage will fail until configured.")


import json

async def save_analysis(analysis_id: str, data: dict[str, Any]) -> None:
    """Save analysis result to Supabase."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        raise ValueError("Database configuration missing: SUPABASE_URL or SUPABASE_KEY is not set.")

    try:
        # Check if row exists
        existing = await get_analysis(analysis_id)
        
        # Prepare the payload, merging ID into the data payload
        payload = {"id": analysis_id, **data}

        # Fix types for Supabase: if a dict is passed but column might be TEXT
        if "current_trend" in payload and isinstance(payload["current_trend"], dict):
            payload["current_trend"] = json.dumps(payload["current_trend"], ensure_ascii=False)
        
        if existing:
            # Update existing row
            supabase.table("analyses").update(payload).eq("id", analysis_id).execute()
            logger.info("Updated analysis in Supabase: %s", analysis_id)
        else:
            # Insert new row
            supabase.table("analyses").insert(payload).execute()
            logger.info("Saved new analysis to Supabase: %s", analysis_id)
    except Exception as exc:
        logger.error("Failed to save analysis to Supabase: %s", exc)
        raise RuntimeError(f"Failed to save to database: {exc}")


async def get_analysis(analysis_id: str) -> dict[str, Any] | None:
    """Retrieve analysis result by ID. Returns None if not found."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return None

    try:
        response = supabase.table("analyses").select("*").eq("id", analysis_id).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as exc:
        logger.error("Failed to get analysis from Supabase: %s", exc)
        return None


async def update_analysis(analysis_id: str, updates: dict[str, Any]) -> None:
    """Update specific fields of an existing analysis."""
    try:
        if supabase:
            supabase.table("analyses").update(updates).eq("id", analysis_id).execute()
            logger.info("Successfully updated analysis fields in Supabase: %s", updates.keys())
    except Exception as exc:
        logger.error("Failed to update analysis in Supabase: %s", exc)
        
    # Always try memory fallback
    from app.api.v1.endpoints.line_webhook import _memory_state
    if analysis_id in _memory_state:
        _memory_state[analysis_id].update(updates)

async def save_user_state(user_id: str, state_data: dict[str, Any]) -> None:
    """Save or update LINE user conversation state."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return

    try:
        existing = await get_user_state(user_id)
        payload = {"user_id": user_id, **state_data}
        
        if existing:
            supabase.table("line_user_states").update(payload).eq("user_id", user_id).execute()
        else:
            supabase.table("line_user_states").insert(payload).execute()
    except Exception as exc:
        logger.error("Failed to save user state to Supabase: %s", exc)

async def get_user_state(user_id: str) -> dict[str, Any] | None:
    """Retrieve user state by ID. Returns None if not found."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return None

    try:
        response = supabase.table("line_user_states").select("*").eq("user_id", user_id).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as exc:
        logger.error("Failed to get user state from Supabase: %s", exc)
        return None
