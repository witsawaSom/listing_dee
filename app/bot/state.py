from __future__ import annotations
"""
State management for LINE Bot conversations.

Handles persistent state via Supabase.
"""

import asyncio
import logging
from typing import Any

from app.services import store

logger = logging.getLogger(__name__)

# Per-user lock เพื่อไม่ให้ events ชนกันเวลาส่งรูปหลายรูปพร้อมกัน
_user_locks: dict[str, asyncio.Lock] = {}

def get_lock(user_id: str) -> asyncio.Lock:
    """Get or create a per-user asyncio lock."""
    if user_id not in _user_locks:
        _user_locks[user_id] = asyncio.Lock()
    return _user_locks[user_id]

async def get_state(user_id: str) -> dict:
    """Get user state from DB (persistent)."""
    try:
        db_state = await store.get_user_state(user_id)
        if db_state is None:
            return {"current_state": "idle", "last_context": {}}
            
        # Ensure fallback defaults if null
        return {
            "current_state": db_state.get("current_state") or "idle",
            "last_context": db_state.get("last_context") or {}
        }
    except Exception as e:
        logger.error("Error getting state for %s: %s", user_id, e)
        return {"current_state": "idle", "last_context": {}}

async def save_state(user_id: str, data: dict) -> None:
    """Save state to Supabase."""
    try:
        await store.save_user_state(user_id, data)
    except Exception as e:
        logger.error("Error saving state for %s: %s", user_id, e)

def get_memory_state() -> dict[str, dict[str, Any]]:
    """Return empty dict for debug endpoints compatibility."""
    return {}
