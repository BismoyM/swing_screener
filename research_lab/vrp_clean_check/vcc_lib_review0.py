"""
vcc_lib.py -- data layer + engine for the VRP-condor bad-print check
(research_lab/vrp_clean_check).

ai_assisted: true

WHAT THIS IS
  A re-implementation of vrp_lab/vrp_backtest.py's iron condor (VRP gate, nearest expiry
  with 2-8 calendar days, short strikes nearest spot +/- 1.0 SD, wings nearest a further
  0.5 SD out, stop at a loss of 2x credit, hold to expiry, 1% adverse slippage per fill,
  gamma_lab.costs.option_charges, risk_rs=5000 with the original's mode-lot sizing) that

    * in RAW mode reproduces the original trade list exactly (checked in vcc_run.py), and
      additionally records a daily mark-to-market P&L so a daily Sharpe can be computed;
    * in CLEAN mode takes the ATM IV and/or every leg price from a CLEANED chain.

CLEANING (per trade date d, expiry e; universe = settle>0 & OI>0, the original's universe)
  1. No-arbitrage, per option type over ALL strikes of (d, e):
       static  : intrinsic lower bound (tolerance 0.3% of spot), C <= S, P <= K*exp(-rT)
       pairwise: monotonic in strike, vertical-spread <= dK*exp(-rT)
       triples : butterfly (convexity) >= 0
     pair/triple tolerance = 1.0 pt + 5% of price (calibrated in explore_noarb.out: at this
     level prints of >1k-lot strikes are flagged <=0.05% of the time, i.e. 30-minute-VWAP
     asynchrony between strikes is not mistaken for a bad print; 2% is run as a sensitivity).  Violators are
     removed greedily (most violations first; ties -> the removal that leaves the fewest
     violations, then the lower-volume print).
  2. Put-call parity: for every strike with both CE and PE, S_imp = C - P + K*exp(-rT).
     Forward F = median S_imp of the (up to) 5 strikes with the smallest |C-P| among strikes
     traded on both sides.  A strike whose S_imp is > 1% off F is rejected (both its CE & PE).
  3. Liquidity: every ENTRY leg and both ATM options must have volume>0 and OI>0 that day.
  ATM IV (clean) = mean CE/PE IV (options_chain.implied_vol, spot = panel close as in the
  original) at the clean strike nearest spot, which must lie within 1% of spot.
  Marks for stops/MTM (clean) = settles passing 1 and 2 (volume not required); a leg
  without a clean mark is treated like a missing price in the original (no stop check).

EXPIRY SETTLEMENT
  'panel' = underlying_panel close on the expiry day (what the original does; for 2021-23
  that close is itself a put-call-parity reconstruction, not a published print);
  'fsp'   = the index final settlement price, read from the expiring contracts' settle on
  expiry day (constant across strikes; equals the published close 2024+).
"""
import os
import sys
import math
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.dirname(os.path.dirname(HERE))                  # swing_screener/
if SS not in sys.path:
    sys.path.insert(0, SS)

from options_chain import implied_vol, bs_price              # noqa: E402  same IV as original
from gamma_lab.costs import option_charges, apply_slippage    # noqa: E402

PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065
RV_LOOKBACK = 20
TD = 252
SPLITS = {"IS": ("2021-01-01", "2024-01-01"), "OOS": ("2024-01-01", "2026-09-19")}

PCP_TOL = 0.01          # reject strike if PCP-implied spot is > 1% off the PCP forward
LB_TOL = 0.003          # static lower-bound tolerance (fraction of spot)
ARB_ABS = 1.0           # pair/triple tolerance, points ...
ARB_REL = 0.05          # ... + fraction of price (sensitivity: 0.02)
ATM_MAX_DIST = 0.01     # clean ATM strike must be within 1% of spot

BASE_CFG = dict(vrp_min=0.05, stop_mult=2.0, slip=1.0, risk_rs=5000.0, short_sd=1.0,
                wing_sd=0.5, dte_min=2, dte_max=8,
                gate_src="raw", leg_src="raw", settle_src="panel", entry_lag=0, stop_lag=0,
                rebuild_at_fill=False)


def iso(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def dte(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _nearest(ks, target):
    return float(ks[int(np.argmin(np.abs(ks - target)))])


def _beyond(ks, ref, target, direction):
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[int(np.argmin(np.abs(cand - target)))])


# --------------------------------------------------------------------------- no-arbitrage

def _violations(k, x, disc, sgn, tol_abs=None, tol_rel=None):
    """Per-point violation counts for an active, strike-sorted chain (pairs + triples)."""
    ta = ARB_ABS if tol_abs is None else tol_abs
    tr = ARB_REL if tol_rel is None else tol_rel
    n = len(k)
    cnt = np.zeros(n)
    tot = 0
    if n >= 2:
        dk = np.diff(k)
        dx = np.diff(x)
        tol2 = ta + tr * np.maximum(x[:-1], x[1:])
        bad2 = (sgn * dx > tol2) | ((-sgn * dx - dk * disc) > tol2)
        cnt[:-1] += bad2
        cnt[1:] += bad2
        tot += int(bad2.sum())
    if n >= 3:
        w = (k[2:] - k[1:-1]) / (k[2:] - k[:-2])
        conv = (x[1:-1] - (w * x[:-2] + (1 - w) * x[2:])) > (ta + tr * x[1:-1])
        cnt[:-2] += conv
        cnt[1:-1] += conv
        cnt[2:] += conv
        tot += int(conv.sum())
    return cnt, tot


def noarb_ok(K, X, V, S, disc, is_call, tol_abs=None, tol_rel=None):
    """Boolean mask of prints that survive the no-arbitrage screen (see module doc)."""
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
        cnt, tot = _violations(K[idx], X[idx], disc, sgn, tol_abs, tol_rel)
        if tot == 0:
            break
        cand = np.flatnonzero(cnt == cnt.max())
        if len(cand) > 1:                       # conflicting prints: distrust the thinner one
            v = V[idx[cand]]
            cand = cand[v == v.min()]
        if len(cand) > 1:
            left = []
            for j in cand:
                keep = np.delete(idx, j)
                left.append(_violations(K[keep], X[keep], disc, sgn, tol_abs, tol_rel)[1])
            left = np.array(left)
            cand = cand[left == left.min()]
        ok[idx[cand[0]]] = False
    return ok


# --------------------------------------------------------------------------- data

class Data:
    def __init__(self, sym):
        self.sym = sym
        # ---- spot + RV exactly as vrp_backtest.load_spot
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"))
        u = u[u["symbol"] == sym].copy()
        u["d"] = u["trade_date"].map(iso)
        u = u.sort_values("d").drop_duplicates("d")
        self.close = u.set_index("d")["close"].astype(float)
        self.close_source = u.set_index("d")["close_source"]
        logret = np.log(self.close / self.close.shift(1))
        self.rv = logret.rolling(RV_LOOKBACK).std() * math.sqrt(TD)
        self.spot = self.close.to_dict()
        self.rvd = self.rv.to_dict()

        # ---- options (original universe: CE/PE, settle>0, OI>0)
        df = pd.read_parquet(os.path.join(PARQUET, "by_symbol", f"{sym}.parquet"),
                             columns=["trade_date", "expiry", "strike", "option_type", "open",
                                      "high", "low", "close", "settle", "volume_lots",
                                      "oi_shares", "lot_size"])
        df = df[df["option_type"].isin(["CE", "PE"])].copy()
        df["d"] = df["trade_date"].map(iso)
        df["e"] = df["expiry"].map(iso)
        df["settle"] = df["settle"].astype(float)
        df["oi_shares"] = df["oi_shares"].fillna(0).astype(float)
        df["volume_lots"] = df["volume_lots"].fillna(0).astype(float)
        # FSP: the expiring contracts' settle on expiry day (constant across strikes)
        ex = df[(df["d"] == df["e"]) & (df["settle"] > 0)]
        self.fsp = ex.groupby("e")["settle"].median().to_dict()
        df = df[(df["settle"] > 0) & (df["oi_shares"] > 0)]
        self.lot = int(df["lot_size"].dropna().mode().iloc[0])

        df["o"] = (df["option_type"] == "PE").astype(np.int8)
        df = df.sort_values(["d", "e", "o", "strike"], kind="mergesort").reset_index(drop=True)
        self.K = df["strike"].to_numpy(float)
        self.X = df["settle"].to_numpy(float)
        self.V = df["volume_lots"].to_numpy(float)
        self.OI = df["oi_shares"].to_numpy(float)
        self.CL = df["close"].to_numpy(float)
        self.HI = df["high"].to_numpy(float)
        self.LO = df["low"].to_numpy(float)
        keys = df[["d", "e", "o"]]
        grp = keys.groupby(["d", "e", "o"], sort=False).indices
        self.idx = {k: (int(v[0]), int(v[-1]) + 1) for k, v in grp.items()}
        # chain keys of the original: (d, e) with at least one strike having BOTH CE and PE
        self.exp_by_d = {}
        self._raw_chain = {}
        for (d, e, o) in self.idx:
            if o != 0 or (d, e, 1) not in self.idx:
                continue
            if len(self.raw_strikes(d, e)):
                self.exp_by_d.setdefault(d, []).append(e)
        for d in self.exp_by_d:
            self.exp_by_d[d].sort()
        opt_dates = set(self.exp_by_d)
        self.dates = sorted(d for d in self.close.index if d in opt_dates)
        self.didx = {d: i for i, d in enumerate(self.dates)}
        self._clean = {}
        self.arb_abs, self.arb_rel = ARB_ABS, ARB_REL

    def set_tolerance(self, tol_abs, tol_rel):
        """Change the no-arb tolerance (clears the clean-chain cache)."""
        self.arb_abs, self.arb_rel = tol_abs, tol_rel
        self._clean = {}

    # ------------------------------------------------------------------ raw access
    def arrays(self, d, e, o):
        r = self.idx.get((d, e, o))
        if r is None:
            z = np.array([])
            return z, z, z, z, slice(0, 0)
        s0, s1 = r
        return self.K[s0:s1], self.X[s0:s1], self.V[s0:s1], self.OI[s0:s1], slice(s0, s1)

    def raw_strikes(self, d, e):
        key = (d, e)
        if key not in self._raw_chain:
            kc = self.arrays(d, e, 0)[0]
            kp = self.arrays(d, e, 1)[0]
            self._raw_chain[key] = np.intersect1d(kc, kp)
        return self._raw_chain[key]

    def row(self, d, e, k, o):
        """Global row index of (d, e, k, o) or None."""
        r = self.idx.get((d, e, o))
        if r is None:
            return None
        s0, s1 = r
        j = np.searchsorted(self.K[s0:s1], k)
        if j < s1 - s0 and self.K[s0 + j] == k:
            return s0 + j
        return None

    def px_raw(self, d, e, k, o):
        j = self.row(d, e, k, o)
        return None if j is None else float(self.X[j])

    # ------------------------------------------------------------------ cleaning
    def clean(self, d, e):
        key = (d, e)
        c = self._clean.get(key)
        if c is not None:
            return c
        S = float(self.spot[d])
        T = max(dte(d, e), 1) / 365.0
        disc = math.exp(-RATE * T)
        kc, xc, vc, oc, sc = self.arrays(d, e, 0)
        kp, xp, vp, op, sp = self.arrays(d, e, 1)
        okc = noarb_ok(kc, xc, vc, S, disc, True, self.arb_abs, self.arb_rel)
        okp = noarb_ok(kp, xp, vp, S, disc, False, self.arb_abs, self.arb_rel)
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
        pcpc = np.abs(devc) <= PCP_TOL           # False where no counterpart (nan)
        pcpp = np.abs(devp) <= PCP_TOL
        c = dict(S=S, T=T, disc=disc, F=F,
                 kc=kc, xc=xc, vc=vc, oc=oc, okc=okc, devc=devc, pcpc=pcpc, sc=sc,
                 kp=kp, xp=xp, vp=vp, op=op, okp=okp, devp=devp, pcpp=pcpp, sp=sp)
        # entry-grade (tradable) and mark-grade masks
        c["trc"] = okc & pcpc & (vc > 0) & (oc > 0)
        c["trp"] = okp & pcpp & (vp > 0) & (op > 0)
        c["mkc"] = okc & (pcpc | np.isnan(devc))
        c["mkp"] = okp & (pcpp | np.isnan(devp))
        self._clean[key] = c
        return c

    def flags(self, d, e, k, o):
        """Diagnostic flags for one print: dict or None if absent."""
        c = self.clean(d, e)
        ks = c["kc"] if o == 0 else c["kp"]
        j = np.searchsorted(ks, k)
        if j >= len(ks) or ks[j] != k:
            return None
        sfx = "c" if o == 0 else "p"
        g = c["s" + sfx].start + j
        return dict(px=float(c["x" + sfx][j]), vol=float(c["v" + sfx][j]), oi=float(c["o" + sfx][j]),
                    noarb=bool(c["ok" + sfx][j]), pcp_dev=float(c["dev" + sfx][j]),
                    pcp=bool(c["pcp" + sfx][j]), tradable=bool(c["tr" + sfx][j]),
                    mark_ok=bool(c["mk" + sfx][j]), F=c["F"],
                    close=float(self.CL[g]), high=float(self.HI[g]), low=float(self.LO[g]))

    def px_clean(self, d, e, k, o, tradable=False):
        c = self.clean(d, e)
        ks = c["kc"] if o == 0 else c["kp"]
        j = np.searchsorted(ks, k)
        if j >= len(ks) or ks[j] != k:
            return None
        sfx = "c" if o == 0 else "p"
        good = c[("tr" if tradable else "mk") + sfx][j]
        return float(c["x" + sfx][j]) if good else None

    def fair_px(self, d, e, k, o):
        """Smile-consistent price of (k, o): IV linearly interpolated in strike from the
        nearest CLEAN, traded OTM prints on each side (excluding k itself); flat outside."""
        c = self.clean(d, e)
        S, T = c["S"], c["T"]
        pts = []
        for ks, xs, tr, ot, otm in ((c["kc"], c["xc"], c["trc"], "CE", c["kc"] >= S),
                                    (c["kp"], c["xp"], c["trp"], "PE", c["kp"] <= S)):
            for kk, xx in zip(ks[tr & otm], xs[tr & otm]):
                if kk == k:
                    continue
                iv = implied_vol(float(xx), S, float(kk), T, RATE, ot)
                if iv:
                    pts.append((float(kk), iv))
        if len(pts) < 2:
            return None, None
        pts.sort()
        kk = np.array([p[0] for p in pts])
        vv = np.array([p[1] for p in pts])
        # if a strike appears twice (CE at S exactly and PE), average
        u, inv = np.unique(kk, return_inverse=True)
        vv = np.bincount(inv, weights=vv) / np.bincount(inv)
        iv = float(np.interp(k, u, vv))
        return float(bs_price(S, k, T, RATE, iv, "CE" if o == 0 else "PE")), iv

    # ------------------------------------------------------------------ ATM IV
    def atm_raw(self, d, e, S, T):
        """Original vrp_backtest.atm_iv: nearest paired strike, mean of valid CE/PE IVs."""
        ks = self.raw_strikes(d, e)
        if len(ks) == 0:
            return None
        k = _nearest(ks, S)
        ivs = []
        for o, ot in ((0, "CE"), (1, "PE")):
            px = self.px_raw(d, e, k, o)
            if px is not None:
                iv = implied_vol(px, S, k, T, RATE, ot)
                if iv is not None:
                    ivs.append(iv)
        return (float(np.mean(ivs)), k) if ivs else None

    def atm_clean(self, d, e, S, T):
        c = self.clean(d, e)
        ks = np.intersect1d(c["kc"][c["trc"]], c["kp"][c["trp"]])
        if len(ks) == 0:
            return None
        k = _nearest(ks, S)
        if abs(k / S - 1.0) > ATM_MAX_DIST:
            return None
        ivs = []
        for o, ot in ((0, "CE"), (1, "PE")):
            px = self.px_clean(d, e, k, o, tradable=True)
            iv = implied_vol(px, S, k, T, RATE, ot)
            if iv is not None:
                ivs.append(iv)
        return (float(np.mean(ivs)), k) if ivs else None

    # ------------------------------------------------------------------ structures
    def build_raw(self, d, e, S, sd, short_k, wing_k):
        ks = self.raw_strikes(d, e)
        if len(ks) < 5:
            return None
        kcs = _nearest(ks, S + short_k * sd)
        kps = _nearest(ks, S - short_k * sd)
        if kcs <= S or kps >= S or kcs == kps:
            return None
        kcw = _beyond(ks, kcs, kcs + wing_k * sd, +1)
        kpw = _beyond(ks, kps, kps - wing_k * sd, -1)
        if kcw is None or kpw is None:
            return None
        return [(kcs, 0, -1), (kps, 1, -1), (kcw, 0, +1), (kpw, 1, +1)]

    def build_clean(self, d, e, S, sd, short_k, wing_k):
        c = self.clean(d, e)
        pcp_strikes = np.intersect1d(c["kc"][c["pcpc"]], c["kp"][c["pcpp"]])
        if len(pcp_strikes) < 5:
            return None
        cc = c["kc"][c["trc"]]
        cp = c["kp"][c["trp"]]
        if len(cc) == 0 or len(cp) == 0:
            return None
        kcs = _nearest(cc, S + short_k * sd)
        kps = _nearest(cp, S - short_k * sd)
        if kcs <= S or kps >= S or kcs == kps:
            return None
        kcw = _beyond(cc, kcs, kcs + wing_k * sd, +1)
        kpw = _beyond(cp, kps, kps - wing_k * sd, -1)
        if kcw is None or kpw is None:
            return None
        return [(kcs, 0, -1), (kps, 1, -1), (kcw, 0, +1), (kpw, 1, +1)]

    def settlement(self, e, d, src):
        """Underlying value used to settle legs expiring on e (first seen on day d >= e)."""
        if src == "fsp" and e in self.fsp:
            return float(self.fsp[e]), "fsp"
        if e in self.spot:
            return float(self.spot[e]), "panel"
        return float(self.spot[d]), "panel_d"


# --------------------------------------------------------------------------- engine

def _intrinsic(k, o, ST):
    return max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0)


def simulate(D, cfg, date_from, date_to, record=False):
    """One split run (window [date_from, date_to), positions still open at the end are
    dropped, exactly like vrp_backtest.simulate).  Returns (trades DataFrame, daily P&L
    Series over every trading day of the window, list of per-trade detail dicts)."""
    c = dict(BASE_CFG)
    c.update(cfg)
    dates = [d for d in D.dates if date_from <= d < date_to]
    daily = dict.fromkeys(dates, 0.0)
    trades, detail = [], []
    st = dict(pos=None, pending=None)
    meta = dict(signals=0, filled=0, fill_failed=0)
    lag, slag = c["entry_lag"], c["stop_lag"]
    clean_legs = c["leg_src"] == "clean"

    def mark(d, e, k, o):
        if d >= e:
            return None
        return D.px_clean(d, e, k, o) if clean_legs else D.px_raw(d, e, k, o)

    def open_pos(sig, d):
        e = sig["expiry"]
        legs = []
        strikes = sig["strikes"]
        if c.get("rebuild_at_fill") and d != sig["signal_date"]:
            # diagnostic: gate decided on the signal day, legs re-selected from fill-day data
            S1 = float(D.spot[d])
            T1 = max(dte(d, e), 1) / 365.0
            a1 = D.atm_clean(d, e, S1, T1) if c["gate_src"] == "clean" else D.atm_raw(d, e, S1, T1)
            iv1 = a1[0] if a1 is not None else sig["iv"]
            sd1 = S1 * iv1 * math.sqrt(T1)
            bld = D.build_clean if clean_legs else D.build_raw
            strikes = bld(d, e, S1, sd1, c["short_sd"], c["wing_sd"])
            if strikes is None:
                return None
        for (k, o, side) in strikes:
            if d == sig["signal_date"]:
                px = sig["px"][(k, o)]
            elif clean_legs:
                px = D.px_clean(d, e, k, o, tradable=True)
            else:
                px = D.px_raw(d, e, k, o)
            if px is None or px <= 0:
                return None
            legs.append([k, o, side, px])
        net_credit = 0.0
        fills = []
        for k, o, side, px in legs:
            f = apply_slippage(px, c["slip"], "SELL" if side < 0 else "BUY")
            fills.append(f)
            net_credit += (-side) * f
        kcs, kps, kcw, kpw = legs[0][0], legs[1][0], legs[2][0], legs[3][0]
        width = max(kcw - kcs, kps - kpw)
        if net_credit <= 0 or width <= net_credit:
            return None
        mlu = width - net_credit
        lots = max(1, round(c["risk_rs"] / (mlu * D.lot)))
        units = lots * D.lot
        path = [(d, sum(side * units * (px - f) for (k, o, side, px), f in zip(legs, fills)))]
        return dict(entry_date=d, signal_date=sig["signal_date"], expiry=e, legs=legs,
                    fills=fills, last=[l[3] for l in legs], width=width, net_credit=net_credit,
                    mlu=mlu, lots=lots, units=units, iv=sig["iv"], rv=sig["rv"], vrp=sig["vrp"],
                    spot=sig["S"], atm_k=sig["atm_k"], path=path, stop_flag=False, missing=0,
                    stop_checks=0, sig=sig)

    def close_pos(d, raw_exit, reason, ST, st_src):
        pos = st["pos"]
        units = pos["units"]
        gross, charges, step = 0.0, 0.0, 0.0
        for (k, o, side, epx), efill, last, rx in zip(pos["legs"], pos["fills"], pos["last"], raw_exit):
            xfill = apply_slippage(rx, c["slip"], "BUY" if side < 0 else "SELL")
            gross += side * (xfill - efill) * units
            step += side * units * (xfill - last)
            charges += option_charges(epx, rx, units, pos["entry_date"], d,
                                      side="SELL" if side < 0 else "BUY")["total"]
        net = gross - charges
        pos["path"].append((d, step - charges))
        for dd, amt in pos["path"]:
            daily[dd] += amt
        ml = pos["mlu"] * units
        rec = dict(entry_date=pos["entry_date"], signal_date=pos["signal_date"], exit_date=d,
                   expiry=pos["expiry"], reason=reason, iv=round(pos["iv"], 4),
                   rv=round(pos["rv"], 4), vrp=round(pos["vrp"], 4), spot_entry=round(pos["spot"], 1),
                   spot_exit=round(ST, 1) if ST is not None else np.nan, settle_src=st_src,
                   atm_k=pos["atm_k"],
                   legs=";".join(f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}@{p:.2f}"
                                 for k, o, s, p in pos["legs"]),
                   lots=pos["lots"], units=units, net_credit=round(pos["net_credit"], 2),
                   max_loss=round(ml, 0), gross=round(gross, 0), charges=round(charges, 0),
                   net=round(net, 0), net_raw=net, R=round(net / ml, 3) if ml else 0.0,
                   missing_marks=pos["missing"])
        trades.append(rec)
        if record:
            detail.append(dict(rec=rec, pos=pos))
        st["pos"] = None

    def manage(d):
        pos = st["pos"]
        e = pos["expiry"]
        legs = pos["legs"]
        if d >= e:
            ST, src = D.settlement(e, d, c["settle_src"])
            close_pos(d, [_intrinsic(k, o, ST) for k, o, s, p in legs],
                      "stop@expiry" if pos["stop_flag"] else "expiry", ST, src)
            return
        cur = [mark(d, e, k, o) for k, o, s, p in legs]
        if pos["stop_flag"]:                          # lagged stop: execute at today's marks
            fill = []
            for j, v in enumerate(cur):
                if v is None:
                    v = pos["last"][j]
                    pos["missing"] += 1
                fill.append(v)
            close_pos(d, fill, "stop", float(D.spot[d]), "")
            return
        u = pos["units"]
        step = 0.0
        for j, v in enumerate(cur):
            if v is not None:
                step += legs[j][2] * u * (v - pos["last"][j])
                pos["last"][j] = v
        pos["path"].append((d, step))
        if any(v is None for v in cur):
            pos["missing"] += 1
            return
        pos["stop_checks"] += 1
        cur_val = sum(-s * v for (k, o, s, p), v in zip(legs, cur))
        loss = cur_val - pos["net_credit"]
        if loss >= c["stop_mult"] * pos["net_credit"]:
            if slag == 0:
                # marks already advanced to `cur`; close_pos books cur -> exit fill + charges
                close_pos(d, cur, "stop", float(D.spot[d]), "")
            else:
                pos["stop_flag"] = True

    def signal(i, d):
        S = float(D.spot[d])
        if lag == 0:
            dfill = d
        else:
            if i + 1 >= len(dates):
                return None
            dfill = dates[i + 1]
        cands = sorted((e for e in D.exp_by_d.get(d, [])
                        if c["dte_min"] <= dte(dfill, e) <= c["dte_max"]),
                       key=lambda e: dte(dfill, e))
        if not cands:
            return None
        e = cands[0]
        T = max(dte(d, e), 1) / 365.0
        a = D.atm_clean(d, e, S, T) if c["gate_src"] == "clean" else D.atm_raw(d, e, S, T)
        if a is None:
            return None
        iv, atm_k = a
        realized = D.rvd.get(d, np.nan)
        if not np.isfinite(realized):
            return None
        vrp = iv - realized
        if vrp < c["vrp_min"]:
            return None
        Tf = max(dte(dfill, e), 1) / 365.0
        sd = S * iv * math.sqrt(Tf)
        if clean_legs:
            strikes = D.build_clean(d, e, S, sd, c["short_sd"], c["wing_sd"])
        else:
            strikes = D.build_raw(d, e, S, sd, c["short_sd"], c["wing_sd"])
        if strikes is None:
            return None
        px = {}
        for k, o, side in strikes:
            p = D.px_clean(d, e, k, o, tradable=True) if clean_legs else D.px_raw(d, e, k, o)
            if p is None or p <= 0:
                return None
            px[(k, o)] = p
        return dict(signal_date=d, fill_date=dfill, expiry=e, iv=iv, rv=realized, vrp=vrp,
                    S=S, sd=sd, atm_k=atm_k, strikes=strikes, px=px)

    for i, d in enumerate(dates):
        if st["pending"] is not None:
            sig = st["pending"]
            st["pending"] = None
            st["pos"] = open_pos(sig, d)
            meta["filled" if st["pos"] is not None else "fill_failed"] += 1
        if st["pos"] is not None and st["pos"]["entry_date"] < d:
            manage(d)
        if st["pos"] is None and st["pending"] is None:
            sig = signal(i, d)
            if sig is not None:
                meta["signals"] += 1
                if lag == 0:
                    st["pos"] = open_pos(sig, d)
                    meta["filled" if st["pos"] is not None else "fill_failed"] += 1
                else:
                    st["pending"] = sig
    tr = pd.DataFrame(trades)
    tr.attrs["meta"] = meta
    return tr, pd.Series(daily, dtype=float), detail


# --------------------------------------------------------------------------- stats

def stats(tr, daily):
    out = dict(trades=0, win=0.0, pf=0.0, sharpe=0.0, net=0.0, avgR=0.0, maxdd=0.0, stops=0)
    if daily is not None and len(daily) > 1 and daily.std() > 0:
        out["sharpe"] = round(float(daily.mean() / daily.std() * math.sqrt(TD)), 2)
    if tr is None or tr.empty:
        return out
    w = tr.loc[tr["net"] > 0, "net"].sum()
    l_ = -tr.loc[tr["net"] < 0, "net"].sum()
    eq = tr.sort_values("exit_date")["net"].cumsum()
    out.update(trades=int(len(tr)), win=round(100.0 * float((tr["net"] > 0).mean()), 1),
               pf=round(float(w / l_), 2) if l_ > 0 else float("inf"),
               net=float(tr["net"].sum()), avgR=round(float(tr["R"].mean()), 3),
               maxdd=round(float((eq - eq.cummax()).min()), 0),
               stops=int(tr["reason"].astype(str).str.startswith("stop").sum()))
    return out
