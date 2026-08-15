"""outcome_report.py — read-only analysis over stored outcomes.

TELEMETRY ONLY / READ-ONLY. This module never writes to the store and never
touches any trading model. It answers the measurement questions:

  * Top-5 / Top-10 "2x" (>=+100%) rate
  * +30 / +50 / +100 / +200 / +300% hit rates
  * median / average / worst / best return, and max drawdown
  * cohort vs market-cap-matched control vs Nifty vs Midcap
  * Kronos-confirmed vs non-confirmed segmentation (metadata only)

Crucially, this is a SEPARATE analysis surface: the measurement system is kept
structurally apart from the strategy, so nothing here can be (or is) used to
auto-tune Discovery / Conviction / TS / Kronos / Portfolio logic.

Only `complete` (fully-elapsed, priced) outcomes count toward rates by default;
`partial` may be opted-in. `pending` / `missing_data` are always excluded.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

import outcome_store as store
from outcome_tracker import HORIZONS, THRESHOLDS, BENCHMARKS

COUNTABLE = ("complete",)   # statuses that count toward rates by default


def _is_finite_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and math.isfinite(v)


# ── small stats helpers ─────────────────────────────────────────────────────
def _median(xs: Sequence[float]) -> Optional[float]:
    return round(statistics.median(xs), 2) if xs else None


def _mean(xs: Sequence[float]) -> Optional[float]:
    return round(statistics.fmean(xs), 2) if xs else None


def _minmax(xs: Sequence[float]) -> Tuple[Optional[float], Optional[float]]:
    return (round(min(xs), 2), round(max(xs), 2)) if xs else (None, None)


def _rate(hits: int, denom: int) -> Optional[float]:
    return round(hits / denom, 4) if denom else None


# ── core per-cohort stats ───────────────────────────────────────────────────
def cohort_stats(db_path: str = store.DEFAULT_DB, *, cohort: str, horizon_days: int,
                 statuses: Sequence[str] = COUNTABLE) -> Dict[str, Any]:
    """Aggregate outcome stats for one cohort at one horizon."""
    rows = [r for r in store.get_outcome_rows(db_path, cohort=cohort, horizon_days=horizon_days)
            if r["outcome_status"] in statuses and _is_finite_num(r["return_pct"])]
    rets = [r["return_pct"] for r in rows]
    dds = [r["max_drawdown_pct"] for r in rows if _is_finite_num(r["max_drawdown_pct"])]
    lo, hi = _minmax(rets)
    dd_lo, _ = _minmax(dds)

    def thr_rate(t: int) -> Optional[float]:
        denom = sum(1 for r in rows if r.get(f"hit_{t}") is not None)
        hits = sum(1 for r in rows if r.get(f"hit_{t}") == 1)
        return _rate(hits, denom)

    def topk_2x(k: int) -> Optional[float]:
        sub = [r for r in rows if r["rank"] is not None and r["rank"] <= k]
        denom = sum(1 for r in sub if r.get("hit_100") is not None)
        hits = sum(1 for r in sub if r.get("hit_100") == 1)
        return _rate(hits, denom)

    return {
        "cohort": cohort,
        "horizon_days": horizon_days,
        "measured": len(rows),
        "top5_2x_rate": topk_2x(5),
        "top10_2x_rate": topk_2x(10),
        "rate_30": thr_rate(30),
        "rate_50": thr_rate(50),
        "rate_100": thr_rate(100),
        "rate_200": thr_rate(200),
        "rate_300": thr_rate(300),
        "median_return": _median(rets),
        "avg_return": _mean(rets),
        "worst_return": lo,
        "best_return": hi,
        "avg_max_drawdown": _mean(dds),
        "worst_max_drawdown": dd_lo,
    }


# ── benchmark comparison ────────────────────────────────────────────────────
def _benchmark_window_return(db_path: str, index_name: str,
                             start_date: str, target_date: str) -> Optional[float]:
    p0 = store.get_benchmark_close(db_path, index_name=index_name, on_or_before=start_date)
    p1 = store.get_benchmark_close(db_path, index_name=index_name, on_or_before=target_date)
    if p0 and p1 and p0 > 0:
        return round((p1 / p0 - 1.0) * 100.0, 2)
    return None


def benchmark_stats(db_path: str = store.DEFAULT_DB, *, cohort: str, horizon_days: int,
                    indices: Optional[Dict[str, str]] = None) -> Dict[str, Optional[float]]:
    """Average benchmark return over the SAME windows as the cohort's complete
    outcomes (apples-to-apples: each snapshot's own [snapshot_date, target_date])."""
    indices = indices or BENCHMARKS
    rows = [r for r in store.get_outcome_rows(db_path, cohort=cohort, horizon_days=horizon_days)
            if r["outcome_status"] == "complete"]
    out: Dict[str, Optional[float]] = {}
    for name in indices:
        vals = []
        for r in rows:
            br = _benchmark_window_return(db_path, name, r["snapshot_date"], r["target_date"])
            if br is not None:
                vals.append(br)
        out[name] = _mean(vals)
    return out


def compare(db_path: str = store.DEFAULT_DB, *, cohort: str, horizon_days: int,
            control_cohort: str = "control") -> Dict[str, Any]:
    """Compare a cohort against its market-cap control and the index benchmarks."""
    coh = cohort_stats(db_path, cohort=cohort, horizon_days=horizon_days)
    ctrl = cohort_stats(db_path, cohort=control_cohort, horizon_days=horizon_days)
    bench = benchmark_stats(db_path, cohort=cohort, horizon_days=horizon_days)

    def delta(a: Optional[float], b: Optional[float]) -> Optional[float]:
        return round(a - b, 2) if (a is not None and b is not None) else None

    return {
        "cohort": coh,
        "control": ctrl,
        "benchmarks": bench,
        "alpha_vs_control": delta(coh["avg_return"], ctrl["avg_return"]),
        "alpha_vs_nifty": delta(coh["avg_return"], bench.get("NIFTY")),
        "alpha_vs_midcap": delta(coh["avg_return"], bench.get("MIDCAP")),
    }


# ── Kronos segmentation (metadata only) ─────────────────────────────────────
def kronos_segmentation(db_path: str = store.DEFAULT_DB, *, cohort: str,
                        horizon_days: int) -> Dict[str, Any]:
    """Split complete outcomes by Kronos state to later answer 'did Kronos-confirmed
    names outperform?' — WITHOUT ever having used Kronos in the recommendation."""
    rows = [r for r in store.get_outcome_rows(db_path, cohort=cohort, horizon_days=horizon_days)
            if r["outcome_status"] == "complete" and r["return_pct"] is not None]
    seg: Dict[str, List[float]] = {}
    for r in rows:
        seg.setdefault(r.get("kronos_state") or "unavailable", []).append(r["return_pct"])
    return {state: {"n": len(v), "avg_return": _mean(v), "median_return": _median(v),
                    "rate_100": _rate(sum(1 for x in v if x >= 100), len(v))}
            for state, v in sorted(seg.items())}


# ── full summary + text formatting ──────────────────────────────────────────
def summary(db_path: str = store.DEFAULT_DB, *, cohorts: Sequence[str] = ("radar_top10",),
            horizons: Sequence[int] = HORIZONS) -> Dict[str, Any]:
    return {c: {h: compare(db_path, cohort=c, horizon_days=h) for h in horizons}
            for c in cohorts}


def _fmt(v: Optional[float], pct: bool = False, rate: bool = False) -> str:
    if v is None:
        return "   -"
    if rate:
        return f"{v * 100:5.1f}%"
    return f"{v:+6.1f}" + ("%" if pct else "")


def format_report(db_path: str = store.DEFAULT_DB, *,
                  cohorts: Sequence[str] = ("radar_top10",),
                  horizons: Sequence[int] = HORIZONS) -> str:
    lines: List[str] = []
    lines.append("=" * 78)
    lines.append("OUTCOME / FORWARD-VALIDATION REPORT  (telemetry only — read-only)")
    lines.append("=" * 78)
    for cohort in cohorts:
        lines.append("")
        lines.append(f"COHORT: {cohort}")
        lines.append("-" * 78)
        header = (f"{'H':>4} {'n':>3} {'top5_2x':>8} {'top10_2x':>9} "
                  f"{'+30%':>6} {'+50%':>6} {'+100%':>6} {'+200%':>6} {'+300%':>6} "
                  f"{'median':>7} {'avg':>7} {'αctrl':>7} {'αnifty':>7}")
        lines.append(header)
        for h in horizons:
            cmp = compare(db_path, cohort=cohort, horizon_days=h)
            c = cmp["cohort"]
            lines.append(
                f"{h:>4} {c['measured']:>3} "
                f"{_fmt(c['top5_2x_rate'], rate=True):>8} "
                f"{_fmt(c['top10_2x_rate'], rate=True):>9} "
                f"{_fmt(c['rate_30'], rate=True):>6} "
                f"{_fmt(c['rate_50'], rate=True):>6} "
                f"{_fmt(c['rate_100'], rate=True):>6} "
                f"{_fmt(c['rate_200'], rate=True):>6} "
                f"{_fmt(c['rate_300'], rate=True):>6} "
                f"{_fmt(c['median_return'], pct=True):>7} "
                f"{_fmt(c['avg_return'], pct=True):>7} "
                f"{_fmt(cmp['alpha_vs_control'], pct=True):>7} "
                f"{_fmt(cmp['alpha_vs_nifty'], pct=True):>7}")
        # Kronos segmentation at the longest fully-measurable horizon
        lines.append("")
        lines.append("  Kronos segmentation (metadata only — never used in scoring):")
        any_seg = False
        for h in horizons:
            seg = kronos_segmentation(db_path, cohort=cohort, horizon_days=h)
            if seg and any(v["n"] for v in seg.values()):
                any_seg = True
                for state, s in seg.items():
                    lines.append(f"    h={h:>4} {state:<12} n={s['n']:>3} "
                                 f"avg={_fmt(s['avg_return'], pct=True)} "
                                 f"2x_rate={_fmt(s['rate_100'], rate=True)}")
                break
        if not any_seg:
            lines.append("    (no completed outcomes yet)")
    lines.append("")
    lines.append("Notes: rates use `complete` outcomes only (pending/missing_data excluded).")
    lines.append("       ts_score is a YES-count telemetry derivation, not a strategy score.")
    lines.append("       Outcomes are never fed back into any model (measurement is isolated).")
    return "\n".join(lines)
