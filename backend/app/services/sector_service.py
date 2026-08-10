import logging
from typing import List, Dict, Any
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_sector_rankings() -> List[Dict[str, Any]]:
    try:
        from sector_engine import get_sector_rankings as _get
        result = _get()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("get_sector_rankings failed: %s", e)
        return []


def get_sector_detail(sector: str) -> Dict[str, Any]:
    try:
        from sector_engine import get_sector_detail as _get
        return _get(sector) or {"sector": sector}
    except Exception as e:
        logger.error("get_sector_detail(%s) failed: %s", sector, e)
        return {"sector": sector}


def get_sector_leaders() -> List[Dict[str, Any]]:
    try:
        from sector_leaders import get_sector_leaders as _get
        result = _get()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("get_sector_leaders failed: %s", e)
        return []
