"""repro_ratchet_false_stop.py -- minimal offline reproduction (no broker, no DB writes) of the live
manage-loop defect: after the ratchet raises the stop, the NEXT poll tests the raised stop against
the min LOW of every 15-min bar since ENTRY, i.e. against prices printed BEFORE the stop was raised.

Scenario (IST): entry 100.00 at 10:15:30, initial stop 98.00 (R = 2).
  10:30 bar: low 99.00 (dip below entry while the stop was still 98 -> correctly no exit)
  10:45 bar: 100.50 .. 102.50
  poll 10:50, LTP 102.20 >= entry + 1R -> ratchet stop to breakeven 100.00
  10:45 bar continues, 11:00 bar: 101.50 .. 103.00 (never trades at/below 100.00 again)
  poll 11:05, LTP 102.80 -> a resting stop at 100.00 was never touched after it was placed.
Expected: position still open.  Actual (code as written): stop_hit at 100.00.
Run:  HOME=/root/Bismoy_new/bismoy venv/bin/python3 -B repro_ratchet_false_stop.py
"""
import sys
from unittest.mock import patch
import pandas as pd

sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import intraday_paper_runner as runner  # noqa: E402
import intraday_v2  # noqa: E402


def bars(rows):
    """15m bars stamped in UTC (as the live feed delivers them): (IST start, open, high, low, close)."""
    idx = pd.to_datetime([f"2026-11-03 {t}" for t, *_ in rows]).tz_localize("Asia/Kolkata").tz_convert("UTC")
    return pd.DataFrame({"Open": [r[1] for r in rows], "High": [r[2] for r in rows],
                         "Low": [r[3] for r in rows], "Close": [r[4] for r in rows],
                         "Volume": [1000] * len(rows)}, index=idx)


pos = {"id": 1, "symbol": "TEST", "entry_price": 100.0, "shares": 10, "stop_loss": 98.0,
       "initial_stop_loss": 98.0, "target": 1000.0, "entry_time": "2026-11-03T10:15:30",
       "entry_date": "2026-11-03", "setup_type": intraday_v2.SETUP_TYPE}
closed = {}


def poll(b15, ltp):
    with patch.object(runner.engine, "get_open_positions", return_value=[] if closed else [dict(pos)]), \
         patch.object(runner.engine, "update_stop", side_effect=lambda i, s: pos.update(stop_loss=round(s, 2))), \
         patch.object(runner.engine, "close_position", side_effect=lambda i, px, why: closed.update(px=px, why=why)), \
         patch.object(runner, "_ltp", return_value=ltp), \
         patch.object(runner, "get_candles", return_value=b15):
        runner._manage_open_positions(False, {"exited": [], "skipped": []})


assert intraday_v2.USE_RATCHET and runner.REALISTIC_FILLS
poll(bars([("10:15", 100.0, 100.4, 99.6, 100.2), ("10:30", 100.2, 100.8, 99.0, 100.6),
           ("10:45", 100.6, 102.3, 100.5, 102.2)]), ltp=102.2)                       # 10:50 poll
print("after 10:50 poll: stop =", pos["stop_loss"], "| closed =", closed)
poll(bars([("10:15", 100.0, 100.4, 99.6, 100.2), ("10:30", 100.2, 100.8, 99.0, 100.6),
           ("10:45", 100.6, 102.5, 100.5, 102.1), ("11:00", 102.1, 103.0, 101.5, 102.8)]), ltp=102.8)  # 11:05 poll
print("after 11:05 poll: closed =", closed)
print("DEFECT REPRODUCED" if closed.get("why") == "stop_hit" else "no defect")
