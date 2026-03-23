from typing import List, Optional
from pydantic import BaseModel

# ---- Request models ---------------------------------------------------------

class EnrichPropertyRequest(BaseModel):
    """Request body for POST /api/v1/enrich-property."""
    user_raw_input: str

# ---- Response models --------------------------------------------------------

class ExtractedData(BaseModel):
    condo_name: str
    area: str

class ProjectInfo(BaseModel):
    is_pet_friendly: bool
    room_size_range: str
    typical_units: List[str]

class TransportDetail(BaseModel):
    name: Optional[str] = None
    distance_meters: Optional[int] = None

class Transportation(BaseModel):
    bts: TransportDetail
    mrt: TransportDetail
    arl: TransportDetail

class PlaceDetail(BaseModel):
    name: str
    distance_km: float

class NearbyPlaces(BaseModel):
    education: Optional[PlaceDetail] = None
    shopping: Optional[PlaceDetail] = None

class EnrichPropertyResponse(BaseModel):
    """Response for POST /api/v1/enrich-property."""
    extracted_data: ExtractedData
    project_info: ProjectInfo
    transportation: Transportation
    nearby_places: NearbyPlaces
    key_selling_point: str
