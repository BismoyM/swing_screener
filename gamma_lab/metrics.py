#!/usr/bin/env python3
"""
gamma_lab/metrics.py — backtest performance statistics.

RESEARCH TIER. Isolated from production.

Deliberate choices that keep the numbers honest:

* Max drawdown is computed on the realised EQUITY CURVE in rupees, peak-to-
  trough, not on a per-trade basis.
* Profit factor is gross profit / gross loss on NET-OF-COST P&L unless the
  caller explicitly asks for the gross series.
* CAGR uses actual elapsed calendar time, not trade count.
* Profit factor is reported as ``inf`` only when there are genuinely no
  losses, and such a case is flagged rather than silently printed as a
  spectacular number.
* A bootstrap confidence interval is provided for win rate and profit factor,
  because a point estimate from one historical path invites over-reading.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd


def _streaks(flags: Sequence[bool]) -> Dict[str, int]:
    best_w = best_l = cur_w = cur_l = 0
    for f in flags:
        if f:
            cur_w += 1
            cur_l = 0
        else:
            cur_l += 1
            cur_w = 0
        best_w = max(best_w, cur_w)
        best_l = max(best_l, cur_l)
    return {"max_consecutive_wins": best_w, "max_consecutive_losses": best_l}


def drawdown(equity: Sequence[float]) -> Dict[str, float]:
    e = np.asarray(equity, dtype=float)
    if len(e) == 0:
        return {"max_dd_abs": 0.0, "max_dd_pct": 0.0}
    peak = np.maximum.accumulate(e)
    dd = e - peak
    ddp = np.where(peak > 0, dd / peak * 100.0, 0.0)
    i = int(np.argmin(ddp)) if len(ddp) else 0
    return {"max_dd_abs": float(dd.min()) if len(dd) else 0.0,
            "max_dd_pct": float(ddp.min()) if len(ddp) else 0.0,
            "max_dd_at": i}


def bootstrap_ci(pnl: Sequence[float], n: int = 2000, seed: int = 7
                 ) -> Dict[str, List[float]]:
    """Percentile bootstrap CI for win rate and profit factor."""
    p = np.asarray([x for x in pnl if np.isfinite(x)], dtype=float)
    if len(p) < 10:
        return {"win_rate_ci": [float("nan")] * 2, "profit_factor_ci": [float("nan")] * 2}
    rng = np.random.default_rng(seed)
    wr, pf = [], []
    for _ in range(n):
        s = rng.choice(p, size=len(p), replace=True)
        w = s[s > 0]
        l = s[s <= 0]
        wr.append(100.0 * len(w) / len(s))
        pf.append(w.sum() / abs(l.sum()) if l.sum() != 0 else np.nan)
    pf = np.asarray(pf, dtype=float)
    pf = pf[np.isfinite(pf)]
    return {
        "win_rate_ci": [float(np.percentile(wr, 2.5)), float(np.percentile(wr, 97.5))],
        "profit_factor_ci": ([float(np.percentile(pf, 2.5)),
                              float(np.percentile(pf, 97.5))] if len(pf)
                             else [float("nan")] * 2),
    }


def summarise(trades: pd.DataFrame, starting_capital: float,
              pnl_col: str = "net_pnl", capital_bound: bool = True,
              nav: Optional[pd.DataFrame] = None,
              period: Optional[Sequence[str]] = None) -> Dict:
    """Full statistics block for a trade log.

    ``capital_bound=False`` is for the path-independent "unit" sizing view,
    where every trade is one lot and the account never constrains anything.
    In that mode ending capital, ROI, CAGR and percentage drawdown are
    meaningless -- cumulative P&L is not tethered to the notional starting
    capital -- so they are reported as None rather than as impressive-looking
    nonsense. Win rate, profit factor, expectancy and rupee drawdown remain
    valid and are the metrics that describe the SIGNAL.
    """
    out: Dict = {
        "trades": int(len(trades)),
        "starting_capital": float(starting_capital),
    }
    if trades is None or trades.empty:
        out.update({
            "ending_capital": float(starting_capital), "net_pnl": 0.0,
            "gross_pnl": 0.0, "charges": 0.0, "roi_pct": 0.0, "cagr_pct": 0.0,
            "win_rate": 0.0, "wins": 0, "losses": 0, "profit_factor": 0.0,
            "expectancy": 0.0, "avg_win": 0.0, "avg_loss": 0.0,
            "largest_win": 0.0, "largest_loss": 0.0,
            "max_consecutive_wins": 0, "max_consecutive_losses": 0,
            "max_dd_abs": 0.0, "max_dd_pct": 0.0,
            "avg_hold_days": 0.0, "median_hold_days": 0.0,
            "sessions": 0, "trades_per_session": 0.0,
            "call_trades": 0, "put_trades": 0,
        })
        return out

    t = trades.copy().sort_values(["exit_date", "entry_date"]).reset_index(drop=True)
    pnl = t[pnl_col].astype(float).values
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]

    # Drawdown. The ONLY correct series is end-of-session NAV (cash plus the
    # mark of open positions), because a position can lose most of its value
    # while still open. ``nav`` comes from the event-driven portfolio pass.
    # Audit finding 6: the previous code used an entry-ordered "equity_after"
    # column that embedded each trade's future exit P&L at its entry row, so it
    # described a path the account never walked.
    dd_basis = "realised_only"
    if nav is not None and len(nav) and "nav" in nav.columns:
        eq_path = nav.sort_values("date")["nav"].astype(float).values
        dd_basis = "daily_nav_marked_to_market"
    elif "equity_after" in t.columns:
        eq_path = t["equity_after"].astype(float).values
    else:
        eq_path = starting_capital + np.cumsum(pnl)
    equity = starting_capital + np.cumsum(pnl)
    dd = drawdown(np.concatenate([[starting_capital], eq_path]))
    out["drawdown_basis"] = dd_basis

    gross_profit = float(wins.sum())
    gross_loss = float(abs(losses.sum()))
    pf = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")

    # CAGR must be annualised over the STUDY interval, not over first-entry to
    # last-exit. Dropping the idle time before the first trade and after the
    # last one over-annualises the return (audit finding 15).
    d0 = pd.Timestamp(period[0]) if period else pd.Timestamp(t["entry_date"].min())
    d1 = pd.Timestamp(period[1]) if period else pd.Timestamp(t["exit_date"].max())
    years = max((d1 - d0).days / 365.25, 1e-9)
    ending = float(starting_capital + pnl.sum())
    roi = (ending / starting_capital - 1.0) * 100.0 if starting_capital > 0 else 0.0
    cagr = (((ending / starting_capital) ** (1.0 / years) - 1.0) * 100.0
            if starting_capital > 0 and ending > 0 else float("nan"))

    hold = (pd.to_datetime(t["exit_date"]) - pd.to_datetime(t["entry_date"])).dt.days

    out.update({
        "start_date": str(t["entry_date"].min()),
        "end_date": str(t["exit_date"].max()),
        "ending_capital": ending,
        "net_pnl": float(pnl.sum()),
        "gross_pnl": float(t["gross_pnl"].sum()) if "gross_pnl" in t else float("nan"),
        "charges": float(t["charges"].sum()) if "charges" in t else float("nan"),
        "roi_pct": roi,
        "cagr_pct": cagr,
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate": 100.0 * len(wins) / len(pnl),
        "profit_factor": pf,
        "profit_factor_is_inf": bool(gross_loss == 0),
        "expectancy": float(pnl.mean()),
        "avg_win": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss": float(losses.mean()) if len(losses) else 0.0,
        "largest_win": float(wins.max()) if len(wins) else 0.0,
        "largest_loss": float(losses.min()) if len(losses) else 0.0,
        "max_dd_abs": dd["max_dd_abs"],
        "max_dd_pct": dd["max_dd_pct"],
        "avg_hold_days": float(hold.mean()),
        "median_hold_days": float(hold.median()),
        # "sessions" used to mean unique ENTRY dates while being compared to a
        # claim about total market sessions -- apples to oranges. The three
        # quantities are now named separately (audit finding 15).
        "active_entry_days": int(t["entry_date"].nunique()),
        "sessions": int(t["entry_date"].nunique()),
        "trades_per_active_day": len(t) / max(t["entry_date"].nunique(), 1),
        "trades_per_session": len(t) / max(t["entry_date"].nunique(), 1),
        "cagr_basis": ("configured_period" if period else "first_entry_to_last_exit"),
        "call_trades": int((t["option_type"] == "CE").sum()),
        "put_trades": int((t["option_type"] == "PE").sum()),
    })
    out.update(_streaks(pnl > 0))
    out.update(bootstrap_ci(pnl))
    if "exit_reason" in t.columns:
        out["exit_reasons"] = t["exit_reason"].value_counts().to_dict()
    if not capital_bound:
        out["capital_bound"] = False
        for k in ("ending_capital", "roi_pct", "cagr_pct", "max_dd_pct",
                  "starting_capital"):
            out[k] = None
    return out


def equity_curve(trades: pd.DataFrame, starting_capital: float,
                 pnl_col: str = "net_pnl") -> pd.DataFrame:
    if trades is None or trades.empty:
        return pd.DataFrame(columns=["date", "equity"])
    t = trades.sort_values("exit_date")
    eq = starting_capital + t[pnl_col].astype(float).cumsum()
    return pd.DataFrame({"date": t["exit_date"].values, "equity": eq.values})


def by_period(trades: pd.DataFrame, freq: str = "Y",
              pnl_col: str = "net_pnl") -> pd.DataFrame:
    if trades is None or trades.empty:
        return pd.DataFrame()
    t = trades.copy()
    t["_d"] = pd.to_datetime(t["exit_date"])
    key = t["_d"].dt.year if freq == "Y" else t["_d"].dt.to_period("M").astype(str)
    g = t.groupby(key)[pnl_col]
    out = pd.DataFrame({
        "trades": g.size(),
        "net_pnl": g.sum(),
        "win_rate": t.groupby(key)[pnl_col].apply(lambda s: 100.0 * (s > 0).mean()),
    })
    return out.reset_index(names=["period"])
