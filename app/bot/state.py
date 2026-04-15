from __future__ import annotations
"""
State management for LINE Bot conversations.

Handles in-memory session state, per-user locks, and
Supabase persistence. Memory state has priority over DB
for session-specific fields (current_listing_id, images_count, etc.)
"""

import asyncio
import logging
from typing import Any

from app.services import store

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory session state (lost on restart — DB is fallback)
# ---------------------------------------------------------------------------
_memory_state: dict[str, dict[str, Any]] = {}

# Per-user lock เพื่อไม่ให้ events ชนกันเวลาส่งรูปหลายรูปพร้อมกัน
_user_locks: dict[str, asyncio.Lock] = {}


def get_lock(user_id: str) -> asyncio.Lock:
    """Get or create a per-user asyncio lock."""
    if user_id not in _user_locks:
        _user_locks[user_id] = asyncio.Lock()
    return _user_locks[user_id]


async def get_state(user_id: str) -> dict:
    """Get user state by merging DB (persistent) + memory (session).

    In-memory state has priority because it contains session fields
    like current_listing_id, images_count, hooks, etc. that are NOT
    stored in the Supabase users table.

    If DB has a non-idle status but memory has no session data
    (e.g. after server restart), reset to idle to prevent stale state.
    """
    mem_state = _memory_state.get(user_id, {})

    # Get persistent fields from Supabase (phone_no, credit_balance, etc.)
    db_state = None
    try:
        db_state = await store.get_user_state(user_id)
    except Exception:
        pass

    if db_state is None:
        return mem_state

    # Guard: if DB has active status but memory has no session → stale state
    # This happens after server restart. Reset to idle.
    db_status = db_state.get("status", "idle")
    if db_status != "idle" and not mem_state.get("current_listing_id"):
        db_state["status"] = "idle"

    # Merge: DB as base, memory overrides (session data takes priority)
    merged = {**db_state, **mem_state}
    return merged


async def save_state(user_id: str, data: dict) -> None:
    """Save state to both memory and Supabase."""
    _memory_state[user_id] = data
    try:
        await store.save_user_state(user_id, data)
    except Exception:
        pass


def get_memory_state() -> dict[str, dict[str, Any]]:
    """Return reference to _memory_state (for debug endpoints)."""
    return _memory_state
