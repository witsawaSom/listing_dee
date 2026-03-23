from pydantic import BaseModel
from typing import Optional

# ---- Request models ---------------------------------------------------------

class ParseListingRequest(BaseModel):
    """Request body for POST /api/v1/parse-listing."""
    user_text: str
    user_id: Optional[str] = None

# ---- Response models --------------------------------------------------------

class ParseListingResponse(BaseModel):
    """Response for POST /api/v1/parse-listing."""
    id: str
    user_id: Optional[str] = None
    condo_name: Optional[str] = None
    status: Optional[str] = None
    area: Optional[str] = None
    room_size: Optional[str] = None
    floor_info: Optional[str] = None
    listing_type: Optional[str] = None
    near_bts: Optional[str] = None
    distance_bts: Optional[str] = None
    near_mrt: Optional[str] = None
    distance_mrt: Optional[str] = None
    near_apl: Optional[str] = None
    distance_apl: Optional[str] = None
    price: Optional[str] = None
    pet: Optional[bool] = None
    learning: Optional[str] = None
    distance_learning: Optional[str] = None
    hook: Optional[str] = None
