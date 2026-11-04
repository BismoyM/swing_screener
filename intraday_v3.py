"""intraday_v3.py -- "open strength" intraday strategy (research candidate, NOT live).

2026-11-04 -- REFUTED on 4 years of data (research_lab/intraday_3y/v3_4y.py): 1,978 trades, 61.5% win,
-Rs3.35 lakh over 2022-11..2026-11; the 70%-win result below held only on its 6-month window.
Shadow crons stopped (owner-approved). Kept for reference; do not promote.

RULE (locked, as backtested in research_lab/intraday_hwr_meanrev/):
    At 10:15, rank the liquid NIFTY-500 universe by return since the 09:15 session open
    and buy the top TOP_K names. Each position is split in two tranches:
        * T1 tranche (SCALE_FRAC of the shares) exits at entry x (1 + 0.25 x prevRange)
        * runner  (the remainder) holds to the 15:15 square-off
        * both start with a stop at entry x (1 - 0.8 x prevRange), floored at -5%
        * WHEN THE T1 TRANCHE FILLS, THE RUNNER'S STOP MOVES TO BREAKEVEN
    `prevRange` is the prior session's (high - low) / close -- strictly no look-ahead.

The breakeven move is not a detail. Removing it drops the backtested win rate from
74.6% to 54.9% (research_lab/.../variants.py), because the runner otherwise gives back
the tranche-1 gain often enough to turn whole trades negative.

EVIDENCE (125 sessions, 2026-03-18..2026-09-18, after real charges + 0.03%/side slippage)
    win 74.59%, net +Rs62,371, gross +38.6 bps/trade vs a 12.0 bps round-trip hurdle
    equal-weight benchmark over the same window +1.1 bps  -> alpha +37.5 bps
    permutation test: 0 of 400 random-pick runs matched; +3.96 sd, p < 0.0025
    4/5 fixed-parameter walk-forward folds profitable; max drawdown -Rs19,735
    earns MORE when NIFTY falls (73.2% win, +Rs32,825) than when it rises -- not beta
    capacity: Rs2L is a median 0.11% of the entry bar's turnover (median bar Rs18.8 cr)
    slippage breakeven 0.20%/side, i.e. 6.7x the assumed 0.03%

HONEST CAVEATS -- read before enabling
    The day-bootstrap 95% CI on total net is [-Rs15,313 , +Rs138,687]: it INCLUDES ZERO.
    The signal is clearly informative; the size of the profit is not pinned down.
    122 trades over 125 sessions is a thin sample and only ~6 months of regime.
    The exact parameter cell was chosen after inspecting 1,728 configurations.

STATUS: this module is wired for shadow/forward-test only. It does NOT trade. The live
runner stays on SIGNAL_SOURCE = "v2". To promote it, see "PROMOTING THIS" at the bottom.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))

SETUP_PREFIX = "V3"
SETUP_TYPE = "V3:open_strength"

# ── the locked rule ────────────────────────────────────────────────────────────
DEC_BAR = time(10, 10)                      # the 10:10-10:15 bar; its CLOSE is 10:15
DECISION_WINDOW = (time(10, 15), time(10, 20))
TOP_K = 2
NOTIONAL = 200_000.0                        # total, split equally over the picks
T1_MULT = 0.25                              # target  = entry * (1 + 0.25 * prevRange)
STOP_MULT = 0.8                             # stop    = entry * (1 - 0.80 * prevRange)
SCALE_FRAC = 0.5                            # fraction sold at T1
DISASTER_STOP = 0.05                        # every trade carries at least a 5% hard stop
MARKET_GATE = False                         # deliberately none: it works in down markets

# ── universe filters (identical to the backtest's `tradeable`) ─────────────────
MIN_PRICE = 100.0
MIN_MED_5M_TURNOVER = 50e5                  # median 5-min turnover, prior 10 sessions
TURNOVER_LOOKBACK = 10
TURNOVER_MIN_SESS = 3
MAX_GAP = 0.20

SHADOW_LOG = os.path.expanduser("~/intraday_v3_shadow.jsonl")
# The square-off fill is the CLOSE of the bar that STARTS at 15:10 (i.e. the 15:15
# price). Bars are labelled by their start, so the filter below must be `<= 15:10`;
# using 15:15 would hold one extra bar and stop reproducing the backtest.
LAST_BAR = time(15, 10)


# ──────────────────────────────────────────────────────────────── features ────
def prior_session_stats(df: pd.DataFrame, day) -> Optional[Dict[str, float]]:
    """Prior session's close and range%, plus median 5-min turnover before `day`.

    prevRange = (high - low) / close of the PREVIOUS session. Uses only sessions
    strictly before `day`, so there is no look-ahead.
    """
    day = pd.Timestamp(day).normalize()
    past = df[df.index.normalize() < day]
    if past.empty:
        return None
    sessions = sorted(set(past.index.normalize()))
    if not sessions:
        return None
    prev = past[past.index.normalize() == sessions[-1]]
    if prev.empty:
        return None
    hi, lo = float(prev["High"].max()), float(prev["Low"].min())
    close = float(prev["Close"].iloc[-1])
    if close <= 0 or not np.isfinite(hi) or not np.isfinite(lo) or hi <= lo:
        return None

    look = sessions[-TURNOVER_LOOKBACK:]
    per = []
    for s in look:
        d = past[past.index.normalize() == s]
        if len(d):
            per.append(float((d["Close"] * d["Volume"]).mean()))
    if len(per) < TURNOVER_MIN_SESS:
        return None
    return {"prev_close": close, "prev_range": (hi - lo) / close,
            "med_turnover": float(np.median(per))}


def day_features(df: pd.DataFrame, day, prior: Dict[str, float]) -> Optional[Dict]:
    """Today's 09:15 open and the DEC_BAR close, plus the ranking signal."""
    day = pd.Timestamp(day).normalize()
    today = df[df.index.normalize() == day]
    if today.empty:
        return None
    first = today[today.index.time == time(9, 15)]
    dec = today[today.index.time == DEC_BAR]
    if first.empty or dec.empty:
        return None
    o0 = float(first["Open"].iloc[0])
    c = float(dec["Close"].iloc[0])
    if o0 <= 0 or c <= 0:
        return None
    return {"open": o0, "close": c, "ropen": c / o0 - 1.0,
            "gap": o0 / prior["prev_close"] - 1.0, **prior}


def levels(entry: float, prev_range: float) -> Dict[str, float]:
    """Target / stop for an entry price, exactly as backtested."""
    target = entry * (1.0 + T1_MULT * prev_range)
    stop = max(entry * (1.0 - STOP_MULT * prev_range), entry * (1.0 - DISASTER_STOP))
    return {"target": round(target, 2), "stop": round(stop, 2)}


def select(feats: Dict[str, Dict]) -> List[Dict]:
    """Liquidity/sanity filters, then rank by return-since-open, strongest first."""
    rows = []
    for sym, f in feats.items():
        if not f:
            continue
        if f["prev_close"] <= MIN_PRICE:
            continue
        if f["med_turnover"] < MIN_MED_5M_TURNOVER:
            continue
        if abs(f["gap"]) > MAX_GAP:
            continue
        if not np.isfinite(f["ropen"]) or f["prev_range"] <= 0:
            continue
        rows.append({"symbol": sym, "ropen": f["ropen"], "close": f["close"],
                     "prev_range": f["prev_range"],
                     "med_turnover": f["med_turnover"]})
    rows.sort(key=lambda r: -r["ropen"])
    return rows


# ───────────────────────────────────────────────────────────────── plumbing ────
def _bars_cache() -> Dict[str, pd.DataFrame]:
    """The rolling 5-min history written by intraday_v2.build_universe."""
    import pickle
    import intraday_v2
    with open(intraday_v2.BARS_CACHE, "rb") as fh:
        blob = pickle.load(fh)
    return blob.get("bars") or {}


def _fetch_today(symbols: List[str], now: datetime) -> Dict[str, pd.DataFrame]:
    import intraday_v2
    return intraday_v2.yahoo_5m(list(symbols), period="1d")


def evaluate(now: Optional[datetime] = None,
             today_bars: Optional[Dict[str, pd.DataFrame]] = None) -> Dict:
    """The 10:15 ranking. Read-only: no state, no orders, no logging."""
    now = now or datetime.now()
    day = pd.Timestamp(now.date())
    hist = _bars_cache()
    if not hist:
        return {"error": "no 5-min history cache (run: intraday_v2.py build_universe)"}

    import intraday_v2
    uni = intraday_v2.load_universe(now.date())
    symbols = uni["symbols"] if uni else sorted(hist)
    bars = today_bars if today_bars is not None else _fetch_today(symbols, now)

    feats = {}
    for s in symbols:
        h, t = hist.get(s), bars.get(s)
        if h is None or t is None or t.empty:
            continue
        prior = prior_session_stats(h, day)
        if prior is None:
            continue
        feats[s] = day_features(t, day, prior)
    ranked = select(feats)
    return {"date": day.date().isoformat(), "universe": len(symbols),
            "with_features": sum(1 for f in feats.values() if f),
            "ranked": ranked}


def _signal(rank: int, p: Dict, notional: float) -> Dict:
    """One pick -> the v2-compatible signal dict, plus the two-tranche plan."""
    entry = float(p["close"])
    lv = levels(entry, p["prev_range"])
    shares = int(notional / entry)
    sh1 = int(shares * SCALE_FRAC)
    return {
        "symbol": p["symbol"], "decision": "BUY NOW", "price": entry,
        "stop": lv["stop"], "target": lv["target"],
        "setup_type": SETUP_TYPE, "rank": rank,
        "decided_at": datetime.now().strftime("%H:%M:%S"),
        "entry_reason": (f"Open strength 10:15: {p['ropen']:+.2%} since 09:15 open, "
                         f"prevRange {p['prev_range']:.2%}, "
                         f"5m turnover Rs{p['med_turnover']/1e5:.0f}L"),
        # the scale-out plan -- a runner must honour all three fields
        "tranches": [
            {"role": "t1", "shares": sh1, "target": lv["target"], "stop": lv["stop"]},
            {"role": "runner", "shares": shares - sh1, "target": None,
             "stop": lv["stop"], "stop_to_breakeven_on_t1": True},
        ],
        "scale_frac": SCALE_FRAC,
        "breakeven_on_t1": True,
    }


def get_signals(now: Optional[datetime] = None, dry_run: bool = False) -> List[Dict]:
    """v2-compatible signal contract. Returns [] outside DECISION_WINDOW.

    NOTE: nothing consumes this yet -- the live runner is on SIGNAL_SOURCE="v2".
    It exists so promotion is a wiring change, not a rewrite.
    """
    now = now or datetime.now()
    if now.weekday() >= 5 or not (DECISION_WINDOW[0] <= now.time() < DECISION_WINDOW[1]):
        return []
    ev = evaluate(now)
    if ev.get("error"):
        logger.error("intraday_v3: %s", ev["error"])
        return []
    picks = ev["ranked"][:TOP_K]
    if not picks:
        return []
    per = NOTIONAL / len(picks)
    return [_signal(i, p, per) for i, p in enumerate(picks)]


# ──────────────────────────────────────────────── shadow / forward testing ────
def simulate_day(bars: pd.DataFrame, day, entry: float, target: float,
                 stop: float) -> Optional[Dict]:
    """Replay the exact scale-out rule over one session's bars after the entry.

    Conservative, matching the backtest: the stop is checked before the target within a
    bar and wins same-bar ties; a bar gapping through a level fills at that bar's OPEN;
    the runner's stop moves to breakeven once the T1 tranche fills.
    """
    day = pd.Timestamp(day).normalize()
    d = bars[(bars.index.normalize() == day) & (bars.index.time > DEC_BAR)
             & (bars.index.time <= LAST_BAR)]
    if d.empty:
        return None
    cur_stop, t1_done, px1, rest = stop, False, None, None
    for _, b in d.iterrows():
        h, l, o = float(b["High"]), float(b["Low"]), float(b["Open"])
        if l <= cur_stop:
            rest = o if o < cur_stop else cur_stop
            break
        if not t1_done and h >= target:
            px1 = o if o > target else target
            t1_done = True
            cur_stop = entry                      # runner to breakeven
    if rest is None:
        rest = float(d["Close"].iloc[-1])
    gross = (SCALE_FRAC * px1 + (1 - SCALE_FRAC) * rest) if t1_done else rest
    return {"t1_done": bool(t1_done), "px1": px1, "rest": float(rest),
            "gross_bps": 1e4 * (gross / entry - 1.0)}


def shadow_record(now: Optional[datetime] = None) -> Dict:
    """Append today's would-be picks to the shadow log. Opens no positions."""
    now = now or datetime.now()
    ev = evaluate(now)
    if ev.get("error"):
        return ev
    picks = ev["ranked"][:TOP_K]
    rec = {"date": ev["date"], "at": now.isoformat(timespec="seconds"),
           "universe": ev["universe"], "with_features": ev["with_features"],
           "picks": [{"symbol": p["symbol"], "entry": round(p["close"], 2),
                      "ropen": round(p["ropen"], 5),
                      "prev_range": round(p["prev_range"], 5),
                      **levels(p["close"], p["prev_range"])} for p in picks],
           "status": "recorded"}
    with open(SHADOW_LOG, "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    return rec


def shadow_evaluate(day=None) -> Dict:
    """After the close, score the day's recorded picks against the real bars."""
    day = pd.Timestamp(day or datetime.now().date()).normalize()
    key = day.date().isoformat()
    if not os.path.exists(SHADOW_LOG):
        return {"error": "no shadow log yet"}
    recs = [json.loads(x) for x in open(SHADOW_LOG) if x.strip()]
    todays = [r for r in recs if r.get("date") == key and r.get("status") == "recorded"]
    if not todays:
        return {"error": f"no recorded picks for {key}"}
    rec = todays[-1]
    syms = [p["symbol"] for p in rec["picks"]]
    if not syms:
        return {"date": key, "picks": 0, "note": "no picks that day"}
    bars = _fetch_today(syms, datetime.combine(day.date(), time(15, 30)))
    out = []
    for p in rec["picks"]:
        b = bars.get(p["symbol"])
        if b is None or b.empty:
            out.append({**p, "error": "no bars"})
            continue
        r = simulate_day(b, day, p["entry"], p["target"], p["stop"])
        out.append({**p, **(r or {"error": "no post-entry bars"})})
    scored = [o for o in out if "gross_bps" in o]
    summary = {"date": key, "picks": len(out), "scored": len(scored),
               "mean_gross_bps": round(float(np.mean([o["gross_bps"] for o in scored])), 1)
               if scored else None,
               "wins": sum(1 for o in scored if o["gross_bps"] > 12.0),
               "detail": out, "status": "evaluated"}
    with open(SHADOW_LOG, "a") as fh:
        fh.write(json.dumps(summary) + "\n")
    return summary


def shadow_stats() -> Dict:
    """Cumulative forward-test record. 12 bps is the round-trip cost hurdle at Rs1-2L."""
    if not os.path.exists(SHADOW_LOG):
        return {"sessions": 0}
    evs = [json.loads(x) for x in open(SHADOW_LOG) if x.strip()]
    evs = [e for e in evs if e.get("status") == "evaluated"]
    rows = [o for e in evs for o in e.get("detail", []) if "gross_bps" in o]
    if not rows:
        return {"sessions": len(evs), "trades": 0}
    g = np.array([r["gross_bps"] for r in rows])
    net = g - 12.0
    return {"sessions": len(evs), "trades": len(g),
            "mean_gross_bps": round(float(g.mean()), 1),
            "mean_net_bps": round(float(net.mean()), 1),
            "win_pct_net_of_costs": round(100.0 * float((net > 0).mean()), 2),
            "t_stat": round(float(net.mean() / (net.std(ddof=1) / np.sqrt(len(net)))), 2)
            if len(net) > 2 else None}


# PROMOTING THIS -------------------------------------------------------------
# Do NOT flip anything until the shadow record stands on its own. The backtest's
# confidence interval includes zero, so the only thing that settles it is new days.
# Suggested bar: >= 20 sessions, win_pct_net_of_costs >= 70, t_stat >= 2.
# Promotion is then a runner change (a `_run_v3_entries` path honouring "tranches":
# open both tranches, and call engine.update_stop(runner_id, entry) when the T1
# tranche closes at target) plus SIGNAL_SOURCE = "v3". SIGNAL_SOURCE is deliberately
# NOT in intraday_overrides.ALLOWED_PARAMS, so this can never be switched automatically.

def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="intraday_v3 open-strength (shadow only)")
    ap.add_argument("cmd", choices=["preview", "shadow", "evaluate", "stats", "signals"])
    ap.add_argument("--date", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "preview":
        ev = evaluate()
        if ev.get("error"):
            print(ev["error"])
            return 1
        print(f"{ev['date']}  universe {ev['universe']}, "
              f"with features {ev['with_features']}")
        for i, p in enumerate(ev["ranked"][:10]):
            lv = levels(p["close"], p["prev_range"])
            mark = "<= PICK" if i < TOP_K else ""
            print(f"  {i+1:2d}. {p['symbol']:<14} ropen {p['ropen']:+7.2%}  "
                  f"entry {p['close']:9.2f}  tgt {lv['target']:9.2f}  "
                  f"stop {lv['stop']:9.2f}  {mark}")
    elif a.cmd == "shadow":
        print(json.dumps(shadow_record(), indent=2))
    elif a.cmd == "evaluate":
        print(json.dumps(shadow_evaluate(a.date), indent=2)[:4000])
    elif a.cmd == "stats":
        print(json.dumps(shadow_stats(), indent=2))
    elif a.cmd == "signals":
        print(json.dumps(get_signals(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
