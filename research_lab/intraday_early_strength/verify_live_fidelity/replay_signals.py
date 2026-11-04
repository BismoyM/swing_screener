"""
replay_signals.py -- run the REAL (current, 10:35-edited) intraday_v2.build_universe() and
intraday_v2.get_signals() for every backtest day against an emulated Angel SmartAPI:
getCandleData honours fromdate/todate exactly as intraday_v2._fetch_history_5m builds them,
getMarketData returns ltp/open/close.  The emulated feed is the same 5-min cache the backtest
used, so any difference in picks is a CODE difference.  time.sleep is stubbed (this process
only).  OFFLINE: sockets blocked.  Writes only into this folder.

Variants
  asis      : live LTP at decision = close of the 10:10 bar (same price the backtest ranks on)
  ltp_open  : live LTP at decision = OPEN of the 10:15 bar (what a 10:15:0x quote actually sees)
"""
import os, sys, socket, json, argparse, glob, time
from datetime import datetime as _dt, timedelta

def _blocked(*a, **k):
    raise RuntimeError("network blocked in verification harness")
socket.socket.connect = _blocked
socket.create_connection = _blocked
time.sleep = lambda s: None

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
REPO = "/root/Bismoy_new/bismoy/swing_screener"
CACHE = os.path.join(REPO, "backtest_stockfi", "cache_5m")
sys.path.insert(0, REPO)

import numpy as np
import pandas as pd

import market_data
import angel_instruments
import intraday_v2 as v2

NOW = [None]


class FakeDT(_dt):
    @classmethod
    def now(cls, tz=None):
        return NOW[0]


v2.datetime = FakeDT
market_data.datetime = FakeDT
angel_instruments.get_symbol_token = lambda s: "T_" + s

SYMS = sorted(os.path.basename(p)[:-4] for p in glob.glob(os.path.join(CACHE, "*.pkl")))
DATA = {}
for s in SYMS:
    df = pd.read_pickle(os.path.join(CACHE, s + ".pkl"))
    idx = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    keep = (idx.time >= pd.Timestamp("09:15").time()) & (idx.time <= pd.Timestamp("15:25").time())
    df = df[keep].copy()
    df.index = idx[keep]
    DATA[s] = df[~df.index.duplicated(keep="last")]
NIFTY = DATA.pop("__NIFTY50__")
IDX = {s: df.index.values for s, df in DATA.items()}
VAL = {s: df[["Open", "High", "Low", "Close", "Volume"]].values for s, df in DATA.items()}
SESS = sorted(set(NIFTY.index.normalize()))


class FakeSmart:
    quotes = {}
    candle_calls = 0

    def getCandleData(self, p):
        FakeSmart.candle_calls += 1
        sym = p["symboltoken"][2:]
        if sym not in DATA:
            return {"status": False, "message": "no data", "data": None}
        lo = np.datetime64(pd.Timestamp(p["fromdate"]))
        hi = min(np.datetime64(pd.Timestamp(p["todate"])), np.datetime64(NOW[0]))
        ix = IDX[sym]
        a, b = np.searchsorted(ix, lo, "left"), np.searchsorted(ix, hi, "right")
        if b <= a:
            return {"status": True, "data": []}
        ts = pd.DatetimeIndex(ix[a:b]).strftime("%Y-%m-%dT%H:%M:%S+05:30")
        v = VAL[sym][a:b]
        return {"status": True, "data": [[ts[i]] + list(v[i]) for i in range(b - a)]}

    def getMarketData(self, mode, ex):
        rows = [{"symbolToken": t, **self.quotes[t]} for t in ex["NSE"] if t in self.quotes]
        return {"status": True, "data": {"fetched": rows, "unfetched": []}}


market_data._AngelDataProvider._smart = FakeSmart()
market_data._AngelDataProvider._ok = True
market_data._AngelDataProvider._connect = classmethod(lambda cls: True)


def build_quotes(day, ltp_mode):
    pday = [d for d in SESS if d < day][-1]
    q = {}
    for s, df in list(DATA.items()) + [("__NIFTY__", NIFTY)]:
        t = df[df.index.normalize() == day]
        p = df[df.index.normalize() == pday]
        if t.empty or p.empty:
            continue
        if ltp_mode == "close1010":
            r = t[t.index == day + pd.Timedelta(hours=10, minutes=10)]
            col = "Close"
        else:
            r = t[t.index == day + pd.Timedelta(hours=10, minutes=15)]
            col = "Open"
        if r.empty:
            continue
        tok = v2.NIFTY_TOKEN if s == "__NIFTY__" else "T_" + s
        q[tok] = {"ltp": float(r[col].iloc[0]), "open": float(t["Open"].iloc[0]), "close": float(p["Close"].iloc[-1])}
    return q


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="asis,ltp_open")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    tr = pd.concat([pd.read_csv(os.path.join(LAB, "trades_IS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="IS"),
                    pd.read_csv(os.path.join(LAB, "trades_OOS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="OOS")],
                   ignore_index=True)
    days = sorted(tr.date.unique())
    if a.limit:
        days = days[:a.limit]
    v2._decided_today = lambda now: False
    uni = {}
    for var in a.variants.split(","):
        v2.STATE_FILE = os.path.join(HERE, "state_%s.json" % var)
        v2.LOCK_FILE = os.path.join(HERE, "lock_%s.lock" % var)
        rows = []
        for day in days:
            D = pd.Timestamp(day)
            v2.UNIVERSE_FILE = os.path.join(HERE, "uni_%s.json" % day)
            if day not in uni:
                NOW[0] = (D + pd.Timedelta(hours=8, minutes=20)).to_pydatetime()
                uni[day] = v2.build_universe(D)
            FakeSmart.quotes = build_quotes(D, "open1015" if var == "ltp_open" else "close1010")
            NOW[0] = (D + pd.Timedelta(hours=10, minutes=15, seconds=20)).to_pydatetime()
            try:
                sigs = v2.get_signals(NOW[0])
                err = ""
            except Exception as exc:
                sigs, err = [], str(exc)[:80]
            bt = tr[tr.date == day]
            rows.append(dict(variant=var, date=day, dow=D.dayofweek, split=bt.split.iloc[0], uni_n=len(uni[day]),
                             bt_syms=",".join(bt.sym), live_syms=",".join(s["symbol"] for s in sigs),
                             bt_entry=",".join("%.2f" % x for x in bt.entry),
                             live_px=",".join("%.2f" % s["price"] for s in sigs),
                             bt_stops=",".join("%.2f" % x for x in bt.stop0),
                             live_stops=",".join("%.2f" % s["stop"] for s in sigs), error=err))
            print(var, day, "uni", len(uni[day]), "bt", rows[-1]["bt_syms"], "live", rows[-1]["live_syms"], err, flush=True)
        df = pd.DataFrame(rows)
        df["same_set"] = [bool(y) and set(x.split(",")) == set(y.split(",")) for x, y in zip(df.bt_syms, df.live_syms)]
        df["same_order"] = df.bt_syms == df.live_syms
        df["no_signal"] = df.live_syms == ""
        df.to_csv(os.path.join(HERE, "signal_replay_%s.csv" % var), index=False)
        print("== %s: days=%d same_order=%d same_set=%d no_signal=%d errors=%d (Mondays=%d)" % (
            var, len(df), df.same_order.sum(), df.same_set.sum(), df.no_signal.sum(), (df.error != "").sum(),
            (df.dow == 0).sum()), flush=True)


if __name__ == "__main__":
    main()
