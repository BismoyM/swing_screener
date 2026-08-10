import datetime
import os
import sqlite3
from typing import Any, Dict

from app.core import path_helper  # noqa: F401


JOURNAL_DB = os.path.expanduser('~/swing_screener_journal.db')
PAPER_DB = os.path.expanduser('~/swing_paper_trading.db')


def get_system_health() -> Dict[str, Any]:
    checks = {}

    try:
        conn = sqlite3.connect(JOURNAL_DB, timeout=3)
        cur = conn.cursor()
        cur.execute('SELECT COUNT(*) FROM trades WHERE status="OPEN"')
        open_trades = cur.fetchone()[0]
        cur.execute('SELECT MAX(scan_time) FROM scan_snapshots')
        last_scan = cur.fetchone()[0]
        conn.close()
        checks['journal_db'] = {'status': 'ok', 'open_trades': open_trades, 'last_scan': last_scan}
    except Exception as exc:
        checks['journal_db'] = {'status': 'error', 'error': str(exc)}

    try:
        conn2 = sqlite3.connect(PAPER_DB, timeout=3)
        cur2 = conn2.cursor()
        cur2.execute('SELECT COUNT(*) FROM positions WHERE status="OPEN"')
        paper_open = cur2.fetchone()[0]
        conn2.close()
        checks['paper_db'] = {'status': 'ok', 'open_positions': paper_open}
    except Exception as exc:
        checks['paper_db'] = {'status': 'error', 'error': str(exc)}

    try:
        from market_status import get_market_status

        market = get_market_status()
        checks['market_status'] = {
            'status': 'ok',
            'value': market.get('status') if isinstance(market, dict) else None,
            'is_live': market.get('is_live') if isinstance(market, dict) else None,
        }
    except Exception as exc:
        checks['market_status'] = {'status': 'error', 'error': str(exc)}

    try:
        last_scan_str = (checks.get('journal_db') or {}).get('last_scan')
        if last_scan_str:
            last_scan_dt = datetime.datetime.fromisoformat(last_scan_str.replace('T', ' ').split('.')[0])
            age_min = int((datetime.datetime.now() - last_scan_dt).total_seconds() / 60)
            checks['snapshot'] = {'status': 'ok' if age_min < 120 else 'stale', 'age_minutes': age_min}
        else:
            checks['snapshot'] = {'status': 'unknown', 'age_minutes': -1}
    except Exception as exc:
        checks['snapshot'] = {'status': 'error', 'error': str(exc)}

    overall = 'healthy' if all(value.get('status') == 'ok' for value in checks.values()) else 'degraded'
    return {'overall': overall, 'checks': checks, 'timestamp': datetime.datetime.now().isoformat()}
