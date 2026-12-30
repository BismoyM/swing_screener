#!/usr/bin/env python3
"""rules_bt.py -- does changing the OI-confluence debit-spread EXIT/ENTRY rules help?   ai_assisted: true

Question (owner 2026-11-23): paper book (83 trades, Sep-Nov 2026) suggested three changes:
  R1  skip entries with < 7 days to expiry          (min_dte 2 -> 7)
  R2  exit if not at target by day 3                (max_hold_days 30 -> 3)
  R3  let winners run: at +50% don't exit; lock +25% and trail 20% below the peak value
Replay = options_backtest.backtest_symbol logic (same signal, same fills/slippage/charges as live
options_strategy: target +50%, stop -40%, time-stop 1 DTE) on real daily settles from the options_r5
kit (2021-01 .. 2026-09). IS 2021-23 / OOS 2024-26 reported separately; a rule only counts if it helps
in BOTH halves. Research only -- touches no live code or ledger.

RUN: cd swing_screener && HOME=/root/Bismoy_new/bismoy nice -n 10 venv/bin/python3 -B \
       research_lab/options_rules_20261123/rules_bt.py
"""
import gc
import json
import os
import sys
from collections import defaultdict
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SS)
import pandas as pd  # noqa: E402
import options_backtest as ob  # noqa: E402

KIT = os.path.join(SS, "research_lab", "options_r5", "kit", "chains")
YAHOO = os.path.join(SS, "research_lab", "round3", "yahoo_daily.pkl")
INDEX_YF = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "FINNIFTY": "NIFTY_FIN_SERVICE.NS"}
UNIVERSE = ("BANKNIFTY,NIFTY,FINNIFTY,AXISBANK,ASIANPAINT,AMBER,BAJFINANCE,ABB,ADANIPORTS,ADANIENSOL,"
            "ALKEM,ASHOKLEY,BAJAJ-AUTO,BAJAJFINSV,AUBANK,ANANDRATHI,ATHERENERG,ASTRAL,AUROPHARMA,"
            "APOLLOHOSP,ABCAPITAL,APLAPOLLO,AMBUJACEM,ADANIPOWER").split(",")
START, END, SPLIT = date(2021, 3, 1), date(2026, 9, 18), date(2024, 1, 1)


class KitModule(object):
    """options_history-compatible facade over ONE symbol's kit parquet (memory: one symbol at a time)."""

    def __init__(self, sym, yahoo):
        d = pd.read_parquet(os.path.join(KIT, sym + ".parquet"),
                            columns=["d", "e", "K", "o", "settle", "vol", "oi_lots", "lot", "s_pcp"])
        d = d[d["settle"].notna() & (d["settle"] > 0)]
        self.by = defaultdict(list)           # (d, e) -> rows
        self.exp = defaultdict(set)
        for r in d.itertuples(index=False):
            lot = float(r.lot or 0)
            self.by[(r.d, r.e)].append({
                "strike": float(r.K), "option_type": "CE" if r.o == 0 else "PE",
                "close": float(r.settle), "volume": float(r.vol or 0),
                # HistoryProvider divides oi by lot (bhavcopy reports shares); kit stores lots.
                "oi_lots": float(r.oi_lots or 0) * lot, "lot_size": lot})
            self.exp[r.d].add(r.e)
        spot = d.groupby("d")["s_pcp"].median()
        self.spot = {k: float(v) for k, v in spot.items() if v == v}
        self.ohlc = None
        t = INDEX_YF.get(sym, sym)
        if t in yahoo["close"].columns:
            self.ohlc = {f: yahoo[f][t] for f in ("open", "high", "low", "close")}
        del d

    def available_dates(self, symbol=None):
        return sorted(self.spot)

    def expiries_for(self, symbol, trade_date):
        return sorted(self.exp.get(ob._as_date(trade_date).isoformat(), ()))

    def get_chain(self, symbol, trade_date, expiry=None):
        dd = ob._as_date(trade_date).isoformat()
        return [dict(r) for r in self.by.get((dd, expiry), [])]

    def get_underlying_series(self, symbol, start, end):
        return [{"date": k, "close": v} for k, v in sorted(self.spot.items())
                if start.isoformat() <= k <= end.isoformat()]


class KitProvider(ob.HistoryProvider):
    def _real_ohlc(self, symbol):          # Yahoo daily OHLC from the round-3 pickle, no network
        o = self._m.ohlc
        if o is None:
            return None
        out = []
        for ts, c in o["close"].dropna().items():
            out.append({"date": ts.date(), "open": float(o["open"].get(ts, c)),
                        "high": float(o["high"].get(ts, c)), "low": float(o["low"].get(ts, c)),
                        "close": float(c)})
        return out


def backtest_symbol(provider, symbol, start, end, cfg, trail=False):
    """ob.backtest_symbol with one addition: optional trailing exit (R3). Keep in sync by diffing."""
    und = provider.get_underlying_series(symbol, start, end)
    und = [u for u in und if ob._num(u.get("close")) is not None]
    und.sort(key=lambda u: ob._as_date(u["date"]))
    closes, highs, lows, open_trades, closed, pending = [], [], [], [], [], []
    cash = cfg.capital
    for bar in und:
        d = ob._as_date(bar["date"])
        spot = ob._num(bar["close"])
        highs.append(ob._num(bar.get("high")) or spot)
        lows.append(ob._num(bar.get("low")) or spot)
        closes.append(spot)
        still = []
        for tr in open_trades:
            exp = ob._as_date(tr["expiry"])
            idx = ob._chain_index(provider.get_chain(symbol, d, expiry=exp))
            at_exp = exp is not None and d >= exp
            val = ob.value_position(tr, idx, spot, at_expiry=at_exp)
            for leg in tr["legs"]:
                row = idx.get((leg["strike"], leg["option_type"]))
                px = ob._num(row.get("close")) if row else None
                if px is None and at_exp:
                    px = ob._intrinsic(leg["strike"], leg["option_type"], spot)
                leg["_exit_premium"] = px if px is not None else leg.get("_exit_premium", leg["entry_premium"])
            if val is None:
                still.append(tr)
                continue
            dte_left = ob._dte(d, exp) if exp else 99
            held = (d - tr["entry_date"]).days
            reason = None
            if trail:
                if val >= tr["target_unit"] and not tr.get("_trail"):
                    tr["_trail"] = True
                    tr["_peak"] = val
                    entry = tr["target_unit"] / (1 + cfg.target_pct / 100.0)
                    tr["_floor"] = entry * 1.25
                if tr.get("_trail"):
                    tr["_peak"] = max(tr["_peak"], val)
                    tr["_floor"] = max(tr["_floor"], tr["_peak"] * 0.8)
            if at_exp:
                reason = "EXPIRY"
            elif dte_left <= cfg.time_stop_dte:
                reason = "TIME_STOP"
            elif tr.get("_trail"):
                if val <= tr["_floor"]:
                    reason = "TRAIL"
            elif val <= tr["stop_unit"]:
                reason = "STOP"
            elif val >= tr["target_unit"]:
                reason = "TARGET"
            if reason is None and held >= cfg.max_hold_days and not tr.get("_trail"):
                reason = "MAX_HOLD"
            if reason:
                done = ob.close_trade(tr, d, val, reason, cfg, exit_spot=spot)
                cash += tr["total_debit"] + done["net_pnl"]
                closed.append(done)
            else:
                still.append(tr)
        open_trades = still
        ready = [p for p in pending if (d - p["signal_date"]).days >= cfg.entry_delay]
        pending = [p for p in pending if (d - p["signal_date"]).days < cfg.entry_delay]
        for p in ready:
            if len(open_trades) >= cfg.max_concurrent:
                continue
            rows = provider.get_chain(symbol, d, expiry=p["expiry"])
            tr = ob.build_trade(symbol, p["signal"], rows, spot, d, p["expiry"], cfg, cash) if rows else None
            if tr:
                cash -= tr["total_debit"]
                open_trades.append(tr)
        if len(open_trades) + len(pending) >= cfg.max_concurrent or len(closes) < cfg.lookback_days // 4:
            continue
        lb = cfg.lookback_days
        levels = ob.find_levels_asof(closes[-lb:], highs[-lb:], lows[-lb:], spot, cfg)
        if not levels["support"] and not levels["resistance"]:
            continue
        exps = [e for e in (ob._as_date(x) for x in provider.expiries_for(symbol, d)) if e]
        exps = [e for e in exps if cfg.min_dte <= ob._dte(d, e) <= cfg.max_dte]
        if not exps:
            continue
        expiry = min(exps)
        rows = provider.get_chain(symbol, d, expiry=expiry.isoformat())
        if not rows:
            continue
        sig = ob.confluence(levels, ob.walls_from_chain(rows, cfg), spot, cfg)
        if sig:
            pending.append({"signal_date": d, "signal": dict(sig), "expiry": expiry.isoformat()})
    return closed


VARIANTS = {
    "A_live":        dict(),
    "R1_dte7":       dict(min_dte=7),
    "R2_hold3":      dict(max_hold_days=3),
    "R3_trail":      dict(_trail=True),
    "R1+R2":         dict(min_dte=7, max_hold_days=3),
    "R1+R3":         dict(min_dte=7, _trail=True),
    "R1+R2+R3":      dict(min_dte=7, max_hold_days=3, _trail=True),
}
# 0-2 DTE (owner 2026-11-23): enter only with 0-2 days to expiry; time stop disabled (-1) so the trade
# runs to target/stop/expiry instead of being closed on entry by the 1-DTE time stop.
VARIANTS_0_2 = {
    "D02_live":  dict(min_dte=0, max_dte=2, time_stop_dte=-1),
    "D02_trail": dict(min_dte=0, max_dte=2, time_stop_dte=-1, _trail=True),
}
# HOLD 0-2 days (owner 2026-11-23 clarified: holding period, not DTE): exit by day N if no target/stop.
VARIANTS_HOLD = {
    "H1_hold1": dict(max_hold_days=1),
    "H2_hold2": dict(max_hold_days=2),
}
if os.environ.get("RULES_SET") == "hold":
    VARIANTS = VARIANTS_HOLD
if os.environ.get("RULES_SET") == "0_2":
    VARIANTS = VARIANTS_0_2


def stats(tr):
    n = len(tr)
    if not n:
        return {"n": 0}
    p = [t["net_pnl"] for t in tr]
    w = [x for x in p if x > 0]
    l = [x for x in p if x <= 0]
    return {"n": n, "win%": round(100.0 * len(w) / n, 1), "avg": round(sum(p) / n),
            "avg_win": round(sum(w) / len(w)) if w else 0, "avg_loss": round(sum(l) / len(l)) if l else 0,
            "total": round(sum(p))}


def main():
    yahoo = pd.read_pickle(YAHOO)
    res = defaultdict(list)
    for sym in UNIVERSE:
        if not os.path.exists(os.path.join(KIT, sym + ".parquet")):
            print("skip (no kit data)", sym, flush=True)
            continue
        prov = KitProvider(module=KitModule(sym, yahoo))
        for name, kw in VARIANTS.items():
            kw = dict(kw)
            trail = kw.pop("_trail", False)
            cfg = ob.BacktestConfig(**kw)
            trades = backtest_symbol(prov, sym, START, END, cfg, trail=trail)
            for t in trades:
                t["_sym"] = sym
            res[name] += trades
        print("done", sym, {k: len(v) for k, v in res.items()}, flush=True)
        del prov
        gc.collect()
    out = {}
    for name, trades in res.items():
        is_ = [t for t in trades if ob._as_date(t["entry_date"]) < SPLIT]
        oos = [t for t in trades if ob._as_date(t["entry_date"]) >= SPLIT]
        out[name] = {"ALL": stats(trades), "IS_2021-23": stats(is_), "OOS_2024-26": stats(oos)}
    json.dump(out, open(os.path.join(HERE, os.environ.get("RULES_OUT", "results.json")), "w"), indent=1)
    for name, r in out.items():
        print("%-10s" % name, " | ".join("%s %s" % (k, v) for k, v in r.items()))


if __name__ == "__main__":
    main()
