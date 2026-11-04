"""
replay_exits.py -- push every backtest trade through the LIVE runner's exit code
(intraday_paper_runner._manage_open_positions / _apply_trailing_stop /
_intrabar_extremes / run_squareoff) on a scratch DB, polling exactly on the cron
schedule (10:20 .. 15:10 every 5 min, squareoff 15:15), with the feed emulated from
the same 5-min cache the backtest used.  OFFLINE: sockets are blocked.

Variants
  live15_forming : as implemented; get_candles('15m') returns today's 15m bars incl. the forming one
  live15_done    : as implemented; only fully completed 15m bars are returned
  fix5m          : harness self-check -- stop tested only on 5-min bars since the previous poll
                   (incl. the entry bar), i.e. what the backtest does; should reproduce the backtest

Writes only into this folder.
"""
import os, sys, socket, json, sqlite3, argparse
from datetime import datetime, timedelta

def _blocked(*a, **k):
    raise RuntimeError("network blocked in verification harness")
socket.socket.connect = _blocked
socket.create_connection = _blocked

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
REPO = "/root/Bismoy_new/bismoy/swing_screener"
CACHE = os.path.join(REPO, "backtest_stockfi", "cache_5m")
sys.path.insert(0, REPO)

import numpy as np
import pandas as pd

import market_data
market_data._AngelDataProvider._connect = classmethod(lambda cls: False)
market_data.get_ltp = lambda s: None
market_data.get_candles = lambda *a, **k: None

import intraday_paper_engine as eng
from intraday_paper_engine import calculate_intraday_charges
import intraday_paper_runner as runner

SLIP = 0.0003
_cache = {}


def bars5(sym):
    if sym not in _cache:
        df = pd.read_pickle(os.path.join(CACHE, sym + ".pkl"))
        df = df.copy()
        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        _cache[sym] = df
    return _cache[sym]


def day_bars(sym, day):
    df = bars5(sym)
    d = df[df.index.normalize() == pd.Timestamp(day)]
    return d[(d.index.time >= pd.Timestamp("09:15").time()) & (d.index.time <= pd.Timestamp("15:25").time())]


def ltp_at(db, t):
    """LTP seen by a poll at time t: close of the last 5-min bar completed by t."""
    done = db[db.index + pd.Timedelta(minutes=5) <= t]
    return float(done["Close"].iloc[-1]) if len(done) else None


def bars15(db, t, forming=True):
    """Today's 15m bars (UTC tz-aware like the Angel feed) as visible at poll time t."""
    done = db[db.index + pd.Timedelta(minutes=5) <= t]
    if done.empty:
        return None
    day0 = done.index[0].normalize() + pd.Timedelta(hours=9, minutes=15)
    bucket = day0 + ((done.index - day0) // pd.Timedelta(minutes=15)) * pd.Timedelta(minutes=15)
    g = done.groupby(bucket)
    out = pd.DataFrame({"Open": g["Open"].first(), "High": g["High"].max(), "Low": g["Low"].min(),
                        "Close": g["Close"].last(), "Volume": g["Volume"].sum()})
    if not forming:
        out = out[out.index + pd.Timedelta(minutes=15) <= t]
    if out.empty:
        return None
    out.index = out.index.tz_localize("Asia/Kolkata").tz_convert("UTC")
    return out


def net_of(entry, exit_, shares):
    ef, xf = entry * (1 + SLIP), exit_ * (1 - SLIP)
    ch = calculate_intraday_charges(ef, xf, shares)["total"]
    return shares * (xf - ef) - ch


def fresh_db(path):
    # never delete anything: pick a new, unused scratch filename instead
    base, ext = os.path.splitext(path)
    k = 0
    while os.path.exists(path):
        k += 1
        path = "%s_%d%s" % (base, k, ext)
    eng.DB_PATH = path
    eng._DB_INITIALIZED = False
    eng.ensure_db()
    return path


def replay(tr, variant, entry_sec=30):
    dbp = fresh_db(os.path.join(HERE, "scratch_%s.db" % variant))
    out = []
    polls = [pd.Timestamp("10:20") + pd.Timedelta(minutes=5 * i) for i in range(59)]   # 10:20 .. 15:10
    for _, r in tr.iterrows():
        day = r["date"]
        db = day_bars(r["sym"], day)
        dts = pd.Timestamp(day)
        state = {"t": None, "prev": None}
        # make sure the pool has cash for one position
        con = sqlite3.connect(dbp); con.execute("UPDATE id_portfolio SET cash = 1e9 WHERE id = 1"); con.commit(); con.close()
        pid = eng.open_position(symbol=r["sym"], entry_price=float(r["entry"]), shares=int(r["shares"]),
                                stop_loss=float(r["stop0"]), target=round(float(r["entry"]) * 10, 2),
                                ics=None, decision="BUY NOW", setup_type="V2:early_strength",
                                entry_reason="replay")
        et = dts + pd.Timedelta(hours=10, minutes=15, seconds=entry_sec)
        con = sqlite3.connect(dbp)
        con.execute("UPDATE id_positions SET entry_time = ?, entry_date = ? WHERE id = ?",
                    (et.isoformat(), str(day), pid))
        con.commit(); con.close()

        runner._ltp = lambda sym, fallback=None: (ltp_at(db, state["t"]) or fallback)
        if variant == "live15_forming":
            runner.get_candles = lambda symbol, interval="15m", days=5: bars15(db, state["t"], True)
        elif variant == "live15_done":
            runner.get_candles = lambda symbol, interval="15m", days=5: bars15(db, state["t"], False)
        elif variant == "fix5m":
            def _ext(symbol, since, _db=db):
                lo_t = state["prev"] if state["prev"] is not None else et
                w = _db[(_db.index + pd.Timedelta(minutes=5) > lo_t) & (_db.index + pd.Timedelta(minutes=5) <= state["t"])]
                if w.empty:
                    return None
                return float(w["Low"].min()), float(w["High"].max())
            runner._intrabar_extremes = _ext
        trail_log = []
        closed = False
        for p in polls:
            t = dts + pd.Timedelta(hours=p.hour, minutes=p.minute, seconds=2)
            state["t"] = t
            s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [], "signals_seen": 0}
            runner._manage_open_positions(False, s)
            state["prev"] = t
            if s.get("trailed"):
                trail_log.append((p.strftime("%H:%M"), s["trailed"][-1]["new_stop"]))
            if s["exited"]:
                closed = True
                break
        if not closed:
            state["t"] = dts + pd.Timedelta(hours=15, minutes=15, seconds=2)
            s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [], "signals_seen": 0}
            runner.run_squareoff(dry_run=False, summary=s)
        con = sqlite3.connect(dbp)
        row = con.execute("SELECT exit_price, exit_reason, exit_time FROM id_positions WHERE id = ?", (pid,)).fetchone()
        con.close()
        exit_px, reason = float(row[0]), row[1]
        out.append(dict(split=r["split"], date=day, sym=r["sym"], entry=r["entry"], stop0=r["stop0"],
                        shares=int(r["shares"]), bt_exit=r["exit"], bt_reason=r["reason"], bt_net=r["net"],
                        live_exit=exit_px, live_reason=reason, live_net=net_of(float(r["entry"]), exit_px, int(r["shares"])),
                        n_trail=len(trail_log), trail=json.dumps(trail_log)))
    return pd.DataFrame(out)


def summarize(df, label):
    rows = []
    for sp in ("IS", "OOS", "ALL"):
        d = df if sp == "ALL" else df[df.split == sp]
        def pf(x):
            pos, neg = x[x > 0].sum(), -x[x < 0].sum()
            return round(pos / neg, 3) if neg > 0 else float("inf")
        rows.append(dict(variant=label, split=sp, n=len(d),
                         bt_net=round(d.bt_net.sum()), bt_pf=pf(d.bt_net),
                         live_net=round(d.live_net.sum()), live_pf=pf(d.live_net),
                         same_exit=int((abs(d.bt_exit - d.live_exit) < 0.051).sum()),
                         live_better=int((d.live_net > d.bt_net + 1).sum()),
                         live_worse=int((d.live_net < d.bt_net - 1).sum()),
                         bt_top3=round(d.bt_net.nlargest(3).sum()), live_top3=round(d.live_net.nlargest(3).sum())))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="fix5m,live15_forming,live15_done")
    a = ap.parse_args()
    tr = pd.concat([pd.read_csv(os.path.join(LAB, "trades_IS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="IS"),
                    pd.read_csv(os.path.join(LAB, "trades_OOS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="OOS")],
                   ignore_index=True)
    allsum = []
    orig = runner._intrabar_extremes
    for v in a.variants.split(","):
        runner._intrabar_extremes = orig
        df = replay(tr, v)
        df.to_csv(os.path.join(HERE, "exit_replay_%s.csv" % v), index=False)
        sm = summarize(df, v)
        allsum.append(sm)
        print(sm.to_string(index=False))
        print(v, "live exit reasons:", df.live_reason.value_counts().to_dict())
    pd.concat(allsum).to_csv(os.path.join(HERE, "exit_replay_summary.csv"), index=False)


if __name__ == "__main__":
    main()
