"""
Google Maps service — Static Maps + Directions.

2 methods:
1. get_static_map(lat, lng)         → รูป map จาก location
2. get_route_map(origin, dest)      → รูป map พร้อม path เส้นทาง

ทุก method return bytes (PNG image) + สามารถ save เป็นไฟล์ได้
"""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass, field
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

STATIC_MAP_URL = "https://maps.googleapis.com/maps/api/staticmap"
DIRECTIONS_URL = "https://maps.googleapis.com/maps/api/directions/json"


DEFAULT_TIMEOUT = 30.0
MEDIA_DIR = "uploaded_media"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class LatLng:
    lat: float
    lng: float

    def __str__(self) -> str:
        return f"{self.lat},{self.lng}"


@dataclass
class MapImageResult:
    """ผลลัพธ์จากการดึงรูป map"""
    image_bytes: bytes
    file_path: Optional[str] = None    # local path ถ้า save แล้ว
    content_type: str = "image/png"


# ---------------------------------------------------------------------------
# Main Service Class
# ---------------------------------------------------------------------------

class GoogleMapsService:
    """Service สำหรับดึงรูปจาก Google Maps APIs"""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.GOOGLE_MAPS_API_KEY
        if not self.api_key:
            logger.warning("GOOGLE_MAPS_API_KEY is not set. Google Maps features will fail.")

    # -----------------------------------------------------------------------
    # 1. Static Map — ดึงรูป map จาก lat/lng
    # -----------------------------------------------------------------------

    async def get_static_map(
        self,
        location: LatLng,
        zoom: int = 16,
        size: str = "640x480",
        map_type: str = "roadmap",
        markers: bool = True,
        save: bool = True,
    ) -> MapImageResult:
        """
        ดึงรูป Static Map จาก location.

        Args:
            location: พิกัด lat/lng
            zoom:     ระดับ zoom (1-21, default 16)
            size:     ขนาดรูป "WxH" (default "640x480")
            map_type: roadmap | satellite | terrain | hybrid
            markers:  แสดง marker บน map
            save:     save ไฟล์ลง uploaded_media/

        Returns:
            MapImageResult พร้อม image bytes และ file_path (ถ้า save)
        """
        params = {
            "center": str(location),
            "zoom": zoom,
            "size": size,
            "maptype": map_type,
            "key": self.api_key,
        }

        if markers:
            params["markers"] = f"color:red|{location}"

        image_bytes = await self._fetch_image(STATIC_MAP_URL, params)
        file_path = self._save_image(image_bytes, "static_map") if save else None

        return MapImageResult(image_bytes=image_bytes, file_path=file_path)

    # -----------------------------------------------------------------------
    # 2. Route Map — ดึง path จาก Directions API แล้ววาดลง Static Map
    # -----------------------------------------------------------------------

    async def get_route_map(
        self,
        origin: LatLng,
        destination: LatLng,
        size: str = "640x480",
        map_type: str = "roadmap",
        path_color: str = "0x4285F4FF",
        path_weight: int = 5,
        mode: str = "driving",
        save: bool = True,
    ) -> MapImageResult:
        """
        สร้างรูป map พร้อมเส้นทาง (Directions → encoded polyline → Static Map).

        Args:
            origin:      จุดเริ่มต้น
            destination: จุดปลายทาง
            size:        ขนาดรูป "WxH"
            map_type:    roadmap | satellite | terrain | hybrid
            path_color:  สี path (hex RRGGBBAA)
            path_weight: ความหนาของเส้น path (pixels)
            mode:        driving | walking | bicycling | transit
            save:        save ไฟล์ลง uploaded_media/

        Returns:
            MapImageResult พร้อม image bytes และ file_path (ถ้า save)
        """
        # Step 1: ดึง encoded polyline จาก Directions API
        polyline = await self._get_directions_polyline(origin, destination, mode)

        # Step 2: ใช้ polyline วาดลง Static Map
        params = {
            "size": size,
            "maptype": map_type,
            "path": f"enc:{polyline}|color:{path_color}|weight:{path_weight}",
            "markers": f"color:green|label:A|{origin}",
            "key": self.api_key,
        }
        # เพิ่ม marker จุดปลายทาง (markers param ซ้ำได้ใน URL query)
        # httpx รองรับ list of tuples สำหรับ params ซ้ำ
        extra_params = [
            ("markers", f"color:red|label:B|{destination}"),
        ]

        image_bytes = await self._fetch_image(STATIC_MAP_URL, params, extra_params=extra_params)
        file_path = self._save_image(image_bytes, "route_map") if save else None

        return MapImageResult(image_bytes=image_bytes, file_path=file_path)

    async def _get_directions_polyline(self, origin: LatLng, destination: LatLng, mode: str = "driving") -> str:
        """เรียก Directions API เพื่อดึง encoded polyline ของ overview route."""
        params = {
            "origin": str(origin),
            "destination": str(destination),
            "mode": mode,
            "key": self.api_key,
        }

        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            resp = await client.get(DIRECTIONS_URL, params=params)
            resp.raise_for_status()

        data = resp.json()
        status = data.get("status")

        if status != "OK":
            error_msg = data.get("error_message", status)
            raise RuntimeError(f"Directions API error: {error_msg}")

        routes = data.get("routes", [])
        if not routes:
            raise RuntimeError("Directions API returned no routes")

        polyline = routes[0].get("overview_polyline", {}).get("points", "")
        if not polyline:
            raise RuntimeError("No polyline in Directions API response")

        logger.info("Directions polyline: %s chars", len(polyline))
        return polyline


    # -----------------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------------

    async def _fetch_image(
        self,
        url: str,
        params: dict,
        extra_params: list[tuple[str, str]] | None = None
    ) -> bytes:
        """Fetch image bytes จาก Google Maps API."""
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            # Build query string: dict params + extra tuple params (for duplicates)
            req_params = list(params.items())
            if extra_params:
                req_params.extend(extra_params)

            resp = await client.get(url, params=req_params)
            resp.raise_for_status()

        content_type = resp.headers.get("content-type", "")
        if "image" not in content_type:
            # API returned error as JSON/text instead of image
            raise RuntimeError(f"Google Maps API error: {resp.text[:200]}")

        logger.info("Fetched map image: %d bytes from %s", len(resp.content), url)
        return resp.content

    def _save_image(self, image_bytes: bytes, prefix: str = "map") -> str:
        """Save image bytes ลง uploaded_media/ directory."""
        os.makedirs(MEDIA_DIR, exist_ok=True)
        filename = f"{prefix}_{uuid.uuid4().hex[:8]}.png"
        file_path = os.path.join(MEDIA_DIR, filename)
        with open(file_path, "wb") as f:
            f.write(image_bytes)
        logger.info("Saved map image: %s (%d bytes)", file_path, len(image_bytes))
        return file_path


# ---------------------------------------------------------------------------
# Singleton instance (convenience)
# ---------------------------------------------------------------------------

google_maps = GoogleMapsService()
