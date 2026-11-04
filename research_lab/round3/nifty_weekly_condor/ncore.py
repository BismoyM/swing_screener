"""
ncore.py -- data layer for the NIFTY weekly VRP-gated condor study (research_lab/round3/nifty_weekly_condor).

ai_assisted: true

Everything here is EOD and local:
  * options : ~/gamma_lab_data/parquet/by_symbol/NIFTY.parquet  (bhavcopy rows 2021-01-01..2026-09-18)
  * spot    : official NIFTY close from research_lab/round3/yahoo_daily.pkl["nifty"] (matches the published
              close exactly 2024+, while the gamma_lab panel close for 2021-23 is a put-call-parity
              reconstruction that is off by ~15 pts sd); panel close only as a fallback
  * FSP     : on an expiry day the expiring rows carry the final settlement price in `settle`
              (verified: one unique value per expiry, equal to the published close 2024+)
  * VIX     : yahoo_daily.pkl["vix"], forward-filled at most 3 sessions
  * calendar: trading sessions = option-data dates  U  Yahoo NIFTY dates (fills the 2021-03-30 gap and
              the 2025-02-01 Budget Saturday session); used only to count sessions to expiry

Conventions
  * IV is inverted at the ATM strike from day-d settles with the put-call-parity spot of that strike.
    Two clocks: calendar  T = days/365   and trading  T = sessions/252, where sessions = trading sessions
    after d up to and including the expiry day.  RV (close-to-close, sqrt(252)) is in trading-day units,
    so only IV_td - RV is a like-for-like VRP; IV_cal - RV is the legacy gate of vrp_backtest.py.
  * Strike distance in SD is clock-free (S * IV * sqrt(T) is the same total variance either way).
"""
import os
import math
import pickle
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
YAHOO = os.path.join(os.path.dirname(HERE), "yahoo_daily.pkl")
CACHE = os.path.join(HERE, "_book_NIFTY.pkl")
RATE = 0.065
TD = 252


# --------------------------------------------------------------------------- Black-Scholes (vectorised)

_P = 0.2316419
_B = (0.319381530, -0.356563782, 1.781477937, -1.821255978, 1.330274429)


def ncdf(x):
    x = np.asarray(x, dtype=float)
    ax = np.abs(x)
    t = 1.0 / (1.0 + _P * ax)
    poly = t * (_B[0] + t * (_B[1] + t * (_B[2] + t * (_B[3] + t * _B[4]))))
    up = 1.0 - np.exp(-0.5 * ax * ax) / math.sqrt(2.0 * math.pi) * poly
    return np.where(x >= 0, up, 1.0 - up)


def bs_px(S, K, T, sig, is_call, r=RATE):
    S = np.asarray(S, float); K = np.asarray(K, float); sig = np.asarray(sig, float)
    sq = math.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / (sig * sq)
    d2 = d1 - sig * sq
    disc = math.exp(-r * T)
    c = S * ncdf(d1) - K * disc * ncdf(d2)
    p = K * disc * ncdf(-d2) - S * ncdf(-d1)
    return np.where(is_call, c, p)


def iv_vec(price, S, K, T, is_call, r=RATE, lo=0.005, hi=3.0, iters=60):
    """Bisection IV; NaN where the price is outside the BS bounds."""
    price = np.asarray(price, float); K = np.asarray(K, float)
    is_call = np.broadcast_to(np.asarray(is_call, bool), price.shape)
    a = np.full(price.shape, lo); b = np.full(price.shape, hi)
    plo = bs_px(S, K, T, a, is_call, r); phi = bs_px(S, K, T, b, is_call, r)
    ok = (price > plo) & (price < phi)
    for _ in range(iters):
        m = 0.5 * (a + b)
        v = bs_px(S, K, T, m, is_call, r)
        hs = v > price
        b = np.where(hs, m, b)
        a = np.where(hs, a, m)
    return np.where(ok, 0.5 * (a + b), np.nan)


# --------------------------------------------------------------------------- event calendar
# Pre-announced, market-wide scheduled events (dates published well in advance):
#   Union Budget speech days, RBI MPC decision days (from RBI's annual schedules), Lok Sabha result day.
# RBI 2022-05-04 was an UNSCHEDULED off-cycle hike -> excluded (not knowable in advance).
# RBI dates for 2026 after February are not reliably known offline -> the event list stops at the
# FY2025-26 schedule (last: 2026-02-06); this is declared in the report.
BUDGET = ["2021-02-01", "2022-02-01", "2023-02-01", "2024-02-01", "2024-07-23", "2025-02-01", "2026-02-01"]
RBI = ["2021-02-05", "2021-04-07", "2021-06-04", "2021-08-06", "2021-10-08", "2021-12-08",
       "2022-02-10", "2022-04-08", "2022-06-08", "2022-08-05", "2022-09-30", "2022-12-07",
       "2023-02-08", "2023-04-06", "2023-06-08", "2023-08-10", "2023-10-06", "2023-12-08",
       "2024-02-08", "2024-04-05", "2024-06-07", "2024-08-08", "2024-10-09", "2024-12-06",
       "2025-02-07", "2025-04-09", "2025-06-06", "2025-08-06", "2025-10-01", "2025-12-05",
       "2026-02-06"]
ELECTION = ["2024-06-04"]
EVENTS = sorted(set(BUDGET + RBI + ELECTION))


# --------------------------------------------------------------------------- book

class Book:
    """Compact NIFTY option book + spot/vol features. Cached in this folder."""

    def __init__(self, rebuild=False):
        if os.path.exists(CACHE) and not rebuild:
            with open(CACHE, "rb") as fh:
                self.__dict__.update(pickle.load(fh))
        else:
            self._build()
            keep = {k: v for k, v in self.__dict__.items() if k not in ("cidx", "didx", "eset")}
            with open(CACHE, "wb") as fh:
                pickle.dump(keep, fh, protocol=pickle.HIGHEST_PROTOCOL)
        self.didx = {d: i for i, d in enumerate(self.dates)}
        self.cidx = {d: i for i, d in enumerate(self.cal)}
        self.eset = set(self.expiries)

    # ------------------------------------------------------------------ build
    def _build(self):
        import pyarrow.parquet as pq
        import pyarrow.compute as pc

        t = pq.read_table(os.path.join(PARQUET, "by_symbol", "NIFTY.parquet"),
                          columns=["trade_date", "expiry", "strike", "option_type", "close",
                                   "settle", "volume_lots", "oi_shares", "lot_size"])

        def codes(name):
            arr = pc.dictionary_encode(t.column(name).combine_chunks())
            vals = np.array([str(x)[:10] for x in arr.dictionary.to_pylist()])
            return arr.indices.to_numpy(zero_copy_only=False).astype(np.int64), vals

        dcode, dvals = codes("trade_date")
        ecode, evals = codes("expiry")
        ocode, ovals = codes("option_type")
        K = t.column("strike").to_numpy().astype(float)
        P = np.nan_to_num(t.column("settle").to_numpy().astype(float), nan=0.0)
        C = np.nan_to_num(t.column("close").to_numpy().astype(float), nan=0.0)
        V = np.nan_to_num(t.column("volume_lots").to_numpy().astype(float), nan=0.0)
        OI = np.nan_to_num(t.column("oi_shares").to_numpy().astype(float), nan=0.0)
        L = np.nan_to_num(t.column("lot_size").to_numpy().astype(float), nan=0.0)
        del t
        td, ex, ot = dvals[dcode], evals[ecode], ovals[ocode]
        isopt = (ot == "CE") | (ot == "PE")

        # FSP: expiring rows on the expiry day
        m = isopt & (td == ex)
        fsp = pd.Series(P[m]).groupby(ex[m]).median()
        self.fsp = {k: float(v) for k, v in fsp.items() if v > 0}

        # live rows (before expiry), keep zero-volume rows too (needed for marks), drop settle<=0
        m = isopt & (td < ex) & (P > 0)
        td, ex, ot, K, P, C, V, OI, L = td[m], ex[m], ot[m], K[m], P[m], C[m], V[m], OI[m], L[m]
        otc = (ot == "PE").astype(np.int8)
        order = np.lexsort((K, otc, ex, td))
        td, ex, otc, K, P, C, V, OI, L = (a[order] for a in (td, ex, otc, K, P, C, V, OI, L))
        self.K, self.P, self.C, self.V, self.OI, self.L = K, P, C, V, OI, L
        key = np.char.add(np.char.add(td.astype("U10"), ex.astype("U10")), otc.astype("U1"))
        uk, first = np.unique(key, return_index=True)
        last = np.append(first[1:], len(key))
        idx, e_by_d = {}, {}
        for k, s0, s1 in zip(uk.tolist(), first.tolist(), last.tolist()):
            d, e, o = k[:10], k[10:20], int(k[20])
            idx[(d, e, o)] = (s0, s1)
            e_by_d.setdefault(d, set()).add(e)
        self.idx = idx
        self.e_by_d = {d: sorted(v) for d, v in e_by_d.items()}
        self.dates = sorted(e_by_d)

        # spot: official close (Yahoo ^NSEI), panel close as fallback
        y = pd.read_pickle(YAHOO)
        ny = y["nifty"].copy()
        ny.index = pd.to_datetime(ny.index).strftime("%Y-%m-%d")
        vix = y["vix"].copy()
        vix.index = pd.to_datetime(vix.index).strftime("%Y-%m-%d")
        del y
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"),
                            columns=["trade_date", "symbol", "close"], filters=[("symbol", "==", "NIFTY")])
        u["trade_date"] = u["trade_date"].astype(str).str[:10]
        panel = u.drop_duplicates("trade_date").set_index("trade_date")["close"].astype(float)
        d0, d1 = self.dates[0], self.dates[-1]
        cal = sorted(set(self.dates) | set(ny.index[(ny.index >= "2020-10-01") & (ny.index <= d1)]))
        self.cal = cal
        self.cidx = {d: i for i, d in enumerate(cal)}
        spot = ny.reindex(cal)
        spot = spot.fillna(panel.reindex(cal))
        self.spot = {d: float(v) for d, v in spot.items() if np.isfinite(v)}
        self.spot_src = {d: ("yahoo" if d in ny.index else "panel") for d in cal}

        # realized vol on the full calendar (close-to-close)
        s = spot.dropna()
        lr = np.log(s / s.shift(1))
        self.rv = {}
        for n in (10, 20):
            rv = lr.rolling(n).std() * math.sqrt(TD)
            self.rv[n] = {d: float(v) for d, v in rv.items() if np.isfinite(v)}
        # VIX, forward-filled at most 3 sessions on the trading calendar
        vv = vix.reindex(cal).ffill(limit=3)
        self.vix = {d: float(v) / 100.0 for d, v in vv.items() if np.isfinite(v)}
        # VIX percentile rank within the trailing 252 Yahoo observations (inclusive), full history
        vs = vix.dropna().sort_index()
        pct = vs.rolling(252).apply(lambda w: (w <= w[-1]).mean(), raw=True)
        pp = pct.reindex(cal).ffill(limit=3)
        self.vixpct = {d: float(v) for d, v in pp.items() if np.isfinite(v)}

        self.expiries = sorted(e for e in self.fsp if e in set(cal) and e >= d0)

        # ATM IV table for the two nearest live expiries each day
        self.atm = {}
        for d in self.dates:
            S = self.spot.get(d)
            if S is None:
                continue
            live = [e for e in self.e_by_d.get(d, []) if e in self.fsp or e > d1]
            for e in live[:2]:
                a = self._atm_iv(d, e, S)
                if a is not None:
                    self.atm[(d, e)] = a

    # ------------------------------------------------------------------ lookups
    def leg_arrays(self, d, e, o):
        r = self.idx.get((d, e, o))
        if r is None:
            z = np.array([])
            return z, z, z, z, z, z
        s0, s1 = r
        return (self.K[s0:s1], self.P[s0:s1], self.C[s0:s1], self.V[s0:s1], self.OI[s0:s1],
                self.L[s0:s1])

    def row(self, d, e, k, o):
        """(settle, close, volume_lots, oi, lot) of a live contract on d, or None."""
        r = self.idx.get((d, e, o))
        if r is None:
            return None
        s0, s1 = r
        ks = self.K[s0:s1]
        j = int(np.searchsorted(ks, k))
        if j < len(ks) and ks[j] == k:
            i = s0 + j
            return float(self.P[i]), float(self.C[i]), float(self.V[i]), float(self.OI[i]), float(self.L[i])
        return None

    def sessions(self, d, e):
        """Trading sessions after d up to and including e."""
        i, j = self.cidx.get(d), self.cidx.get(e)
        if i is None or j is None:
            return None
        return j - i

    def _atm_iv(self, d, e, S):
        """ATM IV of expiry e on d using the PCP spot of the strike nearest S.
        Returns (iv_cal, iv_td, S_imp, K_atm, vol_ce, vol_pe) or None."""
        kc, pcx, _, vc, oc, _ = self.leg_arrays(d, e, 0)
        kp, ppx, _, vp, op, _ = self.leg_arrays(d, e, 1)
        if len(kc) == 0 or len(kp) == 0:
            return None
        ndays = (date.fromisoformat(e) - date.fromisoformat(d)).days
        nses = self.sessions(d, e)
        if ndays < 1 or not nses:
            return None
        Tc, Tt = ndays / 365.0, nses / 252.0
        disc = math.exp(-RATE * Tc)
        common = np.intersect1d(kc[(vc > 0) & (oc > 0)], kp[(vp > 0) & (op > 0)])
        if len(common) == 0:
            return None
        for j in np.argsort(np.abs(common - S))[:3]:
            k = float(common[j])
            if abs(k / S - 1.0) > 0.01:
                continue
            ic, ip = int(np.searchsorted(kc, k)), int(np.searchsorted(kp, k))
            c, p = float(pcx[ic]), float(ppx[ip])
            s_imp = c - p + k * disc
            if s_imp <= 0 or abs(s_imp / S - 1.0) > 0.01:
                continue
            out = []
            for T in (Tc, Tt):
                ivs = iv_vec(np.array([c, p]), s_imp, np.array([k, k]), T, np.array([True, False]))
                ivs = ivs[np.isfinite(ivs)]
                out.append(float(ivs.mean()) if len(ivs) else np.nan)
            if not np.isfinite(out[0]):
                continue
            return out[0], out[1], float(s_imp), k, float(vc[ic]), float(vp[ip])
        return None


def years(d):
    return d[:4]


if __name__ == "__main__":
    import time
    t0 = time.time()
    b = Book(rebuild=True)
    print(f"built in {time.time()-t0:.0f}s: dates {len(b.dates)} cal {len(b.cal)} expiries {len(b.expiries)} "
          f"atm {len(b.atm)} rows {len(b.K)}")
