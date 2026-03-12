"""
File-based persistent store for analysis results.
Stores each analysis as a JSON file in the data directory.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Directory for analysis data files
DATA_DIR = Path("data/analyses")
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _filepath(analysis_id: str) -> Path:
    """Get the file path for an analysis."""
    # Sanitize ID to prevent directory traversal
    safe_id = analysis_id.replace("/", "_").replace("..", "_")
    return DATA_DIR / f"{safe_id}.json"


async def save_analysis(analysis_id: str, data: dict[str, Any]) -> None:
    """Save analysis result to a JSON file."""
    filepath = _filepath(analysis_id)
    filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Saved analysis: %s → %s", analysis_id, filepath)


async def get_analysis(analysis_id: str) -> dict[str, Any] | None:
    """Retrieve analysis result by ID. Returns None if not found."""
    filepath = _filepath(analysis_id)
    if not filepath.exists():
        return None
    return json.loads(filepath.read_text(encoding="utf-8"))


async def update_analysis(analysis_id: str, updates: dict[str, Any]) -> None:
    """Update specific fields of an existing analysis."""
    data = await get_analysis(analysis_id)
    if data is None:
        logger.warning("Cannot update non-existent analysis: %s", analysis_id)
        return
    data.update(updates)
    await save_analysis(analysis_id, data)
