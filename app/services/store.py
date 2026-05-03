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

# คอลัมน์ที่มีจริงในตาราง listings (verified against Supabase schema cache)
_VALID_LISTING_COLUMNS = {
    "id", "user_id", "condo_name", "area", "price", "room_size",
    "floor_info", "listing_type",
    "near_bts", "meter_bts", "near_mrt", "meter_mrt",
    "near_arl", "meter_arl",
    "contact_phone", "contact_line", "contact_info",
    "facilities", "highlights", "pet", "pet_friendly",
    "learning", "meter_learning",
    "storyboard_json", "shotstack_payload",
    "hook", "selected_hooks", "media_files", "current_trend",
}

# Mapping: Perplexity field name → DB column name (or _skip to drop)
_LISTING_FIELD_MAP = {
    "new": "_skip",       # ไม่มี column นี้ใน DB
    "status": "_skip",    # field นี้จาก Perplexity ไม่ใช่ listing status
}


async def save_listing(listing_id: str, data: dict[str, Any]) -> None:
    """Save listing data to Supabase."""
    if not supabase:
        logger.error("Supabase client is not initialized.")
        raise ValueError("Database configuration missing: SUPABASE_URL or SUPABASE_KEY is not set.")

    try:
        # Check if row exists
        existing = await get_listing(listing_id)
        
        # Remap field names and filter to valid columns only
        mapped = {}
        for k, v in data.items():
            col = _LISTING_FIELD_MAP.get(k, k)  # map if alias exists
            if col in _VALID_LISTING_COLUMNS:
                mapped[col] = v

        payload = {"id": listing_id, **mapped}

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




# คอลัมน์ที่มีจริงในตาราง users — ห้ามส่ง field อื่นไป Supabase เด็ดขาด
_VALID_USER_DB_COLUMNS = {"status", "current_state", "last_context", "display_name", "credit_balance", "line_address", "phone_no"}

async def save_user_state(user_id: str, state_data: dict[str, Any]) -> None:
    """Save or update LINE user conversation state.
    
    Only persists columns that exist in the users table schema.
    Transient session fields (current_listing_id, images_count, hooks, etc.)
    are handled by _memory_state in the webhook layer.
    """
    if not supabase:
        logger.error("Supabase client is not initialized.")
        return

    try:
        # กรองเฉพาะ field ที่มีจริงใน DB schema เพื่อป้องกัน Supabase error
        db_payload = {k: v for k, v in state_data.items() if k in _VALID_USER_DB_COLUMNS}
        if not db_payload:
            return  # ไม่มีอะไรต้อง persist ลง DB

        existing = await get_user_state(user_id)
        full_payload = {"user_id": user_id, **db_payload}

        if existing:
            supabase.table("users").update(full_payload).eq("user_id", user_id).execute()
        else:
            supabase.table("users").insert(full_payload).execute()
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

async def save_image_record(listing_id: str, storage_url: str, ai_label: str, sequence: int, local_path: str = "") -> str | None:
    """Save an analyzed image record to the images table."""
    if not supabase: return None
    try:
        payload = {
            "listing_id": listing_id,
            "storage_url": storage_url,
            "ai_label": ai_label,
            "sequence": sequence,
            "local_path": local_path,
        }
        response = supabase.table("images").insert(payload).execute()
        return response.data[0]["id"] if response.data else None
    except Exception as exc:
        logger.error("Failed to save image record: %s", exc)
        return None

async def get_listing_images(listing_id: str) -> list[dict[str, str]]:
    if not supabase: return []
    try:
        res = supabase.table("images").select("storage_url, ai_label, local_path").eq("listing_id", listing_id).order("sequence").execute()
        return [{"storage_url": r["storage_url"], "ai_label": r.get("ai_label", ""), "local_path": r.get("local_path", "")} for r in res.data] if res.data else []
    except Exception as exc:
        logger.error("Failed to get images: %s", exc)
        return []


async def update_image_labels(listing_id: str, labels: list[str], best_index: int) -> None:
    """Batch update ai_label for all images of a listing, and mark the best image."""
    if not supabase: return
    try:
        res = supabase.table("images").select("id, sequence").eq("listing_id", listing_id).order("sequence").execute()
        if not res.data:
            return
        for i, row in enumerate(res.data):
            label = labels[i] if i < len(labels) else "ไม่ทราบ"
            is_best = (i == best_index)
            supabase.table("images").update({
                "ai_label": label,
                "is_best": is_best,
            }).eq("id", row["id"]).execute()
        logger.info("Updated %d image labels for listing %s (best=%d)", len(res.data), listing_id, best_index)
    except Exception as exc:
        logger.error("Failed to update image labels: %s", exc)


async def save_user_contact(user_id: str, phone_no: str, line_address: str = "") -> None:
    """Save contact info (phone number and LINE ID) to the users table."""
    if not supabase:
        return
    try:
        payload: dict = {"phone_no": phone_no}
        if line_address:
            payload["line_address"] = line_address
        supabase.table("users").update(payload).eq("user_id", user_id).execute()
        logger.info("Saved contact info for user %s: phone=%s, line=%s", user_id, phone_no, line_address)
    except Exception as exc:
        logger.error("Failed to save user contact: %s", exc)

async def get_condo_cache(condo_name: str) -> dict[str, Any] | None:
    """Retrieve condo cache by name."""
    if not supabase:
        return None
    try:
        response = supabase.table("condo_cache").select("*").eq("condo_name", condo_name).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as exc:
        logger.error("Failed to get condo cache: %s", exc)
        return None

async def save_condo_cache(condo_name: str, location_data: dict, pet_friendly: bool | None = None) -> None:
    """Save or update condo cache."""
    if not supabase:
        return
    try:
        payload = {
            "condo_name": condo_name,
            "location_data": location_data,
        }
        if pet_friendly is not None:
            payload["pet_friendly"] = pet_friendly
            
        existing = await get_condo_cache(condo_name)
        if existing:
            supabase.table("condo_cache").update(payload).eq("condo_name", condo_name).execute()
        else:
            supabase.table("condo_cache").insert(payload).execute()
    except Exception as exc:
        logger.error("Failed to save condo cache: %s", exc)
