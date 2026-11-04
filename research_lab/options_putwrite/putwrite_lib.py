"""
putwrite_lib.py -- engine for directional, defined-risk index premium selling
(bull put credit spreads / bear call credit spreads) on NIFTY / BANKNIFTY.

ai_assisted: true

Data (local only):
  gamma_lab_data/parquet/by_symbol/<SYM>.parquet   daily option rows (settle etc.)
  gamma_lab_data/parquet/underlying_panel.parquet   daily index close (spot)

Conventions that matter (verified against the data, see notes in README of run):
  * On an expiry day the EXPIRING option rows carry the underlying FINAL SETTLEMENT
    PRICE (FSP) in `settle` (not a premium). We use it as the exact cash-settlement
    level. The IS-period panel spot is put-call-parity derived and is off by up to
    ~45 bp on expiry days, so it is NOT used for settlement.
  * Non-expiry settle == close for traded contracts, theoretical otherwise.
  * No look-ahead: the gate is evaluated on decision day t's close (data <= t);
    the trade is filled at the NEXT trading day's settle (t+1 close). Strike
    placement uses t+1's spot/IV, i.e. contemporaneous with the fill.
  * Stops (optional) are checked on day d's close and executed at d+1's settle.
  * Costs: gamma_lab.costs.option_charges per leg (date-aware) + 1% slippage per fill
    (entry, stop exit and also on expiry intrinsic -- conservative).
  * Sizing: fractional units so that max loss of each trade = RISK_PCT * CAPITAL.
    Daily MTM P&L on fixed (non-compounding) capital -> daily returns.
"""
import os
import sys
import math
from datetime import date

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_SS = os.path.dirname(os.path.dirname(_HERE))            # swing_screener/
if _SS not in sys.path:
    sys.path.insert(0, _SS)

from options_chain import implied_vol                       # noqa: E402
from gamma_lab.costs import option_charges, apply_slippage  # noqa: E402

PARQUET = os.path.expanduser("~/gamma_lab_data/parquet")
RATE = 0.065
TRADING_DAYS = 252
CAPITAL = 1_000_000.0
RISK_PCT = 0.02
SLIP_PCT = 1.0

IS_RANGE = ("2021-01-01", "2023-12-31")
OOS_RANGE = ("2024-01-01", "2026-09-18")


def dte(d_iso, e_iso):
    return (date.fromisoformat(e_iso) - date.fromisoformat(d_iso)).days


# --------------------------------------------------------------------------- data

class Book:
    """All local data for one index, pre-indexed for fast lookup."""

    def __init__(self, sym):
        self.sym = sym
        u = pd.read_parquet(os.path.join(PARQUET, "underlying_panel.parquet"),
                            columns=["trade_date", "symbol", "close"],
                            filters=[("symbol", "==", sym)])
        u["trade_date"] = u["trade_date"].map(lambda x: pd.Timestamp(x).strftime("%Y-%m-%d"))
        close = u.drop_duplicates("trade_date").set_index("trade_date")["close"].astype(float)
        close = close.sort_index()

        df = pd.read_parquet(
            os.path.join(PARQUET, "by_symbol", f"{sym}.parquet"),
            columns=["trade_date", "expiry", "strike", "option_type", "settle",
                     "volume_lots", "oi_shares", "lot_size"])
        df = df[df["option_type"].isin(["CE", "PE"])].copy()
        df["trade_date"] = df["trade_date"].astype(str).str[:10]
        df["expiry"] = df["expiry"].astype(str).str[:10]

        # ---- final settlement price from expiring rows on expiry day
        ex = df[df["trade_date"] == df["expiry"]]
        g = ex.groupby("expiry")["settle"].agg(["median", "nunique"])
        self.fsp = g["median"].astype(float).to_dict()
        self.fsp_nonunique = int((g["nunique"] > 1).sum())

        # ---- lot size per trade date (informational)
        self.lot = (df.dropna(subset=["lot_size"]).groupby("trade_date")["lot_size"]
                    .agg(lambda x: x.mode().iloc[0]).astype(int).to_dict())

        # ---- live chain rows (strictly before expiry)
        live = df[(df["trade_date"] < df["expiry"]) & (df["settle"] > 0)].copy()
        live["volume_lots"] = live["volume_lots"].fillna(0.0)
        live["oi_shares"] = live["oi_shares"].fillna(0.0)
        live = live.sort_values(["trade_date", "expiry", "option_type", "strike"])
        self.chain = {}
        idx = live.groupby(["trade_date", "expiry", "option_type"], sort=False).indices
        K = live["strike"].to_numpy(float)
        P = live["settle"].to_numpy(float)
        V = live["volume_lots"].to_numpy(float)
        O = live["oi_shares"].to_numpy(float)
        for (d, e, ot), ii in idx.items():
            self.chain.setdefault((d, e), {})[ot] = (K[ii], P[ii], V[ii], O[ii])

        opt_dates = set(live["trade_date"].unique())
        self.dates = [d for d in close.index if d in opt_dates]
        self.close = close.reindex(self.dates)
        logret = np.log(self.close / self.close.shift(1))
        self.rv20 = logret.rolling(20).std() * math.sqrt(TRADING_DAYS)
        self._sma = {}
        self.didx = {d: i for i, d in enumerate(self.dates)}

        last = self.dates[-1]
        exps = sorted(e for e in df["expiry"].unique() if e <= last)
        # real expiries only: a trading day on which expiring rows carry an FSP
        self.expiries_all = [e for e in exps if e in self.didx and e in self.fsp]
        self.missing_expiry_days = [e for e in exps if e not in self.didx and e >= self.dates[0]]
        s = pd.Series(self.expiries_all)
        self.expiries_monthly = sorted(s.groupby(s.str[:7]).max().tolist())

    def sma(self, n):
        if n not in self._sma:
            self._sma[n] = self.close.rolling(n).mean()
        return self._sma[n]

    def next_day(self, d):
        i = self.didx.get(d)
        if i is None or i + 1 >= len(self.dates):
            return None
        return self.dates[i + 1]

    def price(self, d, e, k, ot):
        ch = self.chain.get((d, e))
        if not ch or ot not in ch:
            return None
        ks, ps, _, _ = ch[ot]
        j = np.searchsorted(ks, k)
        if j < len(ks) and ks[j] == k:
            return float(ps[j])
        return None

    def liquid_strikes(self, d, e, ot, need_volume=True):
        ch = self.chain.get((d, e))
        if not ch or ot not in ch:
            return np.array([]), np.array([])
        ks, ps, vs, os_ = ch[ot]
        m = (ps > 0) & (os_ > 0)
        if need_volume:
            m &= vs > 0
        return ks[m], ps[m]

    def atm_iv(self, d, e):
        """ATM IV of expiry e on date d: strike nearest spot with both legs live,
        spot replaced by the PCP-implied level so CE/PE IVs are consistent."""
        ch = self.chain.get((d, e))
        if not ch or "CE" not in ch or "PE" not in ch:
            return None
        S = float(self.close.get(d, np.nan))
        if not np.isfinite(S):
            return None
        T = max(dte(d, e), 1) / 365.0
        kc, pc, vc, oc = ch["CE"]
        kp, pp, vp, op = ch["PE"]
        common = np.intersect1d(kc[(oc > 0) & (vc > 0)], kp[(op > 0) & (vp > 0)])
        if len(common) == 0:
            return None
        k = float(common[np.argmin(np.abs(common - S))])
        if abs(k / S - 1) > 0.03:
            return None
        c = self.price(d, e, k, "CE")
        p = self.price(d, e, k, "PE")
        if not c or not p:
            return None
        Sf = c - p + k * math.exp(-RATE * T)
        if Sf <= 0:
            return None
        ivs = [v for v in (implied_vol(c, Sf, k, T, RATE, "CE"),
                           implied_vol(p, Sf, k, T, RATE, "PE")) if v]
        return float(np.mean(ivs)) if ivs else None


# --------------------------------------------------------------------------- structures

def _pick_otm(ks, target, ref, direction):
    """Nearest strike to target that is strictly beyond ref in direction (-1 below, +1 above)."""
    cand = ks[(ks - ref) * direction > 0]
    if len(cand) == 0:
        return None
    return float(cand[np.argmin(np.abs(cand - target))])


def build_spread(book, d, e, S, sd, side, k_sd, w_sd):
    """side 'P' = bull put spread, 'C' = bear call spread.
    Returns list of legs [(strike, ot, sign, px)] with sign -1 short / +1 long, and width."""
    ot = "PE" if side == "P" else "CE"
    direction = -1 if side == "P" else +1
    ks, _ = book.liquid_strikes(d, e, ot, need_volume=True)
    if len(ks) < 3:
        return None
    k_short = _pick_otm(ks, S + direction * k_sd * sd, S, direction)
    if k_short is None:
        return None
    k_long = _pick_otm(ks, k_short + direction * w_sd * sd, k_short, direction)
    if k_long is None:
        return None
    p_s = book.price(d, e, k_short, ot)
    p_l = book.price(d, e, k_long, ot)
    if not p_s or not p_l:
        return None
    return [(k_short, ot, -1, p_s), (k_long, ot, +1, p_l)], abs(k_short - k_long)


def intrinsic(k, ot, ST):
    return max(ST - k, 0.0) if ot == "CE" else max(k - ST, 0.0)


# --------------------------------------------------------------------------- engine

DEFAULT_CFG = dict(
    sym="NIFTY", cycle="W",          # W = every expiry, M = monthly expiries
    mode="PUT",                      # PUT | BOTH | CALL | IC
    k=1.0, w=0.5,                    # short strike k SD OTM, wing w SD beyond short
    sma=None,                        # trend gate: PUT needs close>SMA, CALL needs close<SMA
    vrp=None,                        # VRP gate: ATM IV - RV20 >= vrp (vol, e.g. 0.03)
    stop=None,                       # stop if loss >= stop * credit (EOD, exec next close)
    min_dte_w=2, min_dte_m=14,
    daily_entry=False, max_dte=None,  # reference mode: re-check every day while flat
    slip=SLIP_PCT,
    # ---- diagnostics only (never used for selection) ----
    fill_lag=1,          # 1 = fill at next close (protocol); 0 = same close as signal
    stop_lag=1,          # 1 = stop seen at close d, exit at d+1; 0 = exit at close d
    settle_src="fsp",    # "fsp" = exchange final settlement; "panel" = panel spot close
    costs=True,          # False = no statutory charges (slippage controlled by slip)
)


def run(book, cfg_in):
    cfg = dict(DEFAULT_CFG)
    cfg.update(cfg_in)
    exp_list = book.expiries_all if cfg["cycle"] == "W" else book.expiries_monthly
    min_dte = cfg["min_dte_w"] if cfg["cycle"] == "W" else cfg["min_dte_m"]
    slip = cfg["slip"]
    sma = book.sma(cfg["sma"]) if cfg["sma"] else None

    if cfg["daily_entry"]:
        decision_days = list(book.dates)
    else:
        decision_days = [book.dates[0]] + [e for e in exp_list if e > book.dates[0]]
    max_dte = cfg["max_dte"] if cfg["max_dte"] is not None else 10 ** 6
    pnl = pd.Series(0.0, index=book.dates)
    trades = []
    busy_until = None                       # expiry of the open position

    for t in decision_days:
        if busy_until is not None and t < busy_until:
            continue
        x = book.next_day(t) if cfg["fill_lag"] == 1 else t
        if x is None:
            break
        cands = [e for e in exp_list if e > x and min_dte <= dte(x, e) <= max_dte]
        if not cands:
            continue
        e = cands[0]

        # ---------------- gate on decision day t (data <= t only)
        St = float(book.close[t])
        sides = []
        if cfg["mode"] == "IC":
            sides = ["P", "C"]
        else:
            trend = None
            if sma is not None:
                m = sma.get(t, np.nan)
                if not np.isfinite(m):
                    continue                 # no valid trend signal yet -> flat
                trend = St > m
            if cfg["mode"] == "PUT":
                if trend is None or trend:
                    sides = ["P"]
            elif cfg["mode"] == "CALL":
                if trend is None or not trend:
                    sides = ["C"]
            elif cfg["mode"] == "BOTH":
                if trend is None:
                    raise ValueError("BOTH mode needs an sma")
                sides = ["P"] if trend else ["C"]
        if not sides:
            continue
        vrp_t = np.nan
        iv_t = None
        if cfg["vrp"] is not None:
            iv_t = book.atm_iv(t, e)
            rv_t = book.rv20.get(t, np.nan)
            if iv_t is None or not np.isfinite(rv_t):
                continue
            vrp_t = iv_t - rv_t
            if vrp_t < cfg["vrp"]:
                continue

        # ---------------- build + fill at x (next close)
        S = float(book.close[x])
        iv = book.atm_iv(x, e)
        if iv is None:
            continue
        T = max(dte(x, e), 1) / 365.0
        sd = S * iv * math.sqrt(T)
        legs, widths = [], []
        ok = True
        for sd_side in sides:
            b = build_spread(book, x, e, S, sd, sd_side, cfg["k"], cfg["w"])
            if b is None:
                ok = False
                break
            legs += b[0]
            widths.append(b[1])
        if not ok:
            continue
        credit = sum((-sg) * apply_slippage(px, slip, "SELL" if sg < 0 else "BUY")
                     for (_, _, sg, px) in legs)
        width = max(widths)
        if credit <= 0 or credit >= width:
            continue
        max_loss_unit = width - credit
        units = CAPITAL * RISK_PCT / max_loss_unit

        # ---------------- daily mark-to-market until expiry / stop
        mid_entry = sum((-sg) * px for (_, _, sg, px) in legs)      # value of short structure
        cur = {(k, ot): px for (k, ot, sg, px) in legs}
        pnl[x] += units * (credit - mid_entry)                      # entry slippage hits day x
        prev_val = mid_entry
        i = book.didx[x]
        exit_day, reason, exit_px, ST = None, None, None, None
        stop_pending = False
        while True:
            i += 1
            if i >= len(book.dates):
                break
            d = book.dates[i]
            if d >= e:
                # cash settlement at FSP (fallback: panel close)
                ST = book.fsp.get(e) if cfg["settle_src"] == "fsp" else None
                if ST is None or not np.isfinite(ST):
                    ST = float(book.close.get(e, book.close[d]))
                exit_px = {(k, ot): intrinsic(k, ot, ST) for (k, ot, _, _) in legs}
                exit_day, reason = d, "expiry"
                break
            for (k, ot, sg, _) in legs:
                p = book.price(d, e, k, ot)
                if p is not None and p > 0:
                    cur[(k, ot)] = p
            val = sum((-sg) * cur[(k, ot)] for (k, ot, sg, _) in legs)
            if stop_pending:
                exit_px = dict(cur)
                exit_day, reason, ST = d, "stop", float(book.close[d])
                break
            if (cfg["stop"] is not None and cfg["stop_lag"] == 0
                    and (val - credit) >= cfg["stop"] * credit):
                exit_px = dict(cur)
                exit_day, reason, ST = d, "stop", float(book.close[d])
                break
            pnl[d] += units * (prev_val - val)
            prev_val = val
            if cfg["stop"] is not None and (val - credit) >= cfg["stop"] * credit:
                stop_pending = True
        if exit_day is None:
            # data ended with position open: mark at last value, no exit costs
            trades.append(dict(entry=x, exit=None))
            break

        exit_fill_val = sum((-sg) * apply_slippage(exit_px[(k, ot)], slip,
                                                   "BUY" if sg < 0 else "SELL")
                            for (k, ot, sg, _) in legs)
        charges = 0.0
        for (k, ot, sg, px) in (legs if cfg["costs"] else []):
            charges += option_charges(px, exit_px[(k, ot)], int(round(units)), x, exit_day,
                                      side="SELL" if sg < 0 else "BUY")["total"]
        pnl[exit_day] += units * (prev_val - exit_fill_val) - charges
        net = units * (credit - exit_fill_val) - charges
        trades.append(dict(
            decision=t, entry=x, exit=exit_day, expiry=e, reason=reason,
            sides="+".join(sides), spot_entry=round(S, 2), settle_px=round(ST, 2),
            iv_entry=round(iv, 4), vrp_t=round(vrp_t, 4) if np.isfinite(vrp_t) else np.nan,
            dte=dte(x, e), legs=";".join(f"{'S' if sg < 0 else 'L'}{ot}{k:g}@{px:.2f}"
                                         for (k, ot, sg, px) in legs),
            credit=round(credit, 3), width=width, units=round(units, 2),
            max_loss=round(max_loss_unit * units, 2), charges=round(charges, 2),
            net=round(net, 2), R=round(net / (max_loss_unit * units), 4),
        ))
        if cfg["daily_entry"]:
            busy_until = exit_day   # reference mode: may re-enter from the exit day's close
        else:
            busy_until = e          # one trade per cycle (flat after a stop until expiry)

    tr = pd.DataFrame([t for t in trades if t.get("exit") is not None])
    return pnl, tr


# --------------------------------------------------------------------------- stats

def period_stats(pnl, trades, a, b):
    r = (pnl.loc[(pnl.index >= a) & (pnl.index <= b)] / CAPITAL)
    if len(r) == 0:
        return {}
    yrs = len(r) / TRADING_DAYS
    eq = 1.0 + r.cumsum()
    total = float(eq.iloc[-1] - 1.0)
    cagr = (eq.iloc[-1]) ** (1 / yrs) - 1 if eq.iloc[-1] > 0 else -1.0
    dd = float((eq / eq.cummax() - 1.0).min())
    sd = r.std()
    sharpe = float(r.mean() / sd * math.sqrt(TRADING_DAYS)) if sd > 0 else 0.0
    rm = r.groupby(pd.Index(r.index).str[:7]).sum()
    msharpe = float(rm.mean() / rm.std() * math.sqrt(12)) if rm.std() > 0 else 0.0
    out = dict(ret_pct=round(100 * total, 2), cagr_pct=round(100 * cagr, 2),
               sharpe=round(sharpe, 2), sharpe_m=round(msharpe, 2),
               maxdd_pct=round(100 * dd, 2), months=len(rm),
               pos_months_pct=round(100 * (rm > 0).mean(), 1))
    if trades is None or trades.empty:
        out.update(trades=0)
        return out
    t = trades[(trades["entry"] >= a) & (trades["entry"] <= b)]
    out["trades"] = int(len(t))
    if len(t):
        wins = t.loc[t["net"] > 0, "net"].sum()
        losses = -t.loc[t["net"] < 0, "net"].sum()
        tot = t["net"].sum()
        top2 = t["net"].nlargest(2).sum()
        out.update(
            win_pct=round(100 * (t["net"] > 0).mean(), 1),
            pf=round(wins / losses, 2) if losses > 0 else float("inf"),
            avgR=round(t["R"].mean(), 3), worstR=round(t["R"].min(), 3),
            net_rs=round(tot, 0),
            net_ex_top2_rs=round(tot - top2, 0),
            stops=int((t["reason"] == "stop").sum()),
        )
    return out
