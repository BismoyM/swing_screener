from fastapi import APIRouter
from typing import Dict, Any
from app.core import path_helper  # noqa: F401
import logging

router = APIRouter(prefix="/intelligence", tags=["intelligence"])
logger = logging.getLogger(__name__)


def _get_intelligence() -> Dict[str, Any]:
    try:
        from tab_market_intel import get_market_intelligence
        return get_market_intelligence() or {}
    except Exception as e:
        logger.error("market intelligence failed: %s", e)
        return {}


@router.get("", response_model=Dict[str, Any])
async def market_intelligence():
    return _get_intelligence()
