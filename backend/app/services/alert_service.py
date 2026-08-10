import datetime
import json
import logging
import os
from typing import Any, Dict, List

from app.core import path_helper  # noqa: F401

logger = logging.getLogger(__name__)


def get_today_alerts() -> List[Dict[str, Any]]:
    today = datetime.date.today().strftime('%Y-%m-%d')
    paths = [
        os.path.expanduser('~/swing_screener/intraday_active.json'),
        os.path.expanduser(f'~/swing_screener/intraday_log_{today}.json'),
        os.path.join(os.path.dirname(__file__), '../../../../intraday_active.json'),
    ]
    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8') as handle:
                    data = json.load(handle)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    alerts = data.get('alerts', data.get('signals', []))
                    return alerts if isinstance(alerts, list) else []
            except Exception:
                continue
    try:
        from intraday_alert import get_active_alerts

        result = get_active_alerts()
        return result if isinstance(result, list) else []
    except Exception as exc:
        logger.error('get_today_alerts fallback failed: %s', exc)
        return []


def get_exit_signals() -> List[Dict[str, Any]]:
    try:
        from exit_signals import run_exit_signals

        result = run_exit_signals(send_alerts=False)
        return result if isinstance(result, list) else []
    except Exception as exc:
        logger.error('get_exit_signals failed: %s', exc)
        return []
