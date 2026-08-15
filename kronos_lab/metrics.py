"""
metrics.py — pure-numpy evaluation metrics for the Kronos backtest.

No scipy/sklearn dependency (Spearman implemented via average-rank + Pearson) so this
runs in the lightweight Kronos venv. All functions are defensive against NaNs / tiny
samples and return NaN rather than raising.
"""

from typing import Dict, Optional, Sequence

import numpy as np
import pandas as pd


def _clean_pair(a, b):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    m = np.isfinite(a) & np.isfinite(b)
    return a[m], b[m]


def average_rank(x: np.ndarray) -> np.ndarray:
    """Ranks with ties averaged (1-based)."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    ranks[order] = np.arange(1, len(x) + 1, dtype=float)
    # average ties
    _, inv, counts = np.unique(x, return_inverse=True, return_counts=True)
    sums = np.zeros(len(counts))
    np.add.at(sums, inv, ranks)
    avg = sums / counts
    return avg[inv]


def spearman(a, b) -> float:
    """Spearman rank correlation. NaN if <3 points or zero variance."""
    a, b = _clean_pair(a, b)
    if len(a) < 3:
        return float("nan")
    ra, rb = average_rank(a), average_rank(b)
    if np.std(ra) == 0 or np.std(rb) == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def pearson(a, b) -> float:
    a, b = _clean_pair(a, b)
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def safe_mean(x) -> float:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.mean(x)) if len(x) else float("nan")


def safe_median(x) -> float:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.median(x)) if len(x) else float("nan")


def hit_rate(returns) -> float:
    """Fraction of positive forward returns."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    return float(np.mean(r > 0)) if len(r) else float("nan")


def directional_accuracy(pred_up, actual_return) -> float:
    """Fraction where predicted direction matches realised sign (0 return counts as down)."""
    pu = np.asarray(pred_up, dtype=float)
    ar = np.asarray(actual_return, dtype=float)
    m = np.isfinite(pu) & np.isfinite(ar)
    pu, ar = pu[m], ar[m]
    if not len(pu):
        return float("nan")
    return float(np.mean((pu > 0.5) == (ar > 0)))


def false_positive_rate(flag_bullish, actual_return) -> float:
    """Among bullish-flagged cases, fraction whose realised return was <= 0."""
    fb = np.asarray(flag_bullish, dtype=bool)
    ar = np.asarray(actual_return, dtype=float)
    m = np.isfinite(ar)
    fb, ar = fb[m], ar[m]
    sel = ar[fb]
    if not len(sel):
        return float("nan")
    return float(np.mean(sel <= 0))


def cross_sectional_rankic(
    df: pd.DataFrame, signal_col: str, ret_col: str, date_col: str = "formation_date"
) -> Dict[str, float]:
    """Average per-date Spearman(signal, forward return) — the classic RankIC.

    Returns mean IC, IC std, and IR (mean/std) plus number of usable dates.
    """
    ics = []
    for _, g in df.groupby(date_col):
        if len(g) >= 3:
            ic = spearman(g[signal_col].values, g[ret_col].values)
            if np.isfinite(ic):
                ics.append(ic)
    ics = np.asarray(ics, dtype=float)
    if not len(ics):
        return {"rank_ic": float("nan"), "ic_std": float("nan"),
                "ic_ir": float("nan"), "n_dates": 0}
    mean_ic = float(np.mean(ics))
    std_ic = float(np.std(ics))
    return {
        "rank_ic": mean_ic,
        "ic_std": std_ic,
        "ic_ir": float(mean_ic / std_ic) if std_ic > 0 else float("nan"),
        "n_dates": int(len(ics)),
    }


def calibration_by_votes(
    df: pd.DataFrame, vote_col: str, ret_col: str, n_samples: int
) -> pd.DataFrame:
    """Empirical calibration: for each bullish-vote bucket, realised P(up) and mean return.

    Bucketed as '<=4', '5', '6', '7', '8', '9', '10' (for n_samples=10). Answers whether
    "8/10 bullish" really corresponds to a higher hit rate than "5/10".
    """
    rows = []
    votes = df[vote_col].astype(float)
    for v in range(0, n_samples + 1):
        if v < np.ceil(n_samples / 2.0):
            continue  # only report the "leaning bullish" half + tie
        mask = votes == v
        sub = df.loc[mask, ret_col].astype(float).values
        sub = sub[np.isfinite(sub)]
        rows.append({
            "votes": "%d/%d" % (v, n_samples),
            "n": int(len(sub)),
            "emp_prob_up": float(np.mean(sub > 0)) if len(sub) else float("nan"),
            "mean_fwd_ret_pct": float(np.mean(sub)) if len(sub) else float("nan"),
            "median_fwd_ret_pct": float(np.median(sub)) if len(sub) else float("nan"),
        })
    # also an aggregate "<=floor(n/2)" bucket
    low_mask = votes <= np.floor(n_samples / 2.0)
    sub = df.loc[low_mask, ret_col].astype(float).values
    sub = sub[np.isfinite(sub)]
    rows.insert(0, {
        "votes": "<=%d/%d" % (int(np.floor(n_samples / 2.0)), n_samples),
        "n": int(len(sub)),
        "emp_prob_up": float(np.mean(sub > 0)) if len(sub) else float("nan"),
        "mean_fwd_ret_pct": float(np.mean(sub)) if len(sub) else float("nan"),
        "median_fwd_ret_pct": float(np.median(sub)) if len(sub) else float("nan"),
    })
    return pd.DataFrame(rows)


def selection_metrics(returns) -> Dict[str, float]:
    """Summary stats for a *selected* basket's forward returns (percent)."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if not len(r):
        return {"n": 0, "mean_ret_pct": float("nan"), "median_ret_pct": float("nan"),
                "hit_rate": float("nan"), "std_pct": float("nan")}
    return {
        "n": int(len(r)),
        "mean_ret_pct": float(np.mean(r)),
        "median_ret_pct": float(np.median(r)),
        "hit_rate": float(np.mean(r > 0)),
        "std_pct": float(np.std(r)),
    }
