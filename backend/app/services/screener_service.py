import logging
import os
import sqlite3
from datetime import datetime
from typing import List, Dict, Any, Optional
from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)
SNAPSHOT_DB_PATH = os.path.expanduser("~/swing_screener_journal.db")


def _parse_scan_time(scan_time: Optional[str]) -> Optional[datetime]:
    if not scan_time:
        return None
    try:
        return datetime.fromisoformat(scan_time)
    except Exception:
        return None


def get_opportunities() -> List[Dict[str, Any]]:
    try:
        from opportunity_finder import get_top_opportunities_from_snapshot
        result = get_top_opportunities_from_snapshot()
        return result if isinstance(result, list) else []
    except Exception as e:
        logger.error("get_top_opportunities_from_snapshot failed: %s", e)
        return []


def get_snapshot_age() -> Dict[str, Any]:
    try:
        conn = sqlite3.connect(SNAPSHOT_DB_PATH)
        row = conn.execute("SELECT MAX(scan_time), COUNT(*) FROM scan_snapshots").fetchone()
        conn.close()
        scan_time = row[0] if row and row[0] else None
        symbol_count = int(row[1] or 0) if row else 0
        parsed = _parse_scan_time(scan_time)
        age_minutes = None
        if parsed is not None:
            age_minutes = max(0, int((datetime.now() - parsed).total_seconds() // 60))
        return {
            "scan_time": scan_time,
            "age_minutes": age_minutes,
            "symbol_count": symbol_count,
        }
    except Exception as e:
        logger.error("get_snapshot_age failed: %s", e)
        return {
            "scan_time": None,
            "age_minutes": None,
            "symbol_count": 0,
        }
