"""
indep_engine_review0.py -- reviewer's INDEPENDENT re-implementation (ai_assisted: true) of the
live VRP condor, written from vrp_lab/vrp_backtest.py's rules without using vcc_lib, with a
DIFFERENT definition of a clean print, to cross-check the retest's variants 1 / 2 / 3.

  good print (entry legs, ATM gate) =  settle>0, OI>0, volume >= MINV lots,
                                       |settle - close| <= 0.05  (settle is the traded close,
                                       not NSE's theoretical price), low <= settle <= high.
  mode raw   : original universe (settle>0 & OI>0), as vrp_backtest.py
  mode good  : ATM strike = nearest strike whose CE and PE are both good (within 1% of S);
               each leg chosen among strikes whose leg-type print is good.
  settle     : 'panel' (original) or 'fsp' (expiring contracts' settle on expiry day).
  lag        : 0 same-day fill; 1 fill at next session's settle (legs fixed on signal day).
  window_at  : for lag 1, apply the 2-8 DTE window at the 'fill' day (retest variant 3) or at
               the 'signal' day (same signals as same-day; fill only if expiry not reached).
  stops      : checked on each later day's settle marks (all 4 legs present), filled at the
               same marks (lag 0, as original).
Read-only; prints to stdout.
"""
import os
import sys
import math
from datetime import date

import numpy as np
import pandas as pd

SS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SS)
from options_chain import implied_vol                       # noqa: E402
from gamma_lab.costs import option_charges, apply_slippage   # noqa: E402

P = os.path.expanduser("~/gamma_lab_data/parquet")
RATE, RVN, TD = 0.065, 20, 252
SPLITS = {"IS": ("2021-01-01", "2024-01-01"), "OOS": ("2024-01-01", "2026-09-19")}


def dte(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


class Book:
    def __init__(self, sym):
        u = pd.read_parquet(os.path.join(P, "underlying_panel.parquet"))
        u = u[u.symbol == sym].copy()
        u["d"] = u.trade_date.astype(str).str[:10]
        u = u.sort_values("d").drop_duplicates("d")
        c = u.set_index("d")["close"].astype(float)
        self.spot = c.to_dict()
        self.rv = (np.log(c / c.shift(1)).rolling(RVN).std() * math.sqrt(TD)).to_dict()
        df = pd.read_parquet(os.path.join(P, "by_symbol", f"{sym}.parquet"),
                             columns=["trade_date", "expiry", "strike", "option_type", "settle", "close",
                                      "high", "low", "volume_lots", "oi_shares", "lot_size"])
        df = df[df.option_type.isin(["CE", "PE"])].copy()
        df["d"] = df.trade_date.astype(str).str[:10]
        df["e"] = df.expiry.astype(str).str[:10]
        df["settle"] = df.settle.astype(float)
        df["oi_shares"] = df.oi_shares.fillna(0).astype(float)
        df["volume_lots"] = df.volume_lots.fillna(0).astype(float)
        exp_rows = df[(df.d == df.e) & (df.settle > 0)]
        self.fsp = exp_rows.groupby("e")["settle"].median().to_dict()
        df = df[(df.settle > 0) & (df.oi_shares > 0)]
        self.lot = int(df.lot_size.dropna().mode().iloc[0])
        self.q = {}
        for d, e, k, o, s, cl, hi, lo, v in zip(df.d.values, df.e.values, df.strike.values.astype(float),
                                                 df.option_type.values, df.settle.values, df.close.values,
                                                 df.high.values, df.low.values, df.volume_lots.values):
            self.q[(d, e, k, o)] = (float(s), float(cl) if cl == cl else np.nan,
                                    float(hi) if hi == hi else np.nan, float(lo) if lo == lo else np.nan, float(v))
        both = df.groupby(["d", "e", "strike"])["option_type"].nunique()
        self.chain = {}
        for (d, e, k), n in both.items():
            if n >= 2:
                self.chain.setdefault((d, e), []).append(float(k))
        for key in self.chain:
            self.chain[key].sort()
        self.strikes = {}
        for (d, e, k, o) in self.q:
            self.strikes.setdefault((d, e, o), []).append(k)
        for key in self.strikes:
            self.strikes[key].sort()
        od = {d for (d, e) in self.chain}
        self.dates = sorted(d for d in self.spot if d in od)
        self.exps = {}
        for (d, e) in self.chain:
            self.exps.setdefault(d, []).append(e)

    def good(self, d, e, k, o, minv):
        r = self.q.get((d, e, k, o))
        if r is None:
            return False
        s, cl, hi, lo, v = r
        return (v >= minv and np.isfinite(cl) and abs(s - cl) <= 0.051
                and np.isfinite(hi) and np.isfinite(lo) and lo - 0.051 <= s <= hi + 0.051)

    def px(self, d, e, k, o):
        r = self.q.get((d, e, k, o))
        return None if r is None else r[0]


def nearest(ks, t):
    return min(ks, key=lambda k: abs(k - t))


def beyond(ks, ref, t, dr):
    c = [k for k in ks if (k - ref) * dr > 0]
    return min(c, key=lambda k: abs(k - t)) if c else None


def run(B, split, mode="raw", settle="panel", lag=0, window_at="fill", minv=1, vrp_min=0.05, sd_at="fill"):
    a, z = SPLITS[split]
    dates = [d for d in B.dates if a <= d < z]
    trades, pos, pend = [], None, None
    meta = dict(signals=0, filled=0, failed=0)

    def atm(d, e, S, T):
        ks = B.chain.get((d, e), [])
        if mode == "good":
            ks = [k for k in ks if B.good(d, e, k, "CE", minv) and B.good(d, e, k, "PE", minv)]
        if not ks:
            return None
        k = nearest(ks, S)
        if mode == "good" and abs(k / S - 1) > 0.01:
            return None
        ivs = [implied_vol(B.px(d, e, k, o), S, k, T, RATE, o) for o in ("CE", "PE")]
        ivs = [v for v in ivs if v]
        return (float(np.mean(ivs)), k) if ivs else None

    def legs_for(d, e, S, sd):
        ch = B.chain.get((d, e), [])
        if len(ch) < 5:
            return None
        if mode == "good":
            kc = [k for k in B.strikes.get((d, e, "CE"), []) if B.good(d, e, k, "CE", minv)]
            kp = [k for k in B.strikes.get((d, e, "PE"), []) if B.good(d, e, k, "PE", minv)]
        else:
            kc = kp = ch
        if not kc or not kp:
            return None
        kcs, kps = nearest(kc, S + sd), nearest(kp, S - sd)
        if kcs <= S or kps >= S or kcs == kps:
            return None
        kcw, kpw = beyond(kc, kcs, kcs + 0.5 * sd, +1), beyond(kp, kps, kps - 0.5 * sd, -1)
        if kcw is None or kpw is None:
            return None
        return [(kcs, "CE", -1), (kps, "PE", -1), (kcw, "CE", +1), (kpw, "PE", +1)]

    def opn(d, e, legs, info):
        out = []
        for k, o, s in legs:
            p = B.px(d, e, k, o)
            if p is None or p <= 0:
                return None
            if mode == "good" and not B.good(d, e, k, o, minv):
                return None
            out.append((k, o, s, p))
        cr = sum(-s * apply_slippage(p, 1.0, "SELL" if s < 0 else "BUY") for k, o, s, p in out)
        w = max(out[2][0] - out[0][0], out[1][0] - out[3][0])
        if cr <= 0 or w <= cr:
            return None
        lots = max(1, round(5000.0 / ((w - cr) * B.lot)))
        return dict(entry=d, e=e, legs=out, cr=cr, units=lots * B.lot, mlu=w - cr, **info)

    def close(p, d, xs, reason):
        g = ch = 0.0
        for (k, o, s, ep), x in zip(p["legs"], xs):
            ef = apply_slippage(ep, 1.0, "SELL" if s < 0 else "BUY")
            xf = apply_slippage(x, 1.0, "BUY" if s < 0 else "SELL")
            g += s * (xf - ef) * p["units"]
            ch += option_charges(ep, x, p["units"], p["entry"], d, side="SELL" if s < 0 else "BUY")["total"]
        trades.append(dict(split=split, signal=p["signal"], entry=p["entry"], exit=d, e=p["e"], reason=reason,
                           cr=round(p["cr"], 2), units=p["units"], net=round(g - ch, 0), vrp=round(p["vrp"], 4)))

    for i, d in enumerate(dates):
        if pend is not None:
            sig_d, e, legs, info = pend
            pend = None
            if d >= e:
                pos = None
                meta["failed"] += 1
            else:
                pos = opn(d, e, legs, info)
                meta["filled" if pos else "failed"] += 1
        if pos is not None and pos["entry"] < d:
            e = pos["e"]
            if d >= e:
                ST = B.fsp.get(e) if settle == "fsp" else None
                if ST is None:
                    ST = B.spot.get(e, B.spot[d])
                close(pos, d, [max(ST - k, 0.0) if o == "CE" else max(k - ST, 0.0) for k, o, s, p in pos["legs"]],
                      "expiry")
                pos = None
            else:
                cur = [B.px(d, e, k, o) for k, o, s, p in pos["legs"]]
                if all(c is not None for c in cur):
                    cost = sum(-s * c for (k, o, s, p), c in zip(pos["legs"], cur))
                    if cost - pos["cr"] >= 2.0 * pos["cr"]:
                        close(pos, d, cur, "stop")
                        pos = None
        if pos is None and pend is None:
            if lag == 1 and i + 1 >= len(dates):
                continue
            dfill = d if lag == 0 else dates[i + 1]
            dwin = dfill if window_at == "fill" else d
            cands = sorted((e for e in B.exps.get(d, []) if 2 <= dte(dwin, e) <= 8), key=lambda e: dte(dwin, e))
            if not cands:
                continue
            e = cands[0]
            S = float(B.spot[d])
            T = max(dte(d, e), 1) / 365.0
            at = atm(d, e, S, T)
            if at is None:
                continue
            rv = B.rv.get(d, np.nan)
            if not np.isfinite(rv) or at[0] - rv < vrp_min:
                continue
            sd = S * at[0] * math.sqrt(max(dte(dfill if sd_at == "fill" else d, e), 1) / 365.0)
            legs = legs_for(d, e, S, sd)
            if legs is None:
                continue
            if any(B.px(d, e, k, o) is None for k, o, s in legs):
                continue
            info = dict(signal=d, vrp=at[0] - rv)
            meta["signals"] += 1
            if lag == 0:
                pos = opn(d, e, legs, info)
                meta["filled" if pos else "failed"] += 1
            else:
                pend = (d, e, legs, info)
    t = pd.DataFrame(trades)
    t.attrs["meta"] = meta
    return t


def pf(t):
    if t.empty:
        return float("nan")
    w, l_ = t.loc[t.net > 0, "net"].sum(), -t.loc[t.net < 0, "net"].sum()
    return round(w / l_, 2) if l_ > 0 else float("inf")


if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "BANKNIFTY"
    B = Book(sym)
    print(f"{sym}: lot {B.lot}, dates {len(B.dates)}, fsp {len(B.fsp)}")
    configs = [
        ("raw/panel lag0  (= original)", dict(mode="raw", settle="panel")),
        ("raw/fsp   lag0", dict(mode="raw", settle="fsp")),
        ("good v>=1    /fsp lag0", dict(mode="good", settle="fsp", minv=1)),
        ("good v>=100  /fsp lag0", dict(mode="good", settle="fsp", minv=100)),
        ("good v>=1000 /fsp lag0", dict(mode="good", settle="fsp", minv=1000)),
        ("good v>=1 /fsp lag1 window@fill  (~variant 3)", dict(mode="good", settle="fsp", minv=1, lag=1, window_at="fill")),
        ("good v>=1 /fsp lag1 window@signal (same signals)", dict(mode="good", settle="fsp", minv=1, lag=1, window_at="signal")),
        ("good v>=1 /fsp lag1 same signals+SAME LEGS", dict(mode="good", settle="fsp", minv=1, lag=1, window_at="signal", sd_at="signal")),
        ("good v>=1 /fsp lag1 window@fill, legs sd@signal", dict(mode="good", settle="fsp", minv=1, lag=1, window_at="fill", sd_at="signal")),
    ]
    out = {}
    for name, cfg in configs:
        line = f"{name:<50}"
        for sp in ("IS", "OOS"):
            t = run(B, sp, **cfg)
            out[(name, sp)] = t
            m = t.attrs["meta"]
            line += (f" | {sp} n={len(t):>3} PF={pf(t):<5} net={int(t.net.sum()) if len(t) else 0:>8,} "
                     f"sig/fill/fail={m['signals']}/{m['filled']}/{m['failed']}")
        print(line, flush=True)
    # trade-level comparison of same-signal t+1 vs same-day (good v>=1 / fsp)
    for sp in ("IS", "OOS"):
        a0 = out[("good v>=1    /fsp lag0", sp)].set_index("signal")
        a1 = out[("good v>=1 /fsp lag1 same signals+SAME LEGS", sp)].set_index("signal")
        com = a0.index.intersection(a1.index)
        print(f"{sp}: same-day trades {len(a0)}, t+1 same-signal SAME-LEG trades {len(a1)}, common signal days {len(com)}; "
              f"on common days net same-day {int(a0.loc[com, 'net'].sum()):,} vs t+1 {int(a1.loc[com, 'net'].sum()):,}")
    dirn = os.path.dirname(os.path.abspath(__file__))
    pd.concat([t.assign(cfg=n) for (n, sp), t in out.items() if len(t)]).to_csv(
        os.path.join(dirn, f"indep_trades_{sym}_review0.csv"), index=False)
