from fastapi import APIRouter
from typing import Dict, Any
from datetime import datetime, timezone
from app.core import path_helper  # noqa: F401
import logging
import sys
import platform

router = APIRouter(prefix="/system", tags=["system"])
logger = logging.getLogger(__name__)


def _get_system_info() -> Dict[str, Any]:
    try:
        from health_report import get_system_health
        return get_system_health() or {}
    except Exception as e:
        logger.error("system health failed: %s", e)
        return {}


@router.get("", response_model=Dict[str, Any])
async def system_status():
    info = _get_system_info()
    info.setdefault("python_version", sys.version)
    info.setdefault("platform", platform.system())
    info.setdefault("api_timestamp", datetime.now(timezone.utc).isoformat())
    return info
