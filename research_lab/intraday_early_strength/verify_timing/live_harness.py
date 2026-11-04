"""live_harness.py -- drive the REAL live code offline on cached history (no broker, no DB writes).

Part A: intraday_paper_runner._manage_open_positions, called once per 5-min poll for every
        backtest pick, with engine I/O, _ltp and get_candles monkeypatched to serve the day's
        cached 5-min bars aggregated to 15-min bars (UTC-stamped, as the live feed is).
Part B: intraday_v2.fetch_5m / atr_pct / get_signals with a fake Angel session that serves
        the cached 5-min bars honouring fromdate/todate and a frozen clock, on a Monday vs a
        Tuesday.

Writes only into verify_timing/.
"""
import os, sys, json, warnings
from datetime import datetime, time as T, timedelta
from unittest.mock import patch
import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener")
from rederive import build, pick, day_groups, metrics, split, NOTIONAL, SLIP, calculate_intraday_charges  # noqa
import intraday_paper_runner as runner  # noqa: E402
import intraday_v2  # noqa: E402
import market_data  # noqa: E402
import logging
logging.getLogger('intraday_paper_runner').setLevel(logging.WARNING)
logging.getLogger('intraday_v2').setLevel(logging.WARNING)

M5 = timedelta(minutes=5)


def real_manage(r, g):
    """Run the real manage loop poll by poll for one pick. Returns (exit, reason, trail_log)."""
    D = r.date
    g = g[g.index.time <= T(15, 10)]
    e = g[g.index.time == T(10, 15)]
    entry = round(float(e["Open"].iloc[0]), 2)
    stop = round(max(entry * (1 - 3 * r.atr), entry * 0.95), 2)
    pos = {"id": 1, "symbol": r.sym, "entry_price": entry, "shares": int(NOTIONAL // entry),
           "stop_loss": stop, "initial_stop_loss": stop, "target": round(entry * 10, 2),
           "entry_time": f"{D.date()}T10:15:30", "entry_date": str(D.date()),
           "setup_type": intraday_v2.SETUP_TYPE}
    closed, trail = {}, []

    def get_open():
        return [] if closed else [dict(pos)]

    def upd(pid, new):
        trail.append((P.strftime("%H:%M"), round(float(new), 2)))
        pos["stop_loss"] = round(float(new), 2)
        return True

    def close(pid, px, why):
        closed.update(px=float(px), why=why, at=P.strftime("%H:%M"))

    P = pd.Timestamp.combine(D.date(), T(10, 20))
    while P <= pd.Timestamp.combine(D.date(), T(15, 10)) and not closed:
        done = g[g.index + M5 <= P]
        ltp = float(done["Close"].iloc[-1])
        b15 = done.resample("15min", origin=pd.Timestamp.combine(D.date(), T(9, 15))).agg(
            {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
        b15.index = b15.index.tz_localize("Asia/Kolkata").tz_convert("UTC")
        with patch.object(runner.engine, "get_open_positions", side_effect=get_open), \
             patch.object(runner.engine, "update_stop", side_effect=upd), \
             patch.object(runner.engine, "close_position", side_effect=close), \
             patch.object(runner, "_ltp", return_value=ltp), \
             patch.object(runner, "get_candles", return_value=b15):
            runner._manage_open_positions(False, {"exited": [], "skipped": []})
        P += M5
    if closed:
        return entry, closed["px"], closed["why"], closed["at"], trail, pos["shares"], stop
    return entry, float(g["Close"].iloc[-1]), "squareoff_eod", "15:15", trail, pos["shares"], stop


def part_a(stocks, picks):
    assert runner.REALISTIC_FILLS and intraday_v2.USE_RATCHET
    rows, cache = [], {}
    for r in picks.itertuples():
        if r.sym not in cache:
            cache[r.sym] = day_groups(stocks[r.sym])
        g = cache[r.sym][r.date]
        if not (g.index.time == T(10, 15)).any() or not np.isfinite(r.atr):
            continue
        entry, ex, why, at, trail, sh, stop0 = real_manage(r, g)
        ef, xf = entry * (1 + SLIP), ex * (1 - SLIP)
        ch = calculate_intraday_charges(ef, xf, sh)["total"]
        rows.append(dict(date=r.date.strftime("%Y-%m-%d"), sym=r.sym, entry=entry, exit=round(ex, 2),
                         stop0=stop0, reason=why, exit_at=at, trail=json.dumps(trail), shares=sh,
                         gross=sh * (ex - entry), net=sh * (xf - ef) - ch, ret_gross_bps=1e4 * (ex / entry - 1)))
    tr = pd.DataFrame(rows)
    tr.to_csv(os.path.join(HERE, "live_real_manage_trades.csv"), index=False)
    for nm, t in zip(("IS", "OOS"), split(tr)):
        print("REAL _manage_open_positions", nm, metrics(t))
    # false stop-outs: stop exit at the ratcheted level, on the poll right after the ratchet,
    # where the 5-min bars AFTER the ratchet never traded down to that level
    lab = pd.concat([pd.read_csv(os.path.join(os.path.dirname(HERE), f"trades_{s}_t1015_pc_all_k3_atr3_ratchet.csv"))
                     for s in ("IS", "OOS")])
    m = tr.merge(lab[["date", "sym", "exit", "reason", "net"]], on=["date", "sym"], suffixes=("_live", "_bt"))
    ratcheted = m[m.trail != "[]"]
    print("trades whose stop was ratcheted live:", len(ratcheted),
          "| of those closed by stop_hit:", int((ratcheted.reason_live == "stop_hit").sum()))
    ex = ratcheted[ratcheted.reason_live == "stop_hit"]
    print("  ...closed on the very next poll after the last ratchet:",
          int(sum(json.loads(t)[-1][0] == (pd.Timestamp("2000-01-01 " + a) - M5).strftime("%H:%M")
                  for t, a in zip(ex.trail, ex.exit_at))))
    print("  net of those trades: live", round(ex.net_live.sum()), "vs backtest", round(ex.net_bt.sum()))
    print("  backtest reasons for them:", ex.reason_bt.value_counts().to_dict())
    return tr


class FakeSmart:
    """Serves cached 5-min bars like Angel getCandleData: rows within [fromdate, todate] whose bar
    START is <= the frozen clock (the forming bar is included, as the live API does)."""
    def __init__(self, stocks_raw, now):
        self.raw, self.now = stocks_raw, now

    def getCandleData(self, p):
        df = self.raw.get(p["symboltoken"])
        if df is None:
            return {"status": True, "data": []}
        lo, hi = pd.Timestamp(p["fromdate"]), pd.Timestamp(p["todate"])
        x = df[(df.index >= lo) & (df.index <= hi) & (df.index <= self.now)]
        rows = [[ts.tz_localize("Asia/Kolkata").isoformat(), o, h, l, c, v]
                for ts, o, h, l, c, v in zip(x.index, x.Open, x.High, x.Low, x.Close, x.Volume)]
        return {"status": True, "data": rows}


def part_b(stocks, picks, cal):
    raw = {s: df for s, df in stocks.items()}
    prev = {cal[i]: cal[i - 1] for i in range(1, len(cal))}
    feat = pd.read_pickle(os.path.join(HERE, "feat_base.pkl"))
    out = []
    for day in ["2026-09-07", "2026-09-08", "2026-08-31", "2026-09-01", "2026-09-15"]:
        D = pd.Timestamp(day)
        now = datetime.combine(D.date(), T(10, 15, 20))

        class FakeDT(datetime):
            @classmethod
            def now(cls, tz=None):
                return now

        fd = feat[feat.date == D]
        # quotes as the live fetch would see them at ~10:15 (LTP ~ 10:10-bar close)
        quotes = {s: {"ltp": c, "open": o, "prev_close": pc} for s, c, o, pc in zip(fd.sym, fd.c_dec, fd.o0, fd.pc)}
        n_pc = float((fd.c_dec / (1 + fd.n_ret)).iloc[0]) if len(fd) else None
        quotes["__NIFTY__"] = {"ltp": 1.0, "open": 1.0, "prev_close": 1.0}
        nret = float(fd.n_ret.iloc[0])
        quotes["__NIFTY__"] = {"ltp": 100.0 * (1 + nret), "open": 100.0, "prev_close": 100.0}
        uni = sorted(fd[(fd.pc > 100) & (fd.med_to >= 50e5)].sym)
        with patch.object(market_data._AngelDataProvider, "_connect", classmethod(lambda cls: True)), \
             patch.object(market_data._AngelDataProvider, "_smart", FakeSmart(raw, pd.Timestamp(now)), create=True), \
             patch("angel_instruments.get_symbol_token", side_effect=lambda s: s), \
             patch.object(market_data, "datetime", FakeDT), \
             patch.object(intraday_v2, "datetime", FakeDT), \
             patch.object(intraday_v2, "_write_state", lambda *a, **k: None), \
             patch.object(intraday_v2, "_read_state", lambda: {}), \
             patch.object(intraday_v2, "LOCK_FILE", os.path.join(HERE, "harness.lock")), \
             patch("time.sleep", lambda *_: None), \
             patch.object(intraday_v2, "fetch_quotes", side_effect=lambda syms: {k: v for k, v in quotes.items()
                                                                                    if k == "__NIFTY__" or k in syms}), \
             patch.object(intraday_v2, "load_universe", return_value=uni), \
             patch.object(intraday_v2, "_decided_today", return_value=False):
            bars = intraday_v2.fetch_5m(["RELIANCE", "TCS"])
            nb = {s: int((b.index + M5 <= now).sum()) for s, b in bars.items()}
            atr = {s: intraday_v2.atr_pct(b, now) for s, b in bars.items()}
            try:
                sigs = intraday_v2.get_signals(now)
            except RuntimeError as exc:
                print('     get_signals raised:', exc)
                sigs = []
        bt = picks[picks.date == D].sym.tolist()
        gap = (D - prev[D]).days
        print(f"{day} ({D.day_name()[:3]}, prev session {gap}d earlier): completed 5m bars fetched={nb} "
              f"atr={ {k: (round(v, 5) if v else v) for k, v in atr.items()} }")
        print(f"     live get_signals -> {[s['symbol'] for s in sigs]}   backtest picks -> {bt}")
        out.append(dict(day=day, gap=gap, live=[s["symbol"] for s in sigs], backtest=bt))
    n_skip = sum(1 for d in sorted(set(picks.date)) if (d - prev[d]).days > 2)
    print("backtest trade days whose previous session is > 2 calendar days back:",
          n_skip, "of", picks.date.nunique())
    return out


if __name__ == "__main__":
    nifty, stocks, cal = build()
    feat = pd.read_pickle(os.path.join(HERE, "feat_base.pkl"))
    picks = pick(feat)
    picks = picks[picks.date <= pd.Timestamp("2026-09-17")]
    if "--skip-a" not in sys.argv:
        print("=== Part A: real _manage_open_positions on the backtest picks ===")
        part_a(stocks, picks)
    print("=== Part B: real intraday_v2.fetch_5m/atr_pct/get_signals with a fake Angel feed ===")
    part_b(stocks, picks, cal)
