"""live_stop_check.py -- OFFLINE replay of intraday_paper_runner._manage_open_positions on a
synthetic V2 position, to check how the live stop logic interacts with the ratchet.
No broker, no DB: market_data is stubbed, engine is a stateful fake, get_candles/_ltp patched.

Path: entry 100.00 @10:15:30, stop 97.00 (R=3). Dips to 98.90 in the 10:30 bar (stop not hit),
reaches +1R (103) in the 11:00 bar, then trends up to ~106 and never trades at/below 100 again.
Backtest rule (lab sim_trade): ratchet is applied from the NEXT bar; only later bars' lows can hit
the raised stop -> the backtest holds this trade to the 15:15 square-off.
"""
import sys, types
from datetime import datetime, timedelta

import pandas as pd

sys.dont_write_bytecode = True
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
stub = types.ModuleType("market_data")
def _no_net(*a, **k):
    raise RuntimeError("network call attempted")
stub.get_ltp = _no_net
stub.get_candles = _no_net
sys.modules["market_data"] = stub

import intraday_paper_runner as R  # noqa: E402

# 15-minute bars, IST bar-start -> (O, H, L, C)
BARS = {
    "10:15": (100.0, 100.6, 99.6, 100.2),
    "10:30": (100.2, 100.5, 98.9, 99.5),     # dip below entry, above the 97 stop
    "10:45": (99.5, 101.8, 99.4, 101.6),
    "11:00": (101.6, 103.4, 101.5, 103.2),   # +1R (103) reached -> ratchet to breakeven 100
    "11:15": (103.2, 104.0, 102.8, 103.8),
    "11:30": (103.8, 104.5, 103.5, 104.2),
    "11:45": (104.2, 105.0, 104.0, 104.8),
}
DAY = "2026-11-04"


def frame_until(now):
    rows, idx = [], []
    for hhmm, (o, h, l, c) in BARS.items():
        ts = pd.Timestamp(f"{DAY} {hhmm}", tz="Asia/Kolkata")
        if ts <= pd.Timestamp(now, tz="Asia/Kolkata"):
            idx.append(ts.tz_convert("UTC"))          # feed stamps UTC (AGENTS.md trap 10)
            rows.append(dict(Open=o, High=h, Low=l, Close=c))
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx))


def ltp_at(now):
    last = None
    for hhmm, (o, h, l, c) in BARS.items():
        if pd.Timestamp(f"{DAY} {hhmm}") <= pd.Timestamp(now):
            last = c
    return last


class FakeEngine:
    def __init__(self):
        self.pos = {"id": 1, "symbol": "XYZ", "entry_price": 100.0, "stop_loss": 97.0,
                    "initial_stop_loss": 97.0, "target": 1000.0, "setup_type": "V2:early_strength",
                    "entry_time": f"{DAY}T10:15:30", "entry_date": DAY}
        self.closed = None

    def get_open_positions(self):
        return [] if self.closed else [dict(self.pos)]

    def update_stop(self, pid, s):
        self.pos["stop_loss"] = s

    def close_position(self, pid, px, reason):
        self.closed = (px, reason)


eng = FakeEngine()
R.engine = eng
now_holder = {}
R._ltp = lambda sym, fallback=None: ltp_at(now_holder["now"])
R.get_candles = lambda sym, interval="15m", days=5: frame_until(now_holder["now"])
print("REALISTIC_FILLS =", R.REALISTIC_FILLS)
t = datetime.fromisoformat(f"{DAY}T10:20:00")
while t <= datetime.fromisoformat(f"{DAY}T12:00:00") and not eng.closed:
    now_holder["now"] = t.isoformat()
    s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": []}
    R._manage_open_positions(False, s)
    print(f"{t.time()} ltp={ltp_at(t.isoformat()):7.2f} stop={eng.pos['stop_loss']:7.2f} "
          f"trailed={s.get('trailed', [])} exited={s['exited']}")
    t += timedelta(minutes=5)
print("RESULT:", eng.closed if eng.closed else "still open (matches backtest)")
