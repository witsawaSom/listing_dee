"""
Supabase-based persistent store for analysis results.
Stores each listing as a row in the Supabase 'listings' table.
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

async def save_listing(listing_id: str, data: dict[str, Any]) -> None:
    """Save listing data to Supabase."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        raise ValueError("Database configuration missing: SUPABASE_URL or SUPABASE_KEY is not set.")

    try:
        # Check if row exists
        existing = await get_listing(listing_id)
        
        # Prepare the payload, merging ID into the data payload
        payload = {"id": listing_id, **data}

        # Fix types for Supabase: if a dict is passed but column might be TEXT
        if "current_trend" in payload and isinstance(payload["current_trend"], dict):
            payload["current_trend"] = json.dumps(payload["current_trend"], ensure_ascii=False)
        
        if existing:
            # Update existing row
            supabase.table("listings").update(payload).eq("id", listing_id).execute()
            logger.info("Updated listing in Supabase: %s", listing_id)
        else:
            # Insert new row
            supabase.table("listings").insert(payload).execute()
            logger.info("Saved new listing to Supabase: %s", listing_id)
    except Exception as exc:
        logger.error("Failed to save listing to Supabase: %s", exc)
        raise RuntimeError(f"Failed to save to database: {exc}")


async def get_listing(listing_id: str) -> dict[str, Any] | None:
    """Retrieve listing by ID. Returns None if not found."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return None

    try:
        response = supabase.table("listings").select("*").eq("id", listing_id).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as exc:
        logger.error("Failed to get listing from Supabase: %s", exc)
        return None


async def update_listing(listing_id: str, updates: dict[str, Any]) -> None:
    """Update specific fields of an existing listing."""
    try:
        if supabase:
            supabase.table("listings").update(updates).eq("id", listing_id).execute()
            logger.info("Successfully updated listing fields in Supabase: %s", updates.keys())
    except Exception as exc:
        logger.error("Failed to update listing in Supabase: %s", exc)
        
    # Always try memory fallback
    from app.api.v1.endpoints.line_webhook import _memory_state
    if listing_id in _memory_state:
        _memory_state[listing_id].update(updates)

async def save_user_state(user_id: str, state_data: dict[str, Any]) -> None:
    """Save or update LINE user conversation state."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return

    try:
        existing = await get_user_state(user_id)
        payload = {"user_id": user_id, **state_data}
        
        if existing:
            supabase.table("users").update(payload).eq("user_id", user_id).execute()
        else:
            supabase.table("users").insert(payload).execute()
    except Exception as exc:
        logger.error("Failed to save user state to Supabase: %s", exc)

async def get_user_state(user_id: str) -> dict[str, Any] | None:
    """Retrieve user state by ID. Returns None if not found."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return None

    try:
        response = supabase.table("users").select("*").eq("user_id", user_id).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as exc:
        logger.error("Failed to get user state from Supabase: %s", exc)
        return None

async def get_package(package_id: int) -> dict[str, Any] | None:
    if not supabase: return None
    try:
        response = supabase.table("packages").select("*").eq("id", package_id).execute()
        return response.data[0] if response.data else None
    except Exception as exc:
        logger.error("Failed to get package: %s", exc)
        return None

async def create_transaction(user_id: str, package_id: int, amount_baht: float, credits_received: int, slip_url: str | None = None) -> dict[str, Any]:
    if not supabase: raise RuntimeError("Supabase client not initialized")
    
    try:
        # Insert transaction
        txn_payload = {
            "user_id": user_id,
            "package_id": package_id,
            "amount_baht": amount_baht,
            "credits_added": credits_received,
            "status": "success",
            "slip_url": slip_url
        }
        response = supabase.table("transactions").insert(txn_payload).execute()
        txn_id = response.data[0]["id"]
        
        # Add credits to user
        user = await get_user_state(user_id)
        current_credits = user.get("credit_balance", 0) if user else 0
        new_balance = current_credits + credits_received
        
        if user:
            supabase.table("users").update({"credit_balance": new_balance}).eq("user_id", user_id).execute()
        else:
            supabase.table("users").insert({"user_id": user_id, "credit_balance": new_balance}).execute()
            
        return {
            "transaction_id": txn_id,
            "status": "success",
            "credits_added": credits_received,
            "new_balance": new_balance
        }
    except Exception as exc:
        logger.error("Failed to create transaction: %s", exc)
        raise RuntimeError("Failed to process transaction")

async def deduct_credit(user_id: str, listing_id: str, amount: int = 10) -> bool:
    """Deduct credits from user and insert log. Returns True if enough balance."""
    if not supabase: return False
    
    try:
        user = await get_user_state(user_id)
        current_credits = user.get("credit_balance", 0) if user else 0
        
        if current_credits < amount:
            return False
            
        # Deduct
        new_balance = current_credits - amount
        supabase.table("users").update({"credit_balance": new_balance}).eq("user_id", user_id).execute()
        
        # Log usage
        log_payload = {
            "user_id": user_id,
            "listing_id": listing_id,
            "credits_spent": amount,
            "action_type": "render_video"
        }
        supabase.table("credits_usage_logs").insert(log_payload).execute()
        return True
    except Exception as exc:
        logger.error("Failed to deduct credit: %s", exc)
        return False

async def save_image_record(listing_id: str, storage_url: str, ai_label: str, sequence: int) -> str | None:
    """Save an analyzed image record to the images table."""
    if not supabase: return None
    try:
        payload = {
            "listing_id": listing_id,
            "storage_url": storage_url,
            "ai_label": ai_label,
            "sequence": sequence
        }
        response = supabase.table("images").insert(payload).execute()
        return response.data[0]["id"] if response.data else None
    except Exception as exc:
        logger.error("Failed to save image record: %s", exc)
        return None

async def get_listing_images(listing_id: str) -> list[dict[str, str]]:
    if not supabase: return []
    try:
        res = supabase.table("images").select("storage_url, ai_label").eq("listing_id", listing_id).order("sequence").execute()
        return [{"storage_url": r["storage_url"], "ai_label": r.get("ai_label", "")} for r in res.data] if res.data else []
    except Exception as exc:
        logger.error("Failed to get images: %s", exc)
        return []


