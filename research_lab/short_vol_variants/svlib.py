"""
svlib.py -- engine for defined-risk SHORT-VOLATILITY VARIANTS on NIFTY / BANKNIFTY
weekly index options  (research_lab/short_vol_variants).

ai_assisted: true

Conventions (verified against the local data; see sv_backtest.py header):
  * EOD only. Option prices = bhavcopy `settle` (== close for traded contracts,
    theoretical for untraded ones).
  * On an expiry day the EXPIRING option rows carry the index final settlement price
    (FSP) in `settle`.  Legs held to expiry are cash-settled at intrinsic vs FSP.
  * NO LOOK-AHEAD: every gate AND every strike is decided from data <= decision day t
    (day-t settles, day-t spot, day-t IVs).  The order is filled at the NEXT trading
    day's settle (t+1).  Stops are checked on day d's settle MTM and executed at the
    NEXT trading day's settle (or at FSP intrinsic if that day is the expiry).
  * Costs: gamma_lab.costs.option_charges per leg (date-aware statutory schedule)
    + 1% adverse slippage on every fill (entry, stop exit, and on expiry intrinsic).
  * Sizing: fractional units so that each structure's MAX LOSS = RISK_PCT * CAPITAL
    (fixed, non-compounding capital).  Daily MTM P&L / CAPITAL = daily return.
"""
import os
import sys
import math
import pickle
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.dirname(os.path.dirname(HERE))              # swing_screener/
if SS not in sys.path:
    sys.path.insert(0, SS)

from gamma_lab.costs import option_charges, apply_slippage   # noqa: E402

PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065
TD = 252
CAPITAL = 1_000_000.0
RISK_PCT = 0.02
SLIP_PCT = 1.0

IS_RANGE = ("2021-01-01", "2023-12-31")
OOS_RANGE = ("2024-01-01", "2026-09-18")


def dte(d_iso, e_iso):
    return (date.fromisoformat(e_iso) - date.fromisoformat(d_iso)).days


# --------------------------------------------------------------------------- vectorised BS

_P = 0.2316419
_B = (0.319381530, -0.356563782, 1.781477937, -1.821255978, 1.330274429)


def ncdf(x):
    """Normal CDF, Abramowitz-Stegun 26.2.17 (abs err < 7.5e-8), vectorised."""
    x = np.asarray(x, dtype=float)
    ax = np.abs(x)
    t = 1.0 / (1.0 + _P * ax)
    poly = t * (_B[0] + t * (_B[1] + t * (_B[2] + t * (_B[3] + t * _B[4]))))
    up = 1.0 - np.exp(-0.5 * ax * ax) / math.sqrt(2.0 * math.pi) * poly
    return np.where(x >= 0, up, 1.0 - up)


def bs_px(S, K, T, sig, is_call, r=RATE):
    S = np.asarray(S, float); K = np.asarray(K, float); sig = np.asarray(sig, float)
    sq = np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / (sig * sq)
    d2 = d1 - sig * sq
    disc = math.exp(-r * T)
    c = S * ncdf(d1) - K * disc * ncdf(d2)
    p = K * disc * ncdf(-d2) - S * ncdf(-d1)
    return np.where(is_call, c, p)


def bs_delta(S, K, T, sig, is_call, r=RATE):
    sq = np.sqrt(T)
    d1 = (np.log(S / np.asarray(K, float)) + (r + 0.5 * sig * sig) * T) / (sig * sq)
    nd = ncdf(d1)
    return np.where(is_call, nd, nd - 1.0)


def iv_vec(price, S, K, T, is_call, r=RATE, lo=0.01, hi=3.0, iters=60):
    """Bisection IV for arrays. NaN where price is outside BS bounds."""
    price = np.asarray(price, float); K = np.asarray(K, float)
    is_call = np.broadcast_to(np.asarray(is_call, bool), price.shape)
    a = np.full(price.shape, lo); b = np.full(price.shape, hi)
    plo = bs_px(S, K, T, a, is_call, r); phi = bs_px(S, K, T, b, is_call, r)
    ok = (price > plo) & (price < phi)
    for _ in range(iters):
        m = 0.5 * (a + b)
        v = bs_px(S, K, T, m, is_call, r)
        hiside = v > price
        b = np.where(hiside, m, b)
        a = np.where(hiside, a, m)
    out = 0.5 * (a + b)
    return np.where(ok, out, np.nan)


# --------------------------------------------------------------------------- data

class Book:
    """All local data for one index, compact + cached (memory is shared on this box)."""

    def __init__(self, sym):
        self.sym = sym
        cache = os.path.join(HERE, f"_cache_v4_{sym}.pkl")
        if os.path.exists(cache):
            with open(cache, "rb") as fh:
                self.__dict__.update(pickle.load(fh))
        else:
            self._build()
            self._features()
            keep = {k: v for k, v in self.__dict__.items()}
            with open(cache, "wb") as fh:
                pickle.dump(keep, fh, protocol=pickle.HIGHEST_PROTOCOL)
        self.didx = {d: i for i, d in enumerate(self.dates)}
        self.eset = set(self.expiries)
        # causal 3-day rolling median of IV30 (data <= t): a single bad print cannot fake a spike
        self.iv30s = pd.Series(self.iv30).rolling(3, min_periods=1).median().to_numpy()

    # ---------------------------------------------------------------- raw build
    def _build(self):
        import pyarrow.parquet as pq
        import pyarrow.compute as pc

        sym = self.sym
        # spot (panel close: put-call-parity derived 2021-23, published 2024+)
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"),
                            columns=["trade_date", "symbol", "close"],
                            filters=[("symbol", "==", sym)])
        u["trade_date"] = u["trade_date"].astype(str).str[:10]
        spot = u.drop_duplicates("trade_date").set_index("trade_date")["close"].astype(float).sort_index()

        t = pq.read_table(os.path.join(PARQUET, "by_symbol", f"{sym}.parquet"),
                          columns=["trade_date", "expiry", "strike", "option_type",
                                   "settle", "volume_lots", "oi_shares"])

        def codes(name):
            arr = pc.dictionary_encode(t.column(name).combine_chunks())
            vals = np.array([str(x)[:10] for x in arr.dictionary.to_pylist()])
            return arr.indices.to_numpy(zero_copy_only=False).astype(np.int64), vals

        dcode, dvals = codes("trade_date")
        ecode, evals = codes("expiry")
        ocode, ovals = codes("option_type")
        K = t.column("strike").to_numpy().astype(float)
        S = np.nan_to_num(t.column("settle").to_numpy().astype(float), nan=0.0)
        V = np.nan_to_num(t.column("volume_lots").to_numpy().astype(float), nan=0.0)
        OI = np.nan_to_num(t.column("oi_shares").to_numpy().astype(float), nan=0.0)
        del t

        td = dvals[dcode]
        ex = evals[ecode]
        ot = ovals[ocode]
        isopt = (ot == "CE") | (ot == "PE")

        # ---- FSP from expiring rows on expiry day
        m = isopt & (td == ex)
        fsp = pd.Series(S[m]).groupby(ex[m]).median()
        self.fsp = {k: float(v) for k, v in fsp.items() if v > 0}

        # ---- live rows
        m = isopt & (td < ex) & (S > 0)
        td, ex, ot, K, S, V, OI = td[m], ex[m], ot[m], K[m], S[m], V[m], OI[m]
        otc = (ot == "PE").astype(np.int8)      # 0 CE, 1 PE

        opt_dates = set(np.unique(td).tolist())
        self.dates = [d for d in spot.index if d in opt_dates]
        dset = set(self.dates)
        self.close = spot.reindex(self.dates).to_numpy(float)
        # real expiries: a trading day with FSP rows
        allex = sorted(set(np.unique(ex).tolist()))
        self.expiries = [e for e in allex if e in dset and e in self.fsp]
        self.bad_expiries = [e for e in allex if e <= self.dates[-1] and e not in self.fsp]

        order = np.lexsort((K, otc, ex, td))
        td, ex, otc, K, S, V, OI = td[order], ex[order], otc[order], K[order], S[order], V[order], OI[order]
        self.K, self.P, self.V, self.OI = K, S, V, OI
        key = np.char.add(np.char.add(td.astype("U10"), ex.astype("U10")), otc.astype("U1"))
        uk, first = np.unique(key, return_index=True)
        last = np.append(first[1:], len(key))
        # map (d, e, ot) -> (start, end)
        idx = {}
        e_by_d = {}
        for k, s0, s1 in zip(uk.tolist(), first.tolist(), last.tolist()):
            d, e, o = k[:10], k[10:20], int(k[20])
            idx[(d, e, o)] = (s0, s1)
            e_by_d.setdefault(d, set()).add(e)
        self.idx = idx
        self.e_by_d = {d: sorted(v) for d, v in e_by_d.items()}

    # ---------------------------------------------------------------- lookups
    def leg_arrays(self, d, e, o):
        """(K, P, V, OI) arrays for date d, expiry e, o (0=CE, 1=PE)."""
        r = self.idx.get((d, e, o))
        if r is None:
            z = np.array([])
            return z, z, z, z
        s0, s1 = r
        return self.K[s0:s1], self.P[s0:s1], self.V[s0:s1], self.OI[s0:s1]

    def price(self, d, e, k, o):
        """Settle of a live contract on d; intrinsic vs FSP on its expiry day."""
        if d == e:
            f = self.fsp.get(e)
            if f is None:
                return None
            return max(f - k, 0.0) if o == 0 else max(k - f, 0.0)
        r = self.idx.get((d, e, o))
        if r is None:
            return None
        s0, s1 = r
        ks = self.K[s0:s1]
        j = np.searchsorted(ks, k)
        if j < len(ks) and ks[j] == k:
            return float(self.P[s0 + j])
        return None

    def next_day(self, d):
        i = self.didx.get(d)
        if i is None or i + 1 >= len(self.dates):
            return None
        return self.dates[i + 1]

    # ---------------------------------------------------------------- features
    def atm(self, d, e, S):
        """ATM IV of expiry e on d -> (iv, S_imp, K_atm) or None.

        Candidate strikes = the 3 traded CE&PE strikes nearest spot S.  For each, the
        put-call-parity spot S_imp = C - P + K*exp(-rT) is computed and candidates whose
        S_imp deviates > 1% from S are rejected (catches stale / bad settle prints, e.g.
        NIFTY 2022-03-24 16200CE = 1640.85 on 2022-02-24 with spot ~16,250).  The
        nearest surviving strike is used; IV = mean of CE/PE IVs at S_imp."""
        kc, pc_, vc, oc = self.leg_arrays(d, e, 0)
        kp, pp, vp, op = self.leg_arrays(d, e, 1)
        if len(kc) == 0 or len(kp) == 0:
            return None
        T = max(dte(d, e), 1) / 365.0
        disc = math.exp(-RATE * T)
        for mask_c, mask_p in (((vc > 0) & (oc > 0), (vp > 0) & (op > 0)), (oc > 0, op > 0)):
            common = np.intersect1d(kc[mask_c], kp[mask_p])
            if len(common) == 0:
                continue
            order = np.argsort(np.abs(common - S))[:3]
            for j in order:
                k = float(common[j])
                if abs(k / S - 1.0) > 0.01:          # ATM must be within 1% of spot
                    continue
                c = float(pc_[np.searchsorted(kc, k)])
                p = float(pp[np.searchsorted(kp, k)])
                s_imp = c - p + k * disc
                if s_imp <= 0 or abs(s_imp / S - 1.0) > 0.01:
                    continue
                ivs = iv_vec(np.array([c, p]), s_imp, np.array([k, k]), T,
                             np.array([True, False]))
                ivs = ivs[np.isfinite(ivs)]
                if len(ivs) == 0:
                    continue
                return float(ivs.mean()), float(s_imp), k
        return None

    def _features(self):
        n = len(self.dates)
        logret = np.diff(np.log(self.close), prepend=np.nan)
        self.ret = logret
        rv = pd.Series(logret).rolling(20).std().to_numpy() * math.sqrt(TD)
        self.rv20 = rv
        self.atm_tab = {}          # (d, e) -> (iv, s_imp, k_atm)
        # monthly expiries (India-VIX style IV30 uses near/next MONTHLY only: liquid)
        valid = sorted({e for es in self.e_by_d.values() for e in es
                        if e in self.fsp or e > self.dates[-1]})
        vs = pd.Series(valid)
        self.monthlies = set(vs.groupby(vs.str[:7]).max().tolist())
        iv30 = np.full(n, np.nan)
        for i, d in enumerate(self.dates):
            S = self.close[i]
            pts = []
            for e in self.e_by_d.get(d, []):
                if e not in self.fsp and e <= self.dates[-1]:
                    continue
                n_d = dte(d, e)
                if n_d < 1 or n_d > 100:
                    continue
                a = self.atm(d, e, S)
                if a is None:
                    continue
                self.atm_tab[(d, e)] = a
                if n_d >= 7 and e in self.monthlies:
                    pts.append((n_d / 365.0, a[0]))
            if pts:
                pts.sort()
                T30 = 30.0 / 365.0
                lo = [p for p in pts if p[0] <= T30]
                hi = [p for p in pts if p[0] >= T30]
                if lo and hi:
                    (t1, s1), (t2, s2) = lo[-1], hi[0]
                    if t2 > t1:
                        w = ((t2 - T30) * s1 * s1 * t1 + (T30 - t1) * s2 * s2 * t2) / (t2 - t1)
                        iv30[i] = math.sqrt(max(w, 1e-8) / T30)
                    else:
                        iv30[i] = s1
                else:
                    iv30[i] = (lo[-1] if lo else hi[0])[1]
        self.iv30 = iv30


# --------------------------------------------------------------------------- structures

def _nearest(ks, target):
    return float(ks[np.argmin(np.abs(ks - target))])


def _beyond(ks, ref, target, direction):
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[np.argmin(np.abs(cand - target))])


def _traded(book, d, e, o):
    k, p, v, oi = book.leg_arrays(d, e, o)
    m = (p > 0) & (oi > 0) & (v > 0)
    return k[m], p[m]


def build(book, cfg, d, e, d1=None):
    """Decide the legs on decision day d for target expiry e (data <= d only).
    IVs are inverted from day-d prices with day-d time to expiry; strike DISTANCES
    (SD, delta) use the time left at the known fill date d1 (calendar, no look-ahead).
    Returns list of legs (expiry, strike, o, sign) with sign -1 short / +1 long, or None."""
    a = book.atm_tab.get((d, e))
    if a is None:
        return None
    iv, S, k_atm = a
    T = max(dte(d, e), 1) / 365.0
    Tf = max(dte(d1, e), 1) / 365.0 if d1 else T
    sd = S * iv * math.sqrt(Tf)
    st = cfg["struct"]
    kc, pcx = _traded(book, d, e, 0)
    kp, ppx = _traded(book, d, e, 1)
    if len(kc) < 3 or len(kp) < 3:
        return None

    if st == "fly":                                    # iron butterfly
        common = np.intersect1d(kc, kp)
        if len(common) == 0:
            return None
        k0 = _nearest(common, S)
        w = cfg["wing_sd"] * sd
        kcw = _beyond(kc, k0, k0 + w, +1)
        kpw = _beyond(kp, k0, k0 - w, -1)
        if kcw is None or kpw is None:
            return None
        return [(e, k0, 0, -1), (e, k0, 1, -1), (e, kcw, 0, +1), (e, kpw, 1, +1)]

    if st == "dcondor":                                # short/long legs chosen by delta
        legs = []
        for o, ks, ps, direction in ((0, kc, pcx, +1), (1, kp, ppx, -1)):
            m = (ks - S) * direction > 0                 # OTM only
            ks, ps = ks[m], ps[m]
            if len(ks) < 2:
                return None
            ivk = iv_vec(ps, S, ks, T, o == 0)
            ok = np.isfinite(ivk)
            ks, ivk = ks[ok], ivk[ok]
            if len(ks) < 2:
                return None
            # rolling median of 3 across strikes: one bad print cannot move a delta
            ivk = pd.Series(ivk).rolling(3, center=True, min_periods=1).median().to_numpy()
            dl = np.abs(bs_delta(S, ks, Tf, ivk, o == 0))
            j = int(np.argmin(np.abs(dl - cfg["short_delta"])))
            k_s = float(ks[j])
            far = (ks - k_s) * direction > 0
            if not far.any():
                return None
            kf, df_ = ks[far], dl[far]
            k_w = float(kf[int(np.argmin(np.abs(df_ - cfg["wing_delta"])))])
            legs += [(e, k_s, o, -1), (e, k_w, o, +1)]
        return legs

    if st == "sdcondor":                               # replica of the live VRP condor
        S0 = book.close[book.didx[d]]
        common = np.intersect1d(kc, kp)
        if len(common) < 5:
            return None
        kcs = _nearest(common, S0 + cfg["short_sd"] * sd)
        kps = _nearest(common, S0 - cfg["short_sd"] * sd)
        if kcs <= S0 or kps >= S0:
            return None
        kcw = _beyond(common, kcs, kcs + cfg["wing_add_sd"] * sd, +1)
        kpw = _beyond(common, kps, kps - cfg["wing_add_sd"] * sd, -1)
        if kcw is None or kpw is None:
            return None
        return [(e, kcs, 0, -1), (e, kps, 1, -1), (e, kcw, 0, +1), (e, kpw, 1, +1)]

    if st == "dcal":                                   # double calendar (short front, long next)
        nxt = [x for x in book.e_by_d.get(d, []) if x > e and x in book.eset
               and (d, x) in book.atm_tab]
        if not nxt:
            return None
        e2 = nxt[0]
        if dte(d, e2) > cfg.get("cal_max_back_dte", 40):
            return None
        kc2, _ = _traded(book, d, e2, 0)
        kp2, _ = _traded(book, d, e2, 1)
        cc = np.intersect1d(kc, kc2)
        cp = np.intersect1d(kp, kp2)
        if len(cc) == 0 or len(cp) == 0:
            return None
        m = cfg["cal_sd"] * sd
        if m <= 0:
            both = np.intersect1d(cc, cp)
            if len(both) == 0:
                return None
            k0 = _nearest(both, S)
            kcs = kps = k0
        else:
            kcs = _nearest(cc, S + m)
            kps = _nearest(cp, S - m)
        return [(e, kcs, 0, -1), (e, kps, 1, -1), (e2, kcs, 0, +1), (e2, kps, 1, +1)]

    raise ValueError(st)


# --------------------------------------------------------------------------- gates

def gate_ok(book, cfg, i, d, e):
    g = cfg["gate"]
    if g == "all":
        return True
    a = book.atm_tab.get((d, e))
    if a is None:
        return False
    if g == "vrp":
        rv = book.rv20[i]
        return bool(np.isfinite(rv) and a[0] - rv >= cfg["vrp_min"])
    if g == "noevent":
        nxt = [x for x in book.e_by_d.get(d, []) if x > e and (d, x) in book.atm_tab]
        if not nxt:
            return False
        ivn = book.atm_tab[(d, nxt[0])][0]
        return a[0] / ivn <= cfg["ts_max"]
    if g == "crush":
        L, B = cfg["crush_look"], cfg["crush_base"]
        if i < L + B:
            return False
        s = book.iv30s
        now = s[i]
        peak = np.nanmax(s[i - L + 1:i + 1])
        base = np.nanmedian(s[i - L - B + 1:i - L + 1])
        if not (np.isfinite(now) and np.isfinite(peak) and np.isfinite(base)):
            return False
        return bool(peak >= (1 + cfg["crush_spike"]) * base and now <= (1 - cfg["crush_off"]) * peak)
    raise ValueError(g)


# --------------------------------------------------------------------------- engine

def run(book, cfg, date_from="2021-01-01", date_to="2026-09-18"):
    """Simulate one config. Returns (daily pnl Series in Rs, trades DataFrame).

    Protocol default: lag=1 (decide on t's close, fill at t+1 settle; stop seen on d's
    settle executes at d+1), expiry legs settled at FSP intrinsic.
    Diagnostic switches (NOT used for any reported strategy): lag=0 (same-day fill and
    same-day stop, as in vrp_lab/vrp_backtest.py) and settle_px="panel" (expiry intrinsic
    vs the underlying_panel close, also as in vrp_backtest.py)."""
    dates = book.dates
    n = len(dates)
    pnl = np.zeros(n)
    trades = []
    slip = cfg.get("slip", SLIP_PCT)
    lag = cfg.get("lag", 1)
    panel = cfg.get("settle_px", "fsp") == "panel"
    last_exp = book.expiries[-1]
    st = {"pos": None, "pending": None}

    def px_of(d, e, k, o):
        if panel and d == e:
            ST = float(book.close[book.didx[d]])
            return max(ST - k, 0.0) if o == 0 else max(k - ST, 0.0)
        return book.price(d, e, k, o)

    def open_pos(i, d, legs, info):
        px = [px_of(d, e, k, o) for (e, k, o, s) in legs]
        if not all(p is not None and p > 0 for p in px):
            return
        fills = [apply_slippage(p, slip, "SELL" if s < 0 else "BUY") for p, (e, k, o, s) in zip(px, legs)]
        cash = sum(-s * f for f, (e, k, o, s) in zip(fills, legs))       # +credit / -debit
        if cfg["struct"] == "dcal":
            maxloss_u = -cash if cash < 0 else None
        else:
            widths = []
            for oo in (0, 1):
                ks = sorted(k for (e, k, o, s) in legs if o == oo)
                widths.append(ks[-1] - ks[0])
            width = max(widths)
            maxloss_u = width - cash if (cash > 0 and width > cash) else None
        if maxloss_u is None or maxloss_u <= 0:
            return
        units = RISK_PCT * cfg.get("risk_scale", 1.0) * CAPITAL / maxloss_u
        st["pos"] = dict(legs=legs, raw=px, fills=fills, last=list(px), units=units, cash=cash,
                         maxloss_u=maxloss_u, entry_date=d, entry_i=i,
                         exit_date=min(e for (e, k, o, s) in legs), stop_flag=False, info=info,
                         missing=0)
        pnl[i] += sum(s * units * (p - f) for p, f, (e, k, o, s) in zip(px, fills, legs))

    def close_pos(i, d, cur, reason):
        pos = st["pos"]
        u = pos["units"]
        xf = [apply_slippage(c, slip, "BUY" if s < 0 else "SELL") for c, (e, k, o, s) in zip(cur, pos["legs"])]
        pnl[i] += sum(s * u * (x - c) for x, c, (e, k, o, s) in zip(xf, cur, pos["legs"]))
        chg = 0.0
        if cfg.get("charges", True):                  # diagnostic switch; always True for results
            for raw, c, (e, k, o, s) in zip(pos["raw"], cur, pos["legs"]):
                chg += option_charges(raw, c, int(u), pos["entry_date"], d,
                                      side="SELL" if s < 0 else "BUY")["total"]
        pnl[i] -= chg
        gross = sum(s * u * (x - f) for x, f, (e, k, o, s) in zip(xf, pos["fills"], pos["legs"]))
        net = gross - chg
        ml = pos["maxloss_u"] * u
        rec = dict(entry_date=pos["entry_date"], exit_date=d, reason=reason,
                   legs=";".join(f"{'S' if s < 0 else 'L'}{'C' if o == 0 else 'P'}{k:g}@{e}"
                                 for (e, k, o, s) in pos["legs"]),
                   cash_u=round(pos["cash"], 2), maxloss=round(ml, 0), units=round(u, 2),
                   gross=round(gross, 0), charges=round(chg, 0), net=round(net, 0),
                   R=round(net / ml, 3), missing=pos["missing"])
        rec.update(pos["info"])
        trades.append(rec)
        st["pos"] = None

    for i, d in enumerate(dates):
        # ---------------- fill a pending entry at today's settle (lag=1)
        if st["pending"] is not None:
            legs, info = st["pending"]
            st["pending"] = None
            open_pos(i, d, legs, info)
        # ---------------- manage an open position (not on its entry day)
        pos = st["pos"]
        if pos is not None and pos["entry_i"] < i:
            cur = []
            for j, (e, k, o, s) in enumerate(pos["legs"]):
                p = px_of(d, e, k, o)
                if p is None:
                    p = pos["last"][j]
                    pos["missing"] += 1
                cur.append(p)
            u = pos["units"]
            pnl[i] += sum(s * u * (c - l) for c, l, (e, k, o, s) in zip(cur, pos["last"], pos["legs"]))
            pos["last"] = cur
            if pos["stop_flag"] or pos.get("tp_flag") or d >= pos["exit_date"]:
                close_pos(i, d, cur, "stop" if pos["stop_flag"] else ("tp" if pos.get("tp_flag") else "expiry"))
            else:
                openpl = sum(s * u * (c - f) for c, f, (e, k, o, s) in zip(cur, pos["fills"], pos["legs"]))
                if cfg["struct"] == "dcal":
                    lim = cfg.get("cal_stop")
                    hit = lim is not None and openpl <= -lim * pos["maxloss_u"] * u
                else:
                    sm = cfg.get("stop_mult")
                    hit = sm is not None and openpl <= -sm * pos["cash"] * u
                if hit:
                    if lag == 0:
                        close_pos(i, d, cur, "stop")         # diagnostic: same-day stop
                    else:
                        pos["stop_flag"] = True              # protocol: executed next day
                elif cfg.get("tp") is not None and cfg["struct"] != "dcal" and \
                        openpl >= cfg["tp"] * pos["cash"] * u:
                    pos["tp_flag"] = True                    # take-profit, executed next day

        # ---------------- decision for a new entry
        if st["pos"] is None and st["pending"] is None and date_from <= d <= date_to:
            d1 = book.next_day(d) if lag == 1 else d
            if d1 is None:
                continue
            monthly = cfg.get("cycle", "weekly") == "monthly"
            cands = [e for e in book.e_by_d.get(d, [])
                     if e in book.eset and (not monthly or e in book.monthlies)
                     and cfg["dte_min"] <= dte(d1, e) <= cfg["dte_max"]]
            if not cands:
                continue
            e = cands[0]
            if e > last_exp:
                continue
            if not gate_ok(book, cfg, i, d, e):
                continue
            legs = build(book, cfg, d, e, d1)
            if legs is None:
                continue
            a = book.atm_tab.get((d, e))
            nxt = [x for x in book.e_by_d.get(d, []) if x > e and (d, x) in book.atm_tab]
            info = dict(decision_date=d, expiry=e, iv=round(a[0], 4),
                        rv20=round(float(book.rv20[i]), 4) if np.isfinite(book.rv20[i]) else np.nan,
                        iv30=round(float(book.iv30[i]), 4) if np.isfinite(book.iv30[i]) else np.nan,
                        ts=round(a[0] / book.atm_tab[(d, nxt[0])][0], 3) if nxt else np.nan)
            if lag == 1:
                st["pending"] = (legs, info)
            else:
                open_pos(i, d, legs, info)

    return pd.Series(pnl, index=pd.Index(dates, name="date")), pd.DataFrame(trades)


# --------------------------------------------------------------------------- stats

def period_stats(pnl, trades, a, z):
    p = pnl[(pnl.index >= a) & (pnl.index <= z)]
    r = p / CAPITAL
    out = dict(days=len(r))
    out["tot_ret_pct"] = round(100 * r.sum(), 2)
    yrs = len(r) / TD
    out["ann_ret_pct"] = round(100 * r.sum() / yrs, 2) if yrs > 0 else 0.0
    sd = r.std()
    out["sharpe"] = round(float(r.mean() / sd * math.sqrt(TD)), 2) if sd > 0 else 0.0
    eq = r.cumsum()
    out["maxdd_pct"] = round(100 * float((eq - eq.cummax()).min()), 2) if len(eq) else 0.0
    mon = r.groupby(r.index.str[:7]).sum()
    out["months"] = int((mon != 0).sum())
    out["pos_months_pct"] = round(100 * float((mon > 0).mean()), 1) if len(mon) else 0.0
    if trades is None or len(trades) == 0:
        out.update(trades=0, win_pct=0.0, pf=0.0, avgR=0.0, top2_share=np.nan, net_ex_top2=0.0)
        return out
    t = trades[(trades["entry_date"] >= a) & (trades["entry_date"] <= z)]
    out["trades"] = int(len(t))
    if len(t) == 0:
        out.update(win_pct=0.0, pf=0.0, avgR=0.0, top2_share=np.nan, net_ex_top2=0.0)
        return out
    w = t.loc[t["net"] > 0, "net"].sum()
    l_ = -t.loc[t["net"] < 0, "net"].sum()
    out["win_pct"] = round(100 * float((t["net"] > 0).mean()), 1)
    out["pf"] = round(float(w / l_), 2) if l_ > 0 else float("inf")
    out["avgR"] = round(float(t["R"].mean()), 3)
    tot = t["net"].sum()
    top2 = t["net"].nlargest(2).sum()
    out["top2_share"] = round(float(top2 / tot), 2) if tot > 0 else np.nan
    out["net_ex_top2"] = round(float((tot - top2) / CAPITAL * 100), 2)
    out["stops"] = int((t["reason"] == "stop").sum())
    return out
