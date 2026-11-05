"""
its_lib.py -- data layer for the TREND-CONDITIONED INDEX CREDIT-SPREAD study
(research_lab/options_r5/idx_trend_spreads).

ai_assisted: true

REUSED (read-only imports, never edited)
  research_lab/round3/banknifty_monthly_condor/bmc_lib.py  -> MonthlyData: front-MONTHLY chain of
      NIFTY / BANKNIFTY, contract re-dating merges, lot-size repair, FSP (expiry-day settle of the
      expiring rows), no-arbitrage + put-call-parity price screens (ported from the validated
      research_lab/vrp_clean_check/vcc_lib.py), leg lookups / clean marks, strike step.
  gamma_lab/costs.py -> option_charges (dated statutory schedule: STT, exchange, SEBI, stamp, GST,
      Rs20 per order).

ADDED HERE
  * trading-session calendar = option-data dates U Yahoo NIFTY dates (2019-06-01 .. data end);
    sessions to expiry = sessions after d up to and including the expiry day.
  * trend close series
      NIFTY     : official close (research_lab/round3/yahoo_daily.pkl 'nifty'); panel close only
                  where Yahoo has no print.
      BANKNIFTY : underlying_panel close from 2021-01-01 (2021-23 = put-call-parity reconstruction,
                  2024+ = published); 2019-06..2020-12 BACK-FILLED with a 13-bank basket (Yahoo
                  closes, non-negative weights fitted on 2021 daily log returns; validated out of
                  the fit window by bn_backfill_check.py) so that a 200-DMA exists on the first IS
                  day.  Sensitivity 'bn_own_history' uses the panel only (no back-fill).
  * features on day d (use day-d close and earlier only):
      SMA200, SMA50, slope50 = SMA50(d) - SMA50(d - 20 sessions), RV20 = stdev of the last 20
      close-to-close log returns x sqrt(252).
      trend states (+1 up / -1 down / 0 neutral):
        T200 : close > SMA200 -> +1, close < SMA200 -> -1
        S50  : slope50 > 0 -> +1, < 0 -> -1
        BOTH : +1 if T200 = S50 = +1, -1 if T200 = S50 = -1, else 0
  * ATM implied vol on a TRADING-DAY clock: Black-76 with forward F = S e^{rT_cal}, discount
    e^{-rT_cal} (T_cal = calendar days / 365) and variance time tau = sessions / 252 (same unit
    as RV20).  S = put-call-parity spot of the clean chain (bmc_lib clean()['F']), the panel
    close if that is missing or > 2% away.  ATM strike = clean tradable strike (both CE and PE
    pass the screens, volume > 0, OI > 0) nearest S, within 1% of S; IV = mean of CE / PE IV.
  * vertical credit-spread builder: short strike = nearest liquid clean strike to
    S -/+ k x SD (put / call), long wing = nearest liquid clean strike beyond the short to a
    further 0.5 SD; SD = S x IV_td x sqrt(sessions / 252); skip if a strike is further than
    max(1.5 strike steps, 0.1 SD) from its target (vrp_paper.py check) or the short is not OTM.
    Liquid = passes the no-arb + PCP screens, volume >= 50 lots and OI >= 50 lots that day.
  * cost wrapper: gamma_lab.costs.option_charges per leg (round trip; for a cash-settled leg
    one order fewer and exit premium 0), + 0.05% of premium on option SALES from 2026-04-01
    (0.10% -> 0.15% Budget-2026 STT, applied conservatively), + exercise STT on LONG legs that
    finish in the money at expiry: 0.125% of intrinsic (0.15% from 2026-04-01, conservative).
"""
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SS = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))       # swing_screener/
BMC = os.path.join(SS, "research_lab", "round3", "banknifty_monthly_condor")
for _p in (SS, BMC):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmc_lib as B                                               # noqa: E402  (read-only)
from gamma_lab.costs import option_charges                        # noqa: E402  (read-only)

YAHOO = os.path.join(SS, "research_lab", "round3", "yahoo_daily.pkl")
SYMS = ("NIFTY", "BANKNIFTY")
RATE = B.RATE
TD = 252
CAL_START = "2019-06-01"
KS = (0.75, 1.0)
WING_SD = 0.5
MIN_VOL = 50.0
MIN_OI_LOTS = 50.0
SIDES = ("P", "C")
WIN_MIN, WIN_MAX = 4, 21          # union of the entry windows (sessions to expiry)

BANKS = ["HDFCBANK", "ICICIBANK", "KOTAKBANK", "AXISBANK", "SBIN", "INDUSINDBK", "BANDHANBNK",
         "FEDERALBNK", "IDFCFIRSTB", "PNB", "RBLBANK", "BANKBARODA", "AUBANK"]
BN_FIT = ("2021-01-01", "2021-12-31")

TICK = 0.05
SLIP_PCT = 1.0                    # index: max(1% of premium, Rs0.05) per leg per fill
TOPUP_FROM = "2026-04-01"
TOPUP_STT = 0.0005                # 0.15% - 0.10% on option sales from 2026-04-01
ONE_ORDER = 20.0 * 1.18           # brokerage + GST of one order (option_charges counts two)
EXPIRY_ELM_FROM = "2024-11-20"


def iso_index(s):
    s = s.copy()
    s.index = pd.to_datetime(s.index).strftime("%Y-%m-%d")
    return s[~s.index.duplicated(keep="last")].sort_index()


# --------------------------------------------------------------------------- normal cdf / Black-76

_P = 0.2316419
_B5 = (0.319381530, -0.356563782, 1.781477937, -1.821255978, 1.330274429)


def ncdf(x):
    """Abramowitz-Stegun 26.2.17 (abs error < 7.5e-8), vectorised."""
    x = np.asarray(x, dtype=float)
    ax = np.abs(x)
    t = 1.0 / (1.0 + _P * ax)
    poly = t * (_B5[0] + t * (_B5[1] + t * (_B5[2] + t * (_B5[3] + t * _B5[4]))))
    up = 1.0 - np.exp(-0.5 * ax * ax) / math.sqrt(2.0 * math.pi) * poly
    return np.where(x >= 0, up, 1.0 - up)


def b76_price(S, K, T_cal, tau, sig, is_call, r=RATE):
    """Option price with forward S e^{r T_cal}, discount e^{-r T_cal}, variance sig^2 tau."""
    S = np.asarray(S, float)
    K = np.asarray(K, float)
    sig = np.asarray(sig, float)
    disc = math.exp(-r * T_cal)
    F = S / disc
    sq = sig * math.sqrt(tau)
    d1 = (np.log(F / K) + 0.5 * sq * sq) / sq
    d2 = d1 - sq
    c = disc * (F * ncdf(d1) - K * ncdf(d2))
    p = disc * (K * ncdf(-d2) - F * ncdf(-d1))
    return np.where(is_call, c, p)


def b76_iv(price, S, K, T_cal, tau, is_call, r=RATE, lo=0.005, hi=3.0, iters=80):
    """Vectorised bisection IV on the trading-day clock; NaN outside the price bounds."""
    price = np.atleast_1d(np.asarray(price, float))
    K = np.broadcast_to(np.asarray(K, float), price.shape)
    is_call = np.broadcast_to(np.asarray(is_call, bool), price.shape)
    a = np.full(price.shape, lo)
    b = np.full(price.shape, hi)
    plo = b76_price(S, K, T_cal, tau, a, is_call, r)
    phi = b76_price(S, K, T_cal, tau, b, is_call, r)
    ok = (price > plo) & (price < phi)
    for _ in range(iters):
        m = 0.5 * (a + b)
        v = b76_price(S, K, T_cal, tau, m, is_call, r)
        hs = v > price
        b = np.where(hs, m, b)
        a = np.where(hs, a, m)
    return np.where(ok, 0.5 * (a + b), np.nan)


# --------------------------------------------------------------------------- costs

def slip_fill(px, side, mult=1.0):
    """Adverse fill: max(mult x 1% of premium, mult x Rs0.05)."""
    s = max(px * SLIP_PCT * mult / 100.0, TICK * mult)
    return px + s if side == "BUY" else max(px - s, 0.0)


def leg_charges(entry_fill, exit_fill, units, d_in, d_out, side, settled):
    """All charges of ONE leg (side = 'SELL' for the short leg, 'BUY' for the long leg),
    entry order + exit order (settled=False) or entry order only (settled=True: cash-settled at
    expiry, no exit order; exercise STT is added separately by exercise_stt)."""
    units = int(round(units))
    if settled:
        ch = option_charges(entry_fill, 0.0, units, d_in, d_in, side)["total"] - ONE_ORDER
        sell_val, sell_date = (entry_fill * units, d_in) if side == "SELL" else (0.0, d_in)
    else:
        ch = option_charges(entry_fill, exit_fill, units, d_in, d_out, side)["total"]
        if side == "SELL":
            sell_val, sell_date = entry_fill * units, d_in
        else:
            sell_val, sell_date = exit_fill * units, d_out
    if sell_date >= TOPUP_FROM:
        ch += TOPUP_STT * sell_val
    return ch


def entry_charges(fill, units, d, side):
    """Charges of the entry order alone (used for the daily mark-to-market)."""
    return leg_charges(fill, 0.0, units, d, d, side, settled=True)


def exercise_stt(intrinsic, units, d, is_long):
    if not is_long or intrinsic <= 0:
        return 0.0
    rate = 0.0015 if d >= TOPUP_FROM else 0.00125
    return rate * intrinsic * units


def margin_per_lot(width, lot, spot, expiry, mode="peak"):
    """Defined-risk vertical: width x units + exposure 2% of notional on the short leg;
    'peak' adds the extra 2% charged on index expiry day for expiries from 2024-11-20
    (reserved at entry because a held position will face it)."""
    elm = 0.02
    if mode == "peak" and expiry >= EXPIRY_ELM_FROM:
        elm += 0.02
    return width * lot + elm * spot * lot


# --------------------------------------------------------------------------- helpers

def nnls_cd(X, y, iters=20000, tol=1e-13):
    """Non-negative least squares by cyclic coordinate descent (pure numpy)."""
    XtX = X.T @ X
    Xty = X.T @ y
    p = X.shape[1]
    w = np.zeros(p)
    for _ in range(iters):
        w_old = w.copy()
        for j in range(p):
            g = XtX[j] @ w - Xty[j]
            w[j] = max(0.0, w[j] - g / XtX[j, j])
        if np.max(np.abs(w - w_old)) < tol:
            break
    return w


def _nearest(ks, target):
    return float(ks[int(np.argmin(np.abs(ks - target)))])


def _beyond(ks, ref, target, direction):
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[int(np.argmin(np.abs(cand - target)))])


def features(close):
    """close: Series on its own valid dates (sorted). Returns a DataFrame of features."""
    c = close.astype(float)
    lr = np.log(c / c.shift(1))
    out = pd.DataFrame(index=c.index)
    out["close"] = c
    out["sma200"] = c.rolling(200).mean()
    out["sma50"] = c.rolling(50).mean()
    out["slope50"] = out["sma50"] - out["sma50"].shift(20)
    out["rv20"] = lr.rolling(20).std() * math.sqrt(TD)
    t200 = np.where(c > out["sma200"], 1, np.where(c < out["sma200"], -1, 0))
    t200 = np.where(out["sma200"].notna(), t200, 0)
    s50 = np.where(out["slope50"] > 0, 1, np.where(out["slope50"] < 0, -1, 0))
    s50 = np.where(out["slope50"].notna(), s50, 0)
    both = np.where((t200 == 1) & (s50 == 1), 1, np.where((t200 == -1) & (s50 == -1), -1, 0))
    out["T200"] = t200.astype(int)
    out["S50"] = s50.astype(int)
    out["BOTH"] = both.astype(int)
    return out


# --------------------------------------------------------------------------- market

class Market:
    """Both indices' front-monthly chains + calendar + trend / RV features."""

    def __init__(self, syms=SYMS):
        self.syms = tuple(syms)
        self.D = {s: B.MonthlyData(s) for s in self.syms}
        self.data_end = min(D.data_end for D in self.D.values())
        y = pd.read_pickle(YAHOO)
        nifty = iso_index(y["nifty"].dropna())
        bank_px = y["close"][BANKS].copy()
        bank_px.index = pd.to_datetime(bank_px.index).strftime("%Y-%m-%d")
        del y
        opt_dates = set()
        for D in self.D.values():
            opt_dates |= set(D.dates)
        ny = nifty[(nifty.index >= CAL_START) & (nifty.index <= self.data_end)]
        self.cal = sorted(opt_dates | set(ny.index))
        self.cidx = {d: i for i, d in enumerate(self.cal)}

        # ---- trend close series
        self.tclose, self.tclose_own, self.feat, self.feat_own = {}, {}, {}, {}
        self.bn_weights = None
        if "NIFTY" in self.syms:
            panel = pd.Series(self.D["NIFTY"].spot, dtype=float)
            s = ny.reindex(self.cal)
            s = s.fillna(panel.reindex(self.cal)).dropna()
            self.tclose["NIFTY"] = s
            self.tclose_own["NIFTY"] = s
        if "BANKNIFTY" in self.syms:
            panel = pd.Series(self.D["BANKNIFTY"].spot, dtype=float).sort_index()
            w, syn_r = self.bn_basket(bank_px, panel, self.cal)
            self.bn_weights = w
            first = panel.index[0]
            pre = [d for d in self.cal if d < first]
            lvl = {}
            cur = float(panel.iloc[0])
            # chain backwards: close(t-1) = close(t) / exp(r_syn(t))
            seq = pre + [first]
            for i in range(len(seq) - 1, 0, -1):
                r = syn_r.get(seq[i], np.nan)
                if not np.isfinite(r):
                    r = 0.0
                cur = cur / math.exp(r)
                lvl[seq[i - 1]] = cur
            back = pd.Series(lvl, dtype=float).sort_index()
            self.tclose["BANKNIFTY"] = pd.concat([back, panel]).sort_index()
            self.tclose_own["BANKNIFTY"] = panel
        for s in self.syms:
            self.feat[s] = features(self.tclose[s])
            self.feat_own[s] = features(self.tclose_own[s])

    # ------------------------------------------------------------------ BANKNIFTY back-fill
    @staticmethod
    def bn_basket(bank_px, panel, cal, fit=BN_FIT):
        """Weights (NNLS) of the 13-bank basket's daily log returns fitted to the panel's
        BANKNIFTY daily log returns over `fit` (both on the session calendar `cal`); returns
        (weights Series, synthetic daily return dict over the calendar)."""
        px = bank_px.sort_index().reindex(cal).ffill(limit=3)
        rs = np.log(px / px.shift(1))
        pb = panel.reindex(cal)
        rb = np.log(pb / pb.shift(1))
        dates = [d for d in cal if fit[0] <= d <= fit[1]]
        X = rs.loc[dates].to_numpy(float)
        yv = rb.loc[dates].to_numpy(float)
        ok = np.isfinite(X).all(axis=1) & np.isfinite(yv)
        w = nnls_cd(X[ok], yv[ok])
        wser = pd.Series(w, index=BANKS)
        syn = (rs.fillna(0.0).to_numpy(float) @ w)
        syn = pd.Series(syn, index=rs.index)
        syn[rs.isna().all(axis=1)] = np.nan
        return wser, syn.to_dict()

    # ------------------------------------------------------------------ lookups
    def sessions(self, d, e):
        i, j = self.cidx.get(d), self.cidx.get(e)
        if i is None or j is None:
            return None
        return j - i

    def feat_on(self, sym, d, own=False):
        f = (self.feat_own if own else self.feat)[sym]
        if d in f.index:
            return f.loc[d]
        return None

    def ref_spot(self, sym, d, e):
        D = self.D[sym]
        c = D.clean(d, e)
        S_panel = float(D.spot[d])
        F = c["F"]
        if np.isfinite(F) and abs(F / S_panel - 1.0) <= 0.02:
            return float(F), "pcp"
        return S_panel, "panel"

    def atm_iv_td(self, sym, d, e, n):
        """(iv_td, K_atm, S_ref) or None."""
        D = self.D[sym]
        c = D.clean(d, e)
        S, _ = self.ref_spot(sym, d, e)
        ks = np.intersect1d(c["kc"][c["trc"]], c["kp"][c["trp"]])
        if len(ks) == 0 or n is None or n < 1:
            return None
        k = _nearest(ks, S)
        if abs(k / S - 1.0) > B.ATM_MAX_DIST:
            return None
        xc = D.leg(d, e, k, 0)[0]
        xp = D.leg(d, e, k, 1)[0]
        T_cal = max(B.dte(d, e), 1) / 365.0
        tau = n / float(TD)
        ivs = b76_iv(np.array([xc, xp]), S, np.array([k, k]), T_cal, tau, np.array([True, False]))
        ivs = ivs[np.isfinite(ivs)]
        if len(ivs) == 0:
            return None
        return float(ivs.mean()), k, S

    def build_spread(self, sym, d, e, S, sd, side, k_sd, wing_sd=WING_SD,
                     min_vol=MIN_VOL, min_oi_lots=MIN_OI_LOTS):
        """Returns (legs [(k, o, sign)], None) or (None, reason).  sign -1 short, +1 long;
        o = 0 call, 1 put."""
        D = self.D[sym]
        c = D.clean(d, e)
        pcp_strikes = np.intersect1d(c["kc"][c["pcpc"]], c["kp"][c["pcpp"]])
        if len(pcp_strikes) < 5:
            return None, "chain<5 pcp strikes"
        if side == "P":
            ks, tr, vol, oi, lt, o, direction = c["kp"], c["trp"], c["vp"], c["op"], c["lp"], 1, -1
        else:
            ks, tr, vol, oi, lt, o, direction = c["kc"], c["trc"], c["vc"], c["oc"], c["lc"], 0, +1
        if len(ks) == 0:
            return None, "no strikes"
        lots = np.array([D.lot_for(e, x) for x in lt])
        ok = tr & (vol >= min_vol) & (oi >= min_oi_lots * lots)
        cand = ks[ok]
        if len(cand) == 0:
            return None, "no liquid strikes"
        t_short = S + direction * k_sd * sd
        k_short = _nearest(cand, t_short)
        if (k_short - S) * direction <= 0:
            return None, "short not OTM"
        t_wing = k_short + direction * wing_sd * sd
        k_wing = _beyond(cand, k_short, t_wing, direction)
        if k_wing is None:
            return None, "no wing strike"
        step = D.strike_step(d, e) or (50.0 if sym == "NIFTY" else 100.0)
        tol = max(1.5 * step, 0.1 * sd)
        if abs(k_short - t_short) > tol or abs(k_wing - t_wing) > tol:
            return None, "strike far from target"
        return [(k_short, o, -1), (k_wing, o, +1)], None

    def leg_info(self, sym, d, e, k, o):
        """(price, volume_lots, oi_shares, lot, tradable, markable) or None (lot repaired)."""
        D = self.D[sym]
        lg = D.leg(d, e, k, o)
        if lg is None:
            return None
        return (lg[0], lg[1], lg[2], D.lot_for(e, lg[3]), lg[4], lg[5])

    def liquid_now(self, sym, d, e, k, o):
        """Entry-quality check of an existing strike on day d (t+1 fills)."""
        li = self.leg_info(sym, d, e, k, o)
        if li is None:
            return None
        px, v, oi, lot, trd, mk = li
        if not trd or v < MIN_VOL or oi < MIN_OI_LOTS * lot:
            return None
        return li

    def mark(self, sym, d, e, k, o):
        return self.D[sym].mark(d, e, k, o)

    def settlement(self, sym, e, d):
        return self.D[sym].settlement(e, d)


# --------------------------------------------------------------------------- daily table

def build_table(mkt, d_from="2021-01-01", d_to=None):
    """Per (sym, d) inside the union entry window (4..21 sessions to the front monthly):
    sessions, features, ATM IV_td, SD and the candidate spreads for side x k.
    Uses day-d data only (rolling features end at d)."""
    d_to = d_to or mkt.data_end
    tab = {}
    for s in mkt.syms:
        D = mkt.D[s]
        rows = {}
        for d in D.dates:
            if d < d_from or d > d_to:
                continue
            e = D.front.get(d)
            if e is None:
                continue
            n = mkt.sessions(d, e)
            if n is None or n < WIN_MIN or n > WIN_MAX:
                continue
            f = mkt.feat_on(s, d)
            fo = mkt.feat_on(s, d, own=True)
            row = dict(sym=s, d=d, e=e, n=n, dte=B.dte(d, e),
                       close=float(f["close"]) if f is not None else np.nan,
                       rv20=float(f["rv20"]) if f is not None else np.nan,
                       sma200=float(f["sma200"]) if f is not None else np.nan,
                       slope50=float(f["slope50"]) if f is not None else np.nan,
                       state={k: (int(f[k]) if f is not None else 0) for k in ("T200", "S50", "BOTH")},
                       state_own={k: (int(fo[k]) if fo is not None else 0) for k in ("T200", "S50", "BOTH")},
                       iv=np.nan, S=np.nan, sd=np.nan, k_atm=np.nan, cand={})
            a = mkt.atm_iv_td(s, d, e, n)
            if a is None:
                row["why_none"] = "no_atm"
                rows[d] = row
                continue
            iv, katm, S = a
            sd = S * iv * math.sqrt(n / float(TD))
            row.update(iv=iv, S=S, sd=sd, k_atm=katm)
            for side in SIDES:
                for k_sd in KS:
                    legs, why = mkt.build_spread(s, d, e, S, sd, side, k_sd)
                    if legs is None:
                        row["cand"][(side, k_sd)] = dict(legs=None, why=why)
                        continue
                    info = [mkt.leg_info(s, d, e, k, o) for k, o, sg in legs]
                    px = [x[0] for x in info]
                    width = abs(legs[1][0] - legs[0][0])
                    row["cand"][(side, k_sd)] = dict(
                        legs=legs, px=px, vol=[x[1] for x in info],
                        oi_lots=[x[2] / x[3] for x in info], lot=info[0][3],
                        width=width, credit_raw=px[0] - px[1], why=None)
            rows[d] = row
        tab[s] = rows
    return tab
