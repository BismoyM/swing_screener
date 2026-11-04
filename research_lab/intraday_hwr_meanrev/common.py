"""
common.py -- shared data + cost model for the high-win-rate intraday lab.

Goal of this lab: a strategy with win rate >= 70% that is ALSO net-profitable
out-of-sample after real charges + slippage.

LOCAL DATA ONLY. Reads the existing panel.npz (read-only); writes only into this folder.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SS = "/root/Bismoy_new/bismoy/swing_screener"
sys.path.insert(0, SS)
PANEL = os.path.join(SS, "research_lab", "intraday_early_strength", "panel.npz")

NOTIONAL = 66_000.0
SLIP = 0.0003                 # 0.03% adverse per side
NSLOT = 75                    # 09:15 .. 15:25 bar starts
SQ_SLOT = 71                  # 15:10 bar close == 15:15 square-off price
MIN_PRICE = 100.0
MIN_MED_TURNOVER = 50e5       # median 5-min turnover over prior 10 sessions
TO_LOOKBACK = 10
TO_MIN_SESS = 3
MAX_ABS_GAP = 0.20            # corporate-action / bad-print guard
DISASTER_STOP = 0.05          # every trade carries at least a 5% hard stop

IS_RANGE = ("2026-03-18", "2026-06-17")
OOS_RANGE = ("2026-06-18", "2026-09-17")   # 2026-09-18 is truncated in the cache

# Three-window protocol. The first grid (hwr_strategy.py) burned IS/OOS as a pair, so
# signal hunting now happens on TRAIN, family selection on VAL, and TEST is spent once.
TRAIN_RANGE = ("2026-03-18", "2026-05-31")
VAL_RANGE = ("2026-06-01", "2026-07-20")
TEST_RANGE = ("2026-07-21", "2026-09-17")

# ── charge rates, copied from intraday_paper_engine.py (verified in self-test) ──
_BRK_PCT, _BRK_MAX = 0.0003, 20.0
_STT_PCT = 0.00025            # sell side only
_EXCH_PCT = 0.0000325
_IPFT_PCT = 0.000001
_GST_PCT = 0.18
_SEBI_PCT = 0.000001
_STAMP_PCT = 0.00003          # buy side only


def vec_charges(entry_px, exit_px, shares):
    """Vectorised clone of intraday_paper_engine.calculate_intraday_charges()['total']."""
    entry_px = np.asarray(entry_px, dtype=float)
    exit_px = np.asarray(exit_px, dtype=float)
    shares = np.asarray(shares, dtype=float)
    ev, xv = entry_px * shares, exit_px * shares
    turnover = ev + xv
    brk = np.minimum(_BRK_PCT * ev, _BRK_MAX) + np.minimum(_BRK_PCT * xv, _BRK_MAX)
    exch = _EXCH_PCT * turnover
    ipft = _IPFT_PCT * turnover
    gst = _GST_PCT * (brk + exch + ipft)
    return (brk + _STT_PCT * xv + exch + ipft + _SEBI_PCT * turnover
            + _STAMP_PCT * ev + gst)


class Data:
    """Dense (day, slot, symbol) panel plus no-look-ahead derived features."""

    def __init__(self):
        z = np.load(PANEL)
        self.O, self.H, self.L, self.C, self.V = z["O"], z["H"], z["L"], z["C"], z["V"]
        self.NO, self.NH, self.NL, self.NC = z["NO"], z["NH"], z["NL"], z["NC"]
        self.dates = [str(d) for d in z["dates"]]
        self.syms = [str(s) for s in z["syms"]]
        D, T, S = self.C.shape
        self.D, self.T, self.S = D, T, S

        # prior-session last close (last non-nan close of the previous session)
        lastC = np.full((D, S), np.nan)
        for d in range(D):
            cd = self.C[d]
            ok = ~np.isnan(cd)
            idx = np.where(ok.any(0), (T - 1) - np.argmax(ok[::-1], axis=0), -1)
            good = idx >= 0
            lastC[d, good] = cd[idx[good], np.arange(S)[good]]
        self.lastC = lastC
        self.prevC = np.full((D, S), np.nan)
        self.prevC[1:] = lastC[:-1]

        nlast = np.full(D, np.nan)
        for d in range(D):
            ok = ~np.isnan(self.NC[d])
            if ok.any():
                nlast[d] = self.NC[d][np.where(ok)[0][-1]]
        self.nprevC = np.full(D, np.nan)
        self.nprevC[1:] = nlast[:-1]

        # session open (first available bar open)
        self.dayO = np.full((D, S), np.nan)
        for d in range(D):
            od = self.O[d]
            ok = ~np.isnan(od)
            idx = np.where(ok.any(0), np.argmax(ok, axis=0), -1)
            good = idx >= 0
            self.dayO[d, good] = od[idx[good], np.arange(S)[good]]

        # running VWAP within the session (uses only bars up to and including t)
        tp = (self.H + self.L + self.C) / 3.0
        pv = np.where(np.isnan(tp) | np.isnan(self.V), 0.0, tp * self.V)
        vv = np.where(np.isnan(self.V), 0.0, self.V)
        cpv, cvv = np.cumsum(pv, axis=1), np.cumsum(vv, axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            self.VWAP = np.where(cvv > 0, cpv / np.maximum(cvv, 1e-9), np.nan)

        # running intraday high/low up to and including t
        self.runH = np.fmax.accumulate(np.nan_to_num(self.H, nan=-np.inf), axis=1)
        self.runH[np.isinf(self.runH)] = np.nan
        self.runL = np.fmin.accumulate(np.nan_to_num(self.L, nan=np.inf), axis=1)
        self.runL[np.isinf(self.runL)] = np.nan

        # cumulative traded volume within the session (bars up to and including t)
        self.cumV = np.cumsum(np.nan_to_num(self.V, nan=0.0), axis=1)

        # prior-session range% as the volatility scale (strictly no look-ahead)
        with np.errstate(invalid="ignore"):
            rng = (np.nanmax(self.H, axis=1) - np.nanmin(self.L, axis=1)) / lastC
        self.prevRange = np.full((D, S), np.nan)
        self.prevRange[1:] = rng[:-1]

        # median 5-min turnover over the prior TO_LOOKBACK sessions
        turn = np.nansum(np.where(np.isnan(self.C) | np.isnan(self.V), np.nan,
                                  self.C * self.V), axis=1) / np.maximum(
            (~np.isnan(self.C)).sum(axis=1), 1)
        self.medTurn = np.full((D, S), np.nan)
        for d in range(D):
            lo = max(0, d - TO_LOOKBACK)
            if d - lo >= TO_MIN_SESS:
                self.medTurn[d] = np.nanmedian(turn[lo:d], axis=0)

        self.di = {s: i for i, s in enumerate(self.dates)}

    def day_range(self, rng):
        lo, hi = rng
        return [i for i, d in enumerate(self.dates) if lo <= d <= hi]

    def tradeable(self, d):
        """Boolean mask of symbols that are liquid/priced/clean enough to trade on day d."""
        pc = self.prevC[d]
        ok = (~np.isnan(pc)) & (pc > MIN_PRICE)
        ok &= self.medTurn[d] >= MIN_MED_TURNOVER
        with np.errstate(invalid="ignore"):
            gap = np.abs(self.dayO[d] / pc - 1.0)
        ok &= ~np.isnan(gap) & (gap <= MAX_ABS_GAP)
        ok &= ~np.isnan(self.C[d, SQ_SLOT])
        return ok


def first_touch(H, L, O, C, t0, tgt, stp, sq=SQ_SLOT):
    """First-touch exit simulation for LONG trades, bar by bar after entry slot t0.

    H/L/O/C are (N, T). tgt/stp are (N,) absolute prices. Returns (exit_px, slot, reason)
    where reason 0=target 1=stop 2=eod.

    Conservative conventions: the stop wins same-bar ties, and a bar that gaps
    through a level fills at that bar's OPEN, not at the level.
    """
    n = H.shape[0]
    exit_px = np.full(n, np.nan)
    exit_slot = np.full(n, sq, dtype=int)
    reason = np.full(n, 2, dtype=int)
    live = np.ones(n, dtype=bool)
    for t in range(t0 + 1, sq + 1):
        if not live.any():
            break
        h, l, o = H[:, t], L[:, t], O[:, t]
        valid = live & ~np.isnan(h) & ~np.isnan(l)
        hit_s = valid & (l <= stp)
        hit_t = valid & (h >= tgt) & ~hit_s          # stop wins ties
        if hit_s.any():
            px = np.where(~np.isnan(o[hit_s]) & (o[hit_s] < stp[hit_s]), o[hit_s], stp[hit_s])
            exit_px[hit_s], exit_slot[hit_s], reason[hit_s] = px, t, 1
            live &= ~hit_s
        if hit_t.any():
            px = np.where(~np.isnan(o[hit_t]) & (o[hit_t] > tgt[hit_t]), o[hit_t], tgt[hit_t])
            exit_px[hit_t], exit_slot[hit_t], reason[hit_t] = px, t, 0
            live &= ~hit_t
    if live.any():
        exit_px[live] = C[live, sq]
    return exit_px, exit_slot, reason


def book(entry_raw, exit_raw, notional=NOTIONAL):
    """Turn raw entry/exit prices into a net-P&L book with slippage + real charges."""
    shares = np.maximum(np.floor(notional / entry_raw), 1.0)
    ef = entry_raw * (1 + SLIP)
    xf = exit_raw * (1 - SLIP)
    ch = vec_charges(ef, xf, shares)
    gross = shares * (exit_raw - entry_raw)
    net = shares * (xf - ef) - ch
    return dict(shares=shares, gross=gross, charges=ch, net=net,
                ret_bps=1e4 * (exit_raw / entry_raw - 1.0))


def stats(net, ret_bps=None):
    n = len(net)
    if n == 0:
        return dict(n=0, win=0.0, pf=0.0, net=0.0, avg=0.0)
    wins = net > 0
    gp = net[wins].sum()
    gl = -net[~wins].sum()
    return dict(n=int(n), win=round(100.0 * wins.mean(), 2),
                pf=round(gp / gl, 3) if gl > 0 else float("inf"),
                net=round(float(net.sum()), 0), avg=round(float(net.mean()), 1),
                avg_bps=round(float(np.mean(ret_bps)), 1) if ret_bps is not None else None)


if __name__ == "__main__":
    from intraday_paper_engine import calculate_intraday_charges
    rng = np.random.default_rng(0)
    e = rng.uniform(100, 3000, 200)
    x = e * rng.uniform(0.97, 1.03, 200)
    sh = np.floor(NOTIONAL / e)
    mine = vec_charges(e, x, sh)
    theirs = np.array([calculate_intraday_charges(a, b, int(c))["total"]
                       for a, b, c in zip(e, x, sh)])
    print("max abs charge diff vs engine: %.6f" % np.max(np.abs(mine - theirs)))
    d = Data()
    print("panel:", d.D, "days", d.S, "symbols", d.dates[0], "->", d.dates[-1])
    print("IS days", len(d.day_range(IS_RANGE)), " OOS days", len(d.day_range(OOS_RANGE)))
    print("tradeable universe on day 20:", int(d.tradeable(20).sum()))
    print("round-trip cost on Rs%.0f at Rs500: %.1f bps" % (
        NOTIONAL, 1e4 * (vec_charges(500.0, 500.0, np.floor(NOTIONAL / 500))
                         + 2 * SLIP * NOTIONAL) / NOTIONAL))
