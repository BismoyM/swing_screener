"""
bmc_lib.py -- data layer, cost model and engine for the MONTHLY-expiry VRP iron condor
(research_lab/round3/banknifty_monthly_condor).

ai_assisted: true

WHAT THIS TESTS
  The paper-traded VRP-gated BANKNIFTY iron condor (vrp_lab/vrp_paper.py) on the instrument
  that exists today: BANKNIFTY has had MONTHLY expiries only since late 2024. In the weekly
  era (2021-2024) only each calendar month's monthly contract is used, so the backtest
  sees the same contract cycle that exists now. Optionally the same rule on NIFTY monthly.

LIVE RULE (vrp_paper.py, validated in research_lab/vrp_clean_check)
  * gate   : ATM implied vol of the traded expiry (calendar-day T) - 20-day realized vol of
             the index (trading-day annualisation) >= 5 vol points
  * shape  : short call / put nearest spot +/- 1.0 SD, long wings nearest a further 0.5 SD
             out (SD = S * IV * sqrt(DTE/365)); a strike that lands far from its SD target
             (> max(1.5 strike steps, 0.1 SD)) skips the trade (vrp_paper.py check)
  * stop   : loss >= 2 x credit, checked ONCE a day at the close, from the day after entry,
             never on expiry day
  * expiry : settled at the index's official close on expiry day (FSP)
  * entry  : same-day close (the live engine enters 14:40-15:10; settle = last-30-min VWAP)

DATA HYGIENE (ported from research_lab/vrp_clean_check/vcc_lib.py, which validated it)
  universe = settle > 0 & OI > 0. Per (date, expiry): no-arbitrage screen (static bounds,
  monotonic/vertical-spread bounds, convexity; tolerance 1 pt + 5% of price; greedy removal),
  put-call-parity screen (strike's PCP spot within 1% of the PCP forward). ENTRY legs and the
  ATM options must also have volume > 0 and OI > 0 that day (+ the minimum-volume rule of the
  config). Stop marks use settles that pass the no-arb + PCP screens (volume not required);
  a leg without a clean mark means no stop check that day (as in the validated engine).

CONTRACT RE-DATING
  NSE re-dated live contracts several times (expiry weekday changes 2024-03, 2025-01, 2025-09
  and holiday shifts, e.g. 2023-06-29 -> 2023-06-28). The data then shows one contract under
  two expiry labels. A label that stops trading before its expiry date and is succeeded,
  on the next trading days, by a label within 7 days of it is merged into the successor.

MONTHLY EXPIRY
  For each calendar month, the (re-dated) expiry with the longest listing history (earliest
  first trade date) -- the monthly/quarterly contract; weeklies are listed later.
"""
import math
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065
RV_LOOKBACK = 20
TD = 252

PCP_TOL = 0.01
LB_TOL = 0.003
ARB_ABS = 1.0
ARB_REL = 0.05
ATM_MAX_DIST = 0.01
TICK = 0.05


def iso(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def dte(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# --------------------------------------------------------------------------- Black-Scholes
# identical maths to swing_screener/options_chain.py (bs_price / implied_vol, bisection),
# copied so this folder never imports the live broker module.

def _ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(S, K, T, r, sigma, ot):
    if S <= 0 or K <= 0:
        return 0.0
    if T <= 0 or sigma <= 0:
        return max((S - K) if ot == "CE" else (K - S), 0.0)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if ot == "CE":
        return S * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * _ncdf(-d1)


def implied_vol(price, S, K, T, r, ot, lo=1e-4, hi=5.0, tol=1e-5, iters=100):
    if price is None or price <= 0 or S <= 0 or K <= 0 or T <= 0:
        return None
    intrinsic = max((S - K) if ot == "CE" else (K - S), 0.0)
    if price < intrinsic - 1e-6:
        return None
    lo_p = bs_price(S, K, T, r, lo, ot)
    hi_p = bs_price(S, K, T, r, hi, ot)
    if not (lo_p - tol <= price <= hi_p + tol):
        return None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        val = bs_price(S, K, T, r, mid, ot)
        if abs(val - price) < tol:
            return round(mid, 6)
        if val < price:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 6)


# --------------------------------------------------------------------------- costs
# Dated statutory schedule (gamma_lab/costs.py, corrected table) + two additions:
#   * STT on EXERCISED (in-the-money at expiry) long options, on intrinsic value, paid by
#     the holder: 0.125%; 0.15% from 2026-04-01
#   * option-sale STT 0.15% from 2026-04-01 (Budget 2026; gamma_lab/costs.py lists it as
#     reported-but-unverified -- applied here because it is the conservative direction)
# Cash-settled expiry: no order, so no brokerage / exchange fee / stamp on expiry legs.
BROKERAGE = 20.0
GST = 0.18
SCHEDULE = [
    ("1900-01-01", dict(stt_sell=0.000500, exch=0.000530, sebi=0.000001, stamp=0.000030, stt_ex=0.00125)),
    ("2023-04-01", dict(stt_sell=0.000625, exch=0.000500, sebi=0.000001, stamp=0.000030, stt_ex=0.00125)),
    ("2024-04-01", dict(stt_sell=0.000625, exch=0.000495, sebi=0.000001, stamp=0.000030, stt_ex=0.00125)),
    ("2024-10-01", dict(stt_sell=0.001000, exch=0.0003503, sebi=0.000001, stamp=0.000030, stt_ex=0.00125)),
    ("2026-04-01", dict(stt_sell=0.001500, exch=0.0003503, sebi=0.000001, stamp=0.000030, stt_ex=0.00150)),
]


def rates(d):
    out = SCHEDULE[0][1]
    for eff, r in SCHEDULE:
        if d >= eff:
            out = r
    return out


def order_charges(price, units, d, side):
    """All-in charges of ONE executed option order (price = fill price per unit)."""
    r = rates(d)
    val = max(price, 0.0) * units
    exch = r["exch"] * val
    sebi = r["sebi"] * val
    stt = r["stt_sell"] * val if side == "SELL" else 0.0
    stamp = r["stamp"] * val if side == "BUY" else 0.0
    return BROKERAGE + exch + sebi + stt + stamp + GST * (BROKERAGE + exch + sebi)


def exercise_charges(intrinsic, units, d, is_long):
    """Cash-settled expiry: STT on exercised long in-the-money options only."""
    if not is_long or intrinsic <= 0:
        return 0.0
    return rates(d)["stt_ex"] * intrinsic * units


def slip_fill(px, slip_pct, side):
    """Adverse fill: slip_pct % of premium, at least one tick (0.05)."""
    s = max(px * slip_pct / 100.0, TICK)
    return px + s if side == "BUY" else max(px - s, 0.0)


# --------------------------------------------------------------------------- no-arbitrage
# (verbatim logic of vcc_lib._violations / noarb_ok)

def _violations(k, x, disc, sgn):
    n = len(k)
    cnt = np.zeros(n)
    tot = 0
    if n >= 2:
        dk = np.diff(k)
        dx = np.diff(x)
        tol2 = ARB_ABS + ARB_REL * np.maximum(x[:-1], x[1:])
        bad2 = (sgn * dx > tol2) | ((-sgn * dx - dk * disc) > tol2)
        cnt[:-1] += bad2
        cnt[1:] += bad2
        tot += int(bad2.sum())
    if n >= 3:
        w = (k[2:] - k[1:-1]) / (k[2:] - k[:-2])
        conv = (x[1:-1] - (w * x[:-2] + (1 - w) * x[2:])) > (ARB_ABS + ARB_REL * x[1:-1])
        cnt[:-2] += conv
        cnt[1:-1] += conv
        cnt[2:] += conv
        tot += int(conv.sum())
    return cnt, tot


def noarb_ok(K, X, V, S, disc, is_call):
    n = len(K)
    ok = np.ones(n, dtype=bool)
    if n == 0:
        return ok
    if is_call:
        lb = np.maximum(S - K * disc, 0.0) - LB_TOL * S
        ub = np.full(n, S)
    else:
        lb = np.maximum(K * disc - S, 0.0) - LB_TOL * S
        ub = K * disc
    ok &= (X >= lb) & (X <= ub + 1e-9)
    sgn = 1.0 if is_call else -1.0
    for _ in range(n):
        idx = np.flatnonzero(ok)
        if len(idx) < 2:
            break
        cnt, tot = _violations(K[idx], X[idx], disc, sgn)
        if tot == 0:
            break
        cand = np.flatnonzero(cnt == cnt.max())
        if len(cand) > 1:
            v = V[idx[cand]]
            cand = cand[v == v.min()]
        if len(cand) > 1:
            left = []
            for j in cand:
                keep = np.delete(idx, j)
                left.append(_violations(K[keep], X[keep], disc, sgn)[1])
            left = np.array(left)
            cand = cand[left == left.min()]
        ok[idx[cand[0]]] = False
    return ok


def _nearest(ks, target):
    return float(ks[int(np.argmin(np.abs(ks - target)))])


def _beyond(ks, ref, target, direction):
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[int(np.argmin(np.abs(cand - target)))])


# --------------------------------------------------------------------------- data

def redate_map(first, last, data_end, trade_dates):
    """first/last: {expiry: first/last trade date}. Returns {old_label: final_label}."""
    nxt = {}
    td = sorted(trade_dates)
    pos = {d: i for i, d in enumerate(td)}
    exps = sorted(first)
    for e in exps:
        L = last[e]
        if L >= e or L >= data_end:
            continue                                # traded to expiry (or to data end)
        i = pos.get(L)
        if i is None or i + 1 >= len(td):
            continue
        nd = td[i + 1]                              # next trading day after the label died
        cands = [e2 for e2 in exps if e2 != e and abs(dte(e, e2)) <= 7
                 and first[e2] > L and first[e2] <= nd]
        if cands:
            nxt[e] = min(cands, key=lambda x: (first[x], abs(dte(e, x))))
    out = {}
    for e in nxt:
        f, seen = e, set()
        while f in nxt and f not in seen:
            seen.add(f)
            f = nxt[f]
        out[e] = f
    return out


class MonthlyData:
    """Front-monthly option chain of one index + its spot / RV / FSP."""

    def __init__(self, sym):
        self.sym = sym
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"),
                            columns=["trade_date", "symbol", "close", "close_source"])
        u = u[u["symbol"] == sym].copy()
        u["d"] = u["trade_date"].map(iso)
        u = u.sort_values("d").drop_duplicates("d")
        close = u.set_index("d")["close"].astype(float)
        lr = np.log(close / close.shift(1))
        self.spot = close.to_dict()
        self.rv = (lr.rolling(RV_LOOKBACK).std() * math.sqrt(TD)).to_dict()
        self.close_source = u.set_index("d")["close_source"].to_dict()

        df = pd.read_parquet(os.path.join(PARQUET, "by_symbol", f"{sym}.parquet"),
                             columns=["trade_date", "expiry", "strike", "option_type", "settle",
                                      "volume_lots", "oi_shares", "lot_size"])
        df = df[df["option_type"].isin(["CE", "PE"])]
        df = df.rename(columns={"trade_date": "d", "expiry": "e"})
        all_dates = sorted(df["d"].unique())
        self.data_end = all_dates[-1]
        g = df.groupby("e")["d"].agg(["min", "max"])
        self.redate = redate_map(g["min"].to_dict(), g["max"].to_dict(), self.data_end, all_dates)
        if self.redate:
            df["e"] = df["e"].map(lambda x: self.redate.get(x, x))
        g = df.groupby("e")["d"].agg(["min", "max"])
        first = g["min"].to_dict()
        # monthly expiry per calendar month = the label listed longest before its expiry
        # (max lead = expiry - first trade date; ties -> the later date). Monthlies are
        # listed ~3 months ahead, weeklies later.
        bym = {}
        for e, f in first.items():
            key = (dte(f, e), e)
            ym = e[:7]
            if ym not in bym or key > bym[ym][0]:
                bym[ym] = (key, e)
        self.monthly = sorted(v[1] for v in bym.values())
        self.first_trade = first
        mset = set(self.monthly)
        df = df[df["e"].isin(mset)]
        # front monthly for every trade date = nearest monthly expiry >= d
        mon = np.array(self.monthly)
        dd = np.array(all_dates)
        j = np.searchsorted(mon, dd, side="left")
        front = {d: (mon[k] if k < len(mon) else None) for d, k in zip(dd, j)}
        self.front = front
        df = df[df["e"].values == np.array([front[x] for x in df["d"].values], dtype=object)]
        # FSP: expiring contracts' settle on expiry day (constant across strikes)
        ex = df[(df["d"] == df["e"]) & (df["settle"] > 0)]
        self.fsp = ex.groupby("e")["settle"].median().to_dict()
        df = df[(df["settle"] > 0) & (df["oi_shares"].fillna(0) > 0)].copy()
        df["volume_lots"] = df["volume_lots"].fillna(0.0)
        # if a re-dated contract shows the same (d, strike, type) twice, keep the higher OI
        df = df.sort_values("oi_shares").drop_duplicates(["d", "e", "strike", "option_type"], keep="last")
        df["o"] = (df["option_type"] == "PE").astype(np.int8)
        df = df.sort_values(["d", "e", "o", "strike"], kind="mergesort").reset_index(drop=True)
        self.K = df["strike"].to_numpy(float)
        self.X = df["settle"].to_numpy(float)
        self.V = df["volume_lots"].to_numpy(float)
        self.OI = df["oi_shares"].to_numpy(float)
        self.LOT = df["lot_size"].to_numpy(float)
        grp = df.groupby(["d", "e", "o"], sort=False).indices
        self.idx = {k: (int(v[0]), int(v[-1]) + 1) for k, v in grp.items()}
        self.dates = sorted(d for d in all_dates if d in self.spot)
        self._clean = {}
        # lot-size repair: some quarterly-month contracts carry a wrong lot_size in the data
        # (BANKNIFTY 2023-09/12 show 5 instead of 15, NIFTY quarterlies 25 instead of 50).
        # A monthly whose lot differs from BOTH neighbouring monthlies, which agree with each
        # other, takes the neighbours' lot. Genuine lot changes (neighbours differ) are kept.
        lot_e = df.groupby("e")["lot_size"].median().to_dict()
        es = [e for e in self.monthly if e in lot_e]
        self.lot_fix = {}
        for a, b, c in zip(es, es[1:], es[2:]):
            if lot_e[b] != lot_e[a] and lot_e[b] != lot_e[c] and lot_e[a] == lot_e[c]:
                self.lot_fix[b] = float(lot_e[a])
        self.lot_e = lot_e

    def lot_for(self, e, reported):
        return self.lot_fix.get(e, float(reported))

    # ------------------------------------------------------------------ raw access
    def arrays(self, d, e, o):
        r = self.idx.get((d, e, o))
        if r is None:
            z = np.array([])
            return z, z, z, z, z
        s0, s1 = r
        return self.K[s0:s1], self.X[s0:s1], self.V[s0:s1], self.OI[s0:s1], self.LOT[s0:s1]

    def clean(self, d, e):
        key = (d, e)
        c = self._clean.get(key)
        if c is not None:
            return c
        S = float(self.spot[d])
        T = max(dte(d, e), 1) / 365.0
        disc = math.exp(-RATE * T)
        kc, xc, vc, oc, lc = self.arrays(d, e, 0)
        kp, xp, vp, op, lp = self.arrays(d, e, 1)
        okc = noarb_ok(kc, xc, vc, S, disc, True)
        okp = noarb_ok(kp, xp, vp, S, disc, False)
        common, ic, ip = np.intersect1d(kc, kp, return_indices=True)
        simp = xc[ic] - xp[ip] + common * disc
        F = np.nan
        if len(common):
            liq = (vc[ic] > 0) & (vp[ip] > 0)
            base = np.flatnonzero(liq) if liq.sum() >= 3 else np.arange(len(common))
            cp = np.abs(xc[ic] - xp[ip])[base]
            sel = base[np.argsort(cp, kind="mergesort")[:5]]
            F = float(np.median(simp[sel]))
        dev = simp / F - 1.0 if np.isfinite(F) else np.full(len(common), np.nan)
        devc = np.full(len(kc), np.nan)
        devp = np.full(len(kp), np.nan)
        devc[ic] = dev
        devp[ip] = dev
        pcpc = np.abs(devc) <= PCP_TOL
        pcpp = np.abs(devp) <= PCP_TOL
        c = dict(S=S, T=T, F=F, kc=kc, xc=xc, vc=vc, oc=oc, lc=lc, kp=kp, xp=xp, vp=vp, op=op, lp=lp)
        c["trc"] = okc & pcpc & (vc > 0) & (oc > 0)
        c["trp"] = okp & pcpp & (vp > 0) & (op > 0)
        c["mkc"] = okc & (pcpc | np.isnan(devc))
        c["mkp"] = okp & (pcpp | np.isnan(devp))
        c["pcpc"], c["pcpp"] = pcpc, pcpp
        self._clean[key] = c
        return c

    def leg(self, d, e, k, o):
        """(price, volume_lots, oi, lot, tradable, markable) of a strike or None."""
        c = self.clean(d, e)
        sfx = "c" if o == 0 else "p"
        ks = c["k" + sfx]
        j = np.searchsorted(ks, k)
        if j >= len(ks) or ks[j] != k:
            return None
        return (float(c["x" + sfx][j]), float(c["v" + sfx][j]), float(c["o" + sfx][j]),
                float(c["l" + sfx][j]), bool(c["tr" + sfx][j]), bool(c["mk" + sfx][j]))

    def mark(self, d, e, k, o):
        lg = self.leg(d, e, k, o)
        return lg[0] if lg is not None and lg[5] else None

    def atm(self, d, e):
        """Clean ATM IV of (d, e): mean CE/PE IV at the clean tradable strike nearest spot."""
        c = self.clean(d, e)
        S, T = c["S"], c["T"]
        ks = np.intersect1d(c["kc"][c["trc"]], c["kp"][c["trp"]])
        if len(ks) == 0:
            return None
        k = _nearest(ks, S)
        if abs(k / S - 1.0) > ATM_MAX_DIST:
            return None
        ivs = []
        for o, ot in ((0, "CE"), (1, "PE")):
            iv = implied_vol(self.leg(d, e, k, o)[0], S, k, T, RATE, ot)
            if iv is not None:
                ivs.append(iv)
        return (float(np.mean(ivs)), k) if ivs else None

    def strike_step(self, d, e):
        c = self.clean(d, e)
        ks = np.union1d(c["kc"], c["kp"])
        if len(ks) < 2:
            return None
        S = c["S"]
        near = ks[np.abs(ks - S) <= 0.1 * S]
        if len(near) < 2:
            near = ks
        return float(np.min(np.diff(near)))

    def build(self, d, e, S, sd, short_sd, wing_sd, min_vol, min_oi_lots=0.0):
        """vcc_lib.build_clean + vrp_paper.py target-distance check + liquidity rule
        (volume >= min_vol lots and OI >= min_oi_lots lots on the entry day).
        Returns ([(k, o, side), ...], reason)."""
        c = self.clean(d, e)
        pcp_strikes = np.intersect1d(c["kc"][c["pcpc"]], c["kp"][c["pcpp"]])
        if len(pcp_strikes) < 5:
            return None, "chain<5 pcp strikes"
        lotc = np.array([self.lot_for(e, x) for x in c["lc"]]) if len(c["lc"]) else c["lc"]
        lotp = np.array([self.lot_for(e, x) for x in c["lp"]]) if len(c["lp"]) else c["lp"]
        trc = c["trc"] & (c["vc"] >= min_vol) & (c["oc"] >= min_oi_lots * lotc)
        trp = c["trp"] & (c["vp"] >= min_vol) & (c["op"] >= min_oi_lots * lotp)
        cc, cp = c["kc"][trc], c["kp"][trp]
        if len(cc) == 0 or len(cp) == 0:
            return None, "no tradable strikes"
        tc, tp = S + short_sd * sd, S - short_sd * sd
        kcs, kps = _nearest(cc, tc), _nearest(cp, tp)
        if kcs <= S or kps >= S or kcs == kps:
            return None, "short strikes too close"
        twc, twp = kcs + wing_sd * sd, kps - wing_sd * sd
        kcw, kpw = _beyond(cc, kcs, twc, +1), _beyond(cp, kps, twp, -1)
        if kcw is None or kpw is None:
            return None, "no wing strike"
        step = self.strike_step(d, e) or 100.0
        tol = max(1.5 * step, 0.1 * sd)
        for k, t in ((kcs, tc), (kps, tp), (kcw, twc), (kpw, twp)):
            if abs(k - t) > tol:
                return None, "strike far from target"
        return [(kcs, 0, -1), (kps, 1, -1), (kcw, 0, +1), (kpw, 1, +1)], None

    def settlement(self, e, d):
        """Underlying value used to settle legs of expiry e (first seen on day d >= e)."""
        if e in self.fsp:
            return float(self.fsp[e]), "fsp"
        if e in self.spot:
            return float(self.spot[e]), "panel"
        return float(self.spot[d]), "panel_next"
