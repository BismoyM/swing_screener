from fastapi import APIRouter
from typing import List, Dict, Any
from app.core import path_helper  # noqa: F401
import logging

router = APIRouter(prefix="/intraday", tags=["intraday"])
logger = logging.getLogger(__name__)


def _get_intraday_data() -> Dict[str, Any]:
    try:
        from intraday_entry import get_intraday_signals
        signals = get_intraday_signals()
        return {"signals": signals if isinstance(signals, list) else [], "count": len(signals) if isinstance(signals, list) else 0}
    except Exception as e:
        logger.error("intraday data failed: %s", e)
        return {"signals": [], "count": 0}


@router.get("", response_model=Dict[str, Any])
async def intraday():
    return _get_intraday_data()
