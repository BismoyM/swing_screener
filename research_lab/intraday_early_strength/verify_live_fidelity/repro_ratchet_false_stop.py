"""
repro_ratchet_false_stop.py -- minimal two-poll repro against the REAL runner functions.

V2 long: entry 100.00 at 10:15:30, stop 97.00 (R = 3).  The 10:30 15m bar dips to 99.50
(below entry, far above the stop).  At the 10:50 poll the LTP is 103.20 (>= +1R), so the ratchet
moves the stop to breakeven (100.00).  At the 10:55 poll the LTP is 104.00 and nothing traded
below 103 since the ratchet -- but _intrabar_extremes() still returns the 10:30 low (99.50)
because it scans every bar since ENTRY, so the position is booked as a breakeven stop.
OFFLINE (sockets blocked, feed stubbed); scratch DB in this folder only.
"""
import os, sys, socket, sqlite3
def _b(*a, **k):
    raise RuntimeError("network blocked")
socket.socket.connect = _b
socket.create_connection = _b
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
import pandas as pd
import market_data
market_data._AngelDataProvider._connect = classmethod(lambda cls: False)
import intraday_paper_engine as eng
import intraday_paper_runner as runner

path = os.path.join(HERE, "scratch_repro.db")
k = 0
while os.path.exists(path):
    k += 1
    path = os.path.join(HERE, "scratch_repro_%d.db" % k)
eng.DB_PATH = path
eng._DB_INITIALIZED = False
eng.ensure_db()
pid = eng.open_position(symbol="TEST", entry_price=100.0, shares=10, stop_loss=97.0, target=1000.0,
                        setup_type="V2:early_strength")
con = sqlite3.connect(path)
con.execute("UPDATE id_positions SET entry_time='2026-11-04T10:15:30', entry_date='2026-11-04' WHERE id=?", (pid,))
con.commit(); con.close()

ist = lambda hm: pd.Timestamp("2026-11-04 " + hm).tz_localize("Asia/Kolkata").tz_convert("UTC")
bars = pd.DataFrame({"Open": [100.0, 100.2, 102.0], "High": [100.6, 102.5, 104.2],
                     "Low": [99.9, 99.5, 101.8], "Close": [100.2, 102.0, 104.0], "Volume": [1, 1, 1]},
                    index=[ist("10:15"), ist("10:30"), ist("10:45")])
state = {}
runner.get_candles = lambda symbol, interval="15m", days=5: bars[bars.index <= state["visible"]]
for t, ltp, visible in (("10:50", 103.2, ist("10:45")), ("10:55", 104.0, ist("10:45"))):
    state["visible"] = visible
    runner._ltp = lambda s, fallback=None, _p=ltp: _p
    s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [], "signals_seen": 0}
    runner._manage_open_positions(False, s)
    row = sqlite3.connect(path).execute("SELECT status, stop_loss, exit_price, exit_reason FROM id_positions WHERE id=?", (pid,)).fetchone()
    print("poll %s LTP %.2f -> trailed=%s exited=%s | db: %s" % (t, ltp, s.get("trailed"), s["exited"], row))
