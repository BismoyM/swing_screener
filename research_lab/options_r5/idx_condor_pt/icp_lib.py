"""
icp_lib.py -- data layer + maths for the round-5 index MONTHLY iron-condor book with profit-taking
(research_lab/options_r5/idx_condor_pt).

ai_assisted: true

BUILDS ON (imported read-only, never edited):
  research_lab/round3/banknifty_monthly_condor/bmc_lib.py  -- cleaning (no-arbitrage + put-call-parity
  screens), contract re-dating merges, lot repair, monthly-contract filter, dated charges, FSP.

WHAT IS NEW HERE (round 5)
  * IdxData(bmc_lib.MonthlyData): the same data object, with three switches
      - monthly_rule "bmc"      : bmc_lib's rule (label listed longest before expiry) -- validated for
                                  NIFTY / BANKNIFTY and used for them in every mode
                     "schedule" : FINNIFTY / MIDCPNIFTY only. bmc_lib's rule picks WEEKLY labels in many
                                  2021-2023 months for these two (their monthly contracts show up late in
                                  the data because they were thin), e.g. FINNIFTY 2022-07-12 instead of
                                  2022-07-26. Rule: monthly(M) = the latest label of month M dated on or
                                  before the last <scheduled weekday> of M (holiday shifts move the
                                  monthly EARLIER, never later); the weekday schedule follows NSE's
                                  contract-cycle changes visible in the data's re-dating pattern.
      - spot_mode "panel"       : underlying_panel close (round 3; 2021-23 = put-call-parity reconstruction)
                  "r5"          : NIFTY = official close (yahoo_daily.pkl 'nifty', identical to the panel
                                  from 2024; panel fallback); other indices = panel close (no official
                                  2021-23 close is available offline for them)
      - the rows kept are the front-monthly rows, exactly as bmc_lib
  * trading calendar = NIFTY option dates U Yahoo NIFTY dates (adds 2021-03-30 and the 2025-02-01 Budget
    Saturday session) + weekdays after the data end (only to count sessions to the Sep-2026 expiry)
  * sessions(d, e) = trading sessions after d up to and including e (1 on the day before expiry)
  * RV20 (r5) = stdev of the 1-session log returns inside the last 20 sessions x sqrt(252); a return
    counts only when both closes exist on consecutive sessions; needs >= 15 such returns (identical to
    the usual 20-day RV when the series has no gaps -- FINNIFTY/MIDCPNIFTY panels have gaps in 2021-23)
  * IV (r5) = pure-numpy Black-76 on the TRADING-DAY clock: T = sessions/252 (same unit as RV);
    forward = put-call-parity forward of the traded monthly (bmc_lib clean() estimate / discount);
    discounting on calendar time (6.5%); ATM = clean tradable strike (both CE and PE) nearest the
    forward, within 1%; IV_atm = mean of the CE and PE implied vols at that strike
  * build2(): bmc_lib.build with a skew option -- the put short sits put_extra SD further out than the
    call short; with put_extra = 0 it is bmc_lib.build line for line (checked in engine_check.py)
  * slippage: max(pct x premium, min_abs) adverse per leg per fill (index 1%/Rs0.05; 2x = 2%/Rs0.10)
  * charges: bmc_lib.order_charges / exercise_charges (= gamma_lab.costs dated schedule per order,
    + 0.15% option-sale STT from 2026-04-01 and exercise STT 0.125% -> 0.15% from 2026-04-01,
    both conservative); equality with gamma_lab.costs.option_charges is checked in engine_check.py
"""
import bisect
import math
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
R3 = os.path.abspath(os.path.join(HERE, "..", "..", "round3", "banknifty_monthly_condor"))
if R3 not in sys.path:
    sys.path.insert(0, R3)
import bmc_lib as BL  # noqa: E402  (read-only import of the validated round-3 library)

PARQUET = BL.PARQUET
YAHOO = os.path.abspath(os.path.join(HERE, "..", "..", "round3", "yahoo_daily.pkl"))
INDICES = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]
TD = 252
RATE = BL.RATE
RV_MIN_OBS = 15

# monthly-expiry weekday schedule (Mon=0 .. Sun=6), from the first month listed onwards
SCHEDULE_WD = {
    # Thursday -> Tuesday (Oct-2021, data re-dates 2021-10-21->10-19, 10-28->10-26) -> Thursday (Jan-2025,
    # 2025-01-28->01-30) -> Tuesday (Sep-2025)
    "FINNIFTY": [("2021-01", 3), ("2021-10", 1), ("2025-01", 3), ("2025-09", 1)],
    # Tuesday (launch Jan-2022) -> Wednesday (May-2023, all May/Jul-2023 labels are Wednesdays) -> Monday
    # (Aug-2023, re-dates 2023-08-30->08-28) -> Thursday (Jan-2025) -> Tuesday (Sep-2025)
    "MIDCPNIFTY": [("2022-01", 1), ("2023-05", 2), ("2023-08", 0), ("2025-01", 3), ("2025-09", 1)],
}


def iso(x):
    return pd.Timestamp(x).strftime("%Y-%m-%d")


def dte(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# --------------------------------------------------------------------------- calendar

_CAL = None


def calendar():
    """Sorted list of trading sessions (2009.. Yahoo, U option dates, + weekdays after the data end)."""
    global _CAL
    if _CAL is not None:
        return _CAL
    y = pd.read_pickle(YAHOO)
    ny = y["nifty"].dropna()
    del y
    yd = set(pd.to_datetime(ny.index).strftime("%Y-%m-%d"))
    t = pd.read_parquet(os.path.join(PARQUET, "by_symbol", "NIFTY.parquet"), columns=["trade_date"])
    od = set(t["trade_date"].astype(str).str[:10])
    del t
    end = max(od)
    cal = sorted(d for d in (yd | od) if d <= end)
    fut = pd.bdate_range(pd.Timestamp(end) + pd.Timedelta(days=1), "2027-12-31").strftime("%Y-%m-%d")
    _CAL = cal + list(fut)
    return _CAL


def data_end():
    t = pd.read_parquet(os.path.join(PARQUET, "by_symbol", "NIFTY.parquet"), columns=["trade_date"])
    return str(t["trade_date"].astype(str).str[:10].max())


class Sessions:
    def __init__(self, cal):
        self.cal = cal
        self.pos = {d: i for i, d in enumerate(cal)}

    def count(self, d, e):
        """Trading sessions t with d < t <= e."""
        return bisect.bisect_right(self.cal, e) - bisect.bisect_right(self.cal, d)


# --------------------------------------------------------------------------- Black-76 (pure numpy)

_erfc = np.vectorize(math.erfc, otypes=[float])


def ncdf(x):
    """Standard normal CDF via erfc (accurate in both tails)."""
    return 0.5 * _erfc(-np.asarray(x, dtype=float) / math.sqrt(2.0))


def b76(F, K, T, sig, is_call, disc):
    F = np.asarray(F, float)
    K = np.asarray(K, float)
    sig = np.asarray(sig, float)
    sq = np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * sig * sig * T) / (sig * sq)
    d2 = d1 - sig * sq
    c = disc * (F * ncdf(d1) - K * ncdf(d2))
    p = disc * (K * ncdf(-d2) - F * ncdf(-d1))
    return np.where(is_call, c, p)


def iv_b76(price, F, K, T, is_call, disc, lo=1e-4, hi=5.0, iters=100):
    """Vectorised bisection; NaN where the price is outside the model bounds."""
    price = np.atleast_1d(np.asarray(price, float))
    K = np.broadcast_to(np.asarray(K, float), price.shape)
    is_call = np.broadcast_to(np.asarray(is_call, bool), price.shape)
    a = np.full(price.shape, lo)
    b = np.full(price.shape, hi)
    plo = b76(F, K, T, a, is_call, disc)
    phi = b76(F, K, T, b, is_call, disc)
    ok = (price >= plo - 1e-9) & (price <= phi + 1e-9) & (price > 0)
    for _ in range(iters):
        m = 0.5 * (a + b)
        v = b76(F, K, T, m, is_call, disc)
        hs = v > price
        b = np.where(hs, m, b)
        a = np.where(hs, a, m)
    return np.where(ok, 0.5 * (a + b), np.nan)


# --------------------------------------------------------------------------- fills / charges

def slip(px, pct, min_abs, side):
    """Adverse fill: max(pct% of premium, min_abs) per leg per fill."""
    s = max(px * pct / 100.0, min_abs)
    return px + s if side == "BUY" else max(px - s, 0.0)


order_charges = BL.order_charges          # one executed order, dated schedule (incl. 2026-04 STT 0.15%)
exercise_charges = BL.exercise_charges    # cash-settled expiry: STT on exercised ITM long legs


# --------------------------------------------------------------------------- data

def _schedule_monthly(sym, first):
    """{expiry label: first trade} -> sorted list of monthly expiries under the weekday schedule."""
    sched = SCHEDULE_WD[sym]
    bym = {}
    for e in first:
        bym.setdefault(e[:7], []).append(e)
    out = []
    for ym, labs in sorted(bym.items()):
        wd = None
        for start, w in sched:
            if ym >= start:
                wd = w
        if wd is None:
            continue
        mstart = pd.Timestamp(ym + "-01")
        mend = mstart + pd.offsets.MonthEnd(0)
        days = pd.date_range(mstart, mend)
        last_wd = days[days.weekday == wd][-1].strftime("%Y-%m-%d")
        cands = [x for x in labs if x <= last_wd and dte(x, last_wd) <= 6]
        if cands:
            out.append(max(cands))
    return sorted(out)


class IdxData(BL.MonthlyData):
    """bmc_lib.MonthlyData with the round-5 switches (see module docstring).
    IdxData(sym, 'panel', 'bmc') rebuilds exactly bmc_lib.MonthlyData(sym) (checked in engine_check.py)."""

    def __init__(self, sym, spot_mode="r5", monthly_rule="auto"):  # noqa: C901 (port of the parent)
        self.sym = sym
        self.spot_mode = spot_mode
        if monthly_rule == "auto":
            monthly_rule = "schedule" if sym in SCHEDULE_WD else "bmc"
        self.monthly_rule = monthly_rule
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"),
                            columns=["trade_date", "symbol", "close", "close_source"])
        u = u[u["symbol"] == sym].copy()
        u["d"] = u["trade_date"].map(iso)
        u = u.sort_values("d").drop_duplicates("d")
        close = u.set_index("d")["close"].astype(float)
        lr = np.log(close / close.shift(1))
        self.panel_close = close.to_dict()
        self.spot = close.to_dict()
        self.rv = (lr.rolling(BL.RV_LOOKBACK).std() * math.sqrt(BL.TD)).to_dict()   # bmc_lib RV (compat)
        self.close_source = u.set_index("d")["close_source"].to_dict()
        del u
        if spot_mode == "r5" and sym == "NIFTY":
            y = pd.read_pickle(YAHOO)
            ny = y["nifty"].dropna()
            del y
            ny.index = pd.to_datetime(ny.index).strftime("%Y-%m-%d")
            off = {d: float(v) for d, v in ny.items()}
            sp = dict(self.spot)
            sp.update(off)                     # official close wherever it exists, panel elsewhere
            self.official = off
            self.spot = sp
        df = pd.read_parquet(os.path.join(PARQUET, "by_symbol", f"{sym}.parquet"),
                             columns=["trade_date", "expiry", "strike", "option_type", "settle",
                                      "volume_lots", "oi_shares", "lot_size"])
        df = df[df["option_type"].isin(["CE", "PE"])]
        df = df.rename(columns={"trade_date": "d", "expiry": "e"})
        all_dates = sorted(df["d"].unique())
        self.all_dates = all_dates
        self.data_end = all_dates[-1]
        g = df.groupby("e")["d"].agg(["min", "max"])
        self.redate = BL.redate_map(g["min"].to_dict(), g["max"].to_dict(), self.data_end, all_dates)
        if self.redate:
            df["e"] = df["e"].map(lambda x: self.redate.get(x, x))
        g = df.groupby("e")["d"].agg(["min", "max"])
        first = g["min"].to_dict()
        bym = {}
        for e, f in first.items():
            key = (dte(f, e), e)
            ym = e[:7]
            if ym not in bym or key > bym[ym][0]:
                bym[ym] = (key, e)
        self.monthly_bmc = sorted(v[1] for v in bym.values())
        if monthly_rule == "schedule":
            self.monthly = _schedule_monthly(sym, first)
        else:
            self.monthly = list(self.monthly_bmc)
        self.first_trade = first
        mset = set(self.monthly)
        df = df[df["e"].isin(mset)]
        mon = np.array(self.monthly)
        dd = np.array(all_dates)
        j = np.searchsorted(mon, dd, side="left")
        front = {d: (mon[k] if k < len(mon) else None) for d, k in zip(dd, j)}
        self.front = front
        df = df[df["e"].values == np.array([front[x] for x in df["d"].values], dtype=object)]
        ex = df[(df["d"] == df["e"]) & (df["settle"] > 0)]
        self.fsp = ex.groupby("e")["settle"].median().to_dict()
        df = df[(df["settle"] > 0) & (df["oi_shares"].fillna(0) > 0)].copy()
        df["volume_lots"] = df["volume_lots"].fillna(0.0)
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
        self.dates_set = set(self.dates)
        self._clean = {}
        lot_e = df.groupby("e")["lot_size"].median().to_dict()
        es = [e for e in self.monthly if e in lot_e]
        self.lot_fix = {}
        for a, b, c in zip(es, es[1:], es[2:]):
            if lot_e[b] != lot_e[a] and lot_e[b] != lot_e[c] and lot_e[a] == lot_e[c]:
                self.lot_fix[b] = float(lot_e[a])
        self.lot_e = lot_e
        del df

    # ------------------------------------------------------------------ round-5 additions
    def attach_calendar(self, sess):
        """RV20 on the trading calendar (gap-aware) -> self.rv_td."""
        cal = [d for d in sess.cal if d <= self.data_end]
        c = np.array([self.spot.get(d, np.nan) for d in cal], dtype=float)
        r = np.full(len(cal), np.nan)
        r[1:] = np.log(c[1:] / c[:-1])               # NaN whenever either close is missing
        s = pd.Series(r)
        cnt = s.rolling(BL.RV_LOOKBACK, min_periods=1).count()
        sd = s.rolling(BL.RV_LOOKBACK, min_periods=RV_MIN_OBS).std()
        rv = (sd * math.sqrt(TD)).where(cnt >= RV_MIN_OBS)
        self.rv_td = {d: float(v) for d, v in zip(cal, rv.values) if np.isfinite(v)}
        self.sess = sess

    def atm_td(self, d, e, n_sess):
        """Black-76 ATM IV on the trading-day clock. Returns (iv, k_atm, forward) or None."""
        c = self.clean(d, e)
        F0 = c["F"]
        if not np.isfinite(F0) or n_sess <= 0:
            return None
        disc = math.exp(-RATE * c["T"])            # c["T"] = max(calendar DTE, 1)/365, as in clean()
        fwd = F0 / disc
        ks = np.intersect1d(c["kc"][c["trc"]], c["kp"][c["trp"]])
        if len(ks) == 0:
            return None
        k = float(ks[int(np.argmin(np.abs(ks - fwd)))])
        if abs(k / fwd - 1.0) > BL.ATM_MAX_DIST:
            return None
        T = n_sess / TD
        pc = self.leg(d, e, k, 0)[0]
        pp = self.leg(d, e, k, 1)[0]
        ivs = iv_b76(np.array([pc, pp]), fwd, np.array([k, k]), T, np.array([True, False]), disc)
        ivs = ivs[np.isfinite(ivs)]
        if len(ivs) == 0:
            return None
        return float(np.mean(ivs)), k, fwd

    def lot_robust(self, d, e, legs):
        lots = []
        for k, o, side in legs:
            lg = self.leg(d, e, k, o)
            if lg is not None and np.isfinite(lg[3]) and lg[3] > 0:
                lots.append(self.lot_for(e, lg[3]))
        if e in self.lot_fix:
            return float(self.lot_fix[e])
        if not lots:
            return None
        return float(np.median(lots))

    def build2(self, d, e, S, sd, short_sd, wing_sd, min_vol, min_oi_lots=0.0, put_extra=0.0, screens=True):
        """bmc_lib.MonthlyData.build + skew: put short target S - (short_sd + put_extra) x SD.
        screens=False is a DIAGNOSTIC only (raw chain: every strike with settle > 0 and OI > 0, no
        no-arb / parity / volume>0 screens) used to count entries the price screens drop."""
        c = self.clean(d, e)
        if screens:
            pcp_strikes = np.intersect1d(c["kc"][c["pcpc"]], c["kp"][c["pcpp"]])
            if len(pcp_strikes) < 5:
                return None, "chain<5 pcp strikes"
        lotc = np.array([self.lot_for(e, x) for x in c["lc"]]) if len(c["lc"]) else c["lc"]
        lotp = np.array([self.lot_for(e, x) for x in c["lp"]]) if len(c["lp"]) else c["lp"]
        basec = c["trc"] if screens else np.ones(len(c["kc"]), dtype=bool)
        basep = c["trp"] if screens else np.ones(len(c["kp"]), dtype=bool)
        trc = basec & (c["vc"] >= min_vol) & (c["oc"] >= min_oi_lots * lotc)
        trp = basep & (c["vp"] >= min_vol) & (c["op"] >= min_oi_lots * lotp)
        cc, cp = c["kc"][trc], c["kp"][trp]
        if len(cc) == 0 or len(cp) == 0:
            return None, "no tradable strikes"
        tc, tp = S + short_sd * sd, S - (short_sd + put_extra) * sd
        kcs, kps = BL._nearest(cc, tc), BL._nearest(cp, tp)
        if kcs <= S or kps >= S or kcs == kps:
            return None, "short strikes too close"
        twc, twp = kcs + wing_sd * sd, kps - wing_sd * sd
        kcw, kpw = BL._beyond(cc, kcs, twc, +1), BL._beyond(cp, kps, twp, -1)
        if kcw is None or kpw is None:
            return None, "no wing strike"
        step = self.strike_step(d, e) or 100.0
        tol = max(1.5 * step, 0.1 * sd)
        for k, t in ((kcs, tc), (kps, tp), (kcw, twc), (kpw, twp)):
            if abs(k - t) > tol:
                return None, "strike far from target"
        return [(kcs, 0, -1), (kps, 1, -1), (kcw, 0, +1), (kpw, 1, +1)], None

    def settle_value(self, e, d):
        """FSP of expiry e (expiring rows' settle on expiry day); else the index close on e; else on d."""
        if e in self.fsp:
            return float(self.fsp[e]), "fsp"
        if e in self.spot:
            return float(self.spot[e]), "close_e"
        if d in self.spot:
            return float(self.spot[d]), "close_next"
        return None


def load_all(spot_mode="r5", syms=None):
    sess = Sessions(calendar())
    out = {}
    for s in (syms or INDICES):
        D = IdxData(s, spot_mode=spot_mode)
        D.attach_calendar(sess)
        out[s] = D
    return out, sess
