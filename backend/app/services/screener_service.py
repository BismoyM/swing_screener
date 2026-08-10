import logging
from typing import List, Dict, Any
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_opportunities() -> List[Dict[str, Any]]:
    try:
        from opportunity_finder import find_opportunities
        result = find_opportunities()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("find_opportunities failed: %s", e)
        return []
