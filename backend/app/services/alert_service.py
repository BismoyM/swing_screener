import logging
from typing import List, Dict, Any
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_intraday_alerts() -> List[Dict[str, Any]]:
    try:
        from intraday_alert import get_alerts
        result = get_alerts()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("get_intraday_alerts failed: %s", e)
        return []


def get_active_alerts() -> List[Dict[str, Any]]:
    try:
        from intraday_alert import get_active_alerts as _get
        result = _get()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("get_active_alerts failed: %s", e)
        return []
