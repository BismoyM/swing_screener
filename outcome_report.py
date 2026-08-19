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
from outcome_tracker import (
    HORIZONS, THRESHOLDS, BENCHMARKS,
    DISTRIBUTION_BAND_KEYS, DISTRIBUTION_BAND_LABELS,
    classify_distribution_bucket, MEANINGFUL_WIN_MIN_PCT, MULTIBAGGER_MIN_PCT,
)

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


def _pp(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """Edge in percentage points between two rates (fractions). None if either is None."""
    return round((a - b) * 100.0, 1) if (a is not None and b is not None) else None


def _cumulative_rates(returns: Sequence[float],
                      thresholds: Sequence[int] = THRESHOLDS) -> Dict[int, Optional[float]]:
    """Cumulative hit rate (fraction with return >= t) for each threshold, derived
    directly from raw returns so it is correct on ALL stored rows regardless of
    whether the hit_* columns were (re)computed."""
    n = len(returns)
    return {t: _rate(sum(1 for x in returns if x >= t), n) for t in thresholds}


def _distribution(returns: Sequence[float]) -> Dict[str, Dict[str, Any]]:
    """Mutually-exclusive ladder histogram (counts + fraction + label) over returns."""
    counts = {key: 0 for key in DISTRIBUTION_BAND_KEYS}
    for x in returns:
        key = classify_distribution_bucket(x)
        if key:
            counts[key] += 1
    n = len(returns)
    return {key: {"n": counts[key], "pct": _rate(counts[key], n),
                  "label": DISTRIBUTION_BAND_LABELS[key]}
            for key in DISTRIBUTION_BAND_KEYS}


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

    # Cumulative hit rates (>= t), derived from raw returns so they are correct on
    # every stored row (historical rows keep their raw return_pct untouched).
    cumulative = _cumulative_rates(rets)

    def topk_2x(k: int) -> Optional[float]:
        sub = [r["return_pct"] for r in rows if r["rank"] is not None and r["rank"] <= k]
        return _rate(sum(1 for x in sub if x >= MULTIBAGGER_MIN_PCT), len(sub))

    return {
        "cohort": cohort,
        "horizon_days": horizon_days,
        "measured": len(rows),
        "top5_2x_rate": topk_2x(5),
        "top10_2x_rate": topk_2x(10),
        # meaningful-win headline: +30% or better is a success (NOT only 2x)
        "meaningful_win_rate": cumulative.get(MEANINGFUL_WIN_MIN_PCT),
        "multibagger_rate": cumulative.get(MULTIBAGGER_MIN_PCT),
        "rate_30": cumulative.get(30),
        "rate_40": cumulative.get(40),
        "rate_50": cumulative.get(50),
        "rate_100": cumulative.get(100),
        "rate_200": cumulative.get(200),
        "rate_300": cumulative.get(300),
        "cumulative": cumulative,               # {threshold: rate} for all THRESHOLDS
        "distribution": _distribution(rets),    # mutually-exclusive outcome ladder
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


def _benchmark_window_returns(db_path: str, *, cohort: str, horizon_days: int,
                              indices: Dict[str, str]) -> Dict[str, List[float]]:
    """Per-index list of benchmark returns over each complete outcome's own window."""
    rows = [r for r in store.get_outcome_rows(db_path, cohort=cohort, horizon_days=horizon_days)
            if r["outcome_status"] == "complete"]
    series: Dict[str, List[float]] = {name: [] for name in indices}
    for name in indices:
        for r in rows:
            br = _benchmark_window_return(db_path, name, r["snapshot_date"], r["target_date"])
            if br is not None:
                series[name].append(br)
    return series


def benchmark_ladder(db_path: str = store.DEFAULT_DB, *, cohort: str, horizon_days: int,
                     indices: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """Per-index forward-return distribution + cumulative hit rates over the SAME
    windows as the cohort's complete outcomes — so the index can be laddered on
    the exact horizons the cohort was measured on (apples-to-apples)."""
    indices = indices or BENCHMARKS
    series = _benchmark_window_returns(db_path, cohort=cohort, horizon_days=horizon_days,
                                       indices=indices)
    return {name: {"n": len(vals), "avg": _mean(vals),
                   "cumulative": _cumulative_rates(vals),
                   "distribution": _distribution(vals)}
            for name, vals in series.items()}


def compare(db_path: str = store.DEFAULT_DB, *, cohort: str, horizon_days: int,
            control_cohort: str = "control") -> Dict[str, Any]:
    """Compare a cohort against its market-cap control and the index benchmarks.

    Reports BOTH the average-return alpha and — the point of the outcome ladder —
    the per-threshold cumulative hit-rate EDGE (in percentage points) of the
    cohort over the control / Nifty / Midcap at every rung (>=30/40/50/100/200/300)."""
    coh = cohort_stats(db_path, cohort=cohort, horizon_days=horizon_days)
    ctrl = cohort_stats(db_path, cohort=control_cohort, horizon_days=horizon_days)
    bench = benchmark_stats(db_path, cohort=cohort, horizon_days=horizon_days)
    bench_ladder = benchmark_ladder(db_path, cohort=cohort, horizon_days=horizon_days)

    def delta(a: Optional[float], b: Optional[float]) -> Optional[float]:
        return round(a - b, 2) if (a is not None and b is not None) else None

    def edge_vs(other_cumulative: Dict[int, Optional[float]]) -> Dict[int, Optional[float]]:
        return {t: _pp(coh["cumulative"].get(t), other_cumulative.get(t)) for t in THRESHOLDS}

    nifty_cum = bench_ladder.get("NIFTY", {}).get("cumulative", {})
    midcap_cum = bench_ladder.get("MIDCAP", {}).get("cumulative", {})

    return {
        "cohort": coh,
        "control": ctrl,
        "benchmarks": bench,
        "benchmark_ladder": bench_ladder,
        "alpha_vs_control": delta(coh["avg_return"], ctrl["avg_return"]),
        "alpha_vs_nifty": delta(coh["avg_return"], bench.get("NIFTY")),
        "alpha_vs_midcap": delta(coh["avg_return"], bench.get("MIDCAP")),
        # per-rung cumulative hit-rate edge in percentage points (Radar − other)
        "hit_edge_vs_control": edge_vs(ctrl["cumulative"]),
        "hit_edge_vs_nifty": edge_vs(nifty_cum),
        "hit_edge_vs_midcap": edge_vs(midcap_cum),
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
                  f"{'>=30%':>6} {'>=40%':>6} {'>=50%':>6} {'>=100%':>6} {'>=200%':>6} {'>=300%':>6} "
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
                f"{_fmt(c['rate_40'], rate=True):>6} "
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
    lines.append("       rates are CUMULATIVE (>= threshold). >=30% is the meaningful-win bar;")
    lines.append("       >=100% (2x+) / >=200% (3x+) are the exceptional multibagger outcomes.")
    lines.append("       ts_score is a YES-count telemetry derivation, not a strategy score.")
    lines.append("       Outcomes are never fed back into any model (measurement is isolated).")
    return "\n".join(lines)


# ── forward-return distribution ladder (the primary success measure) ─────────
def _fmt_np(n: int, pct: Optional[float]) -> str:
    """'  4 (40.0%)' style cell for a distribution band."""
    return f"{n:>3} ({_fmt(pct, rate=True).strip()})" if pct is not None else f"{n:>3} (  -  )"


def format_ladder_report(db_path: str = store.DEFAULT_DB, *,
                         cohorts: Sequence[str] = ("radar_top10",),
                         horizons: Sequence[int] = HORIZONS,
                         control_cohort: str = "control") -> str:
    """Human-readable FORWARD-RETURN DISTRIBUTION + cumulative hit-rate ladder.

    This is the outcome-ladder view: it judges the cohort by WHERE its forward
    returns land (the full distribution), treats +30–50% as meaningful wins, keeps
    2x+/3x+ as the exceptional multibagger buckets, and shows the per-rung edge of
    the cohort over the market-cap control and Nifty/Midcap. Measurement only."""
    lines: List[str] = []
    lines.append("=" * 78)
    lines.append("FORWARD-RETURN DISTRIBUTION LADDER  (telemetry only — read-only)")
    lines.append("Success = meaningful outperformance (>=30%), not only 2x. 2x+/3x+ kept as")
    lines.append("the exceptional outcomes. Compared vs market-cap control + Nifty/Midcap.")
    lines.append("=" * 78)

    for cohort in cohorts:
        for h in horizons:
            cmp = compare(db_path, cohort=cohort, horizon_days=h,
                          control_cohort=control_cohort)
            coh, ctrl = cmp["cohort"], cmp["control"]
            if not coh["measured"]:
                continue
            lines.append("")
            lines.append(f"COHORT: {cohort}   horizon={h}d   "
                         f"(n={coh['measured']}, control n={ctrl['measured']})")
            lines.append("-" * 78)
            lines.append(f"  Meaningful win (>=30%): {_fmt(coh['meaningful_win_rate'], rate=True).strip()}"
                         f"   |   Multibagger (2x+, >=100%): {_fmt(coh['multibagger_rate'], rate=True).strip()}"
                         f"   |   median={_fmt(coh['median_return'], pct=True).strip()}"
                         f"  avg={_fmt(coh['avg_return'], pct=True).strip()}")

            # ── distribution histogram (mutually-exclusive bands) ──
            lines.append("")
            lines.append(f"  {'Outcome band':<26} {'Radar':>13} {'Control':>13}")
            for key in DISTRIBUTION_BAND_KEYS:
                cb = coh["distribution"][key]
                tb = ctrl["distribution"].get(key, {"n": 0, "pct": None})
                lines.append(f"  {cb['label']:<26} {_fmt_np(cb['n'], cb['pct']):>13} "
                             f"{_fmt_np(tb['n'], tb['pct']):>13}")

            # ── cumulative hit-rate ladder with edges ──
            bl = cmp["benchmark_ladder"]
            nifty_cum = bl.get("NIFTY", {}).get("cumulative", {})
            midcap_cum = bl.get("MIDCAP", {}).get("cumulative", {})
            lines.append("")
            lines.append(f"  {'Cumulative':<12} {'Radar':>7} {'Control':>8} {'Edge':>7} "
                         f"{'Nifty':>7} {'Edge':>7} {'Midcap':>7} {'Edge':>7}")
            for t in THRESHOLDS:
                lines.append(
                    f"  >={t:<10}% {_fmt(coh['cumulative'].get(t), rate=True):>6} "
                    f"{_fmt(ctrl['cumulative'].get(t), rate=True):>8} "
                    f"{_fmt_pp(cmp['hit_edge_vs_control'].get(t)):>7} "
                    f"{_fmt(nifty_cum.get(t), rate=True):>7} "
                    f"{_fmt_pp(cmp['hit_edge_vs_nifty'].get(t)):>7} "
                    f"{_fmt(midcap_cum.get(t), rate=True):>7} "
                    f"{_fmt_pp(cmp['hit_edge_vs_midcap'].get(t)):>7}")

    if len(lines) <= 5:
        lines.append("")
        lines.append("(no completed outcomes yet — distribution ladder populates as forward")
        lines.append(" windows elapse; raw snapshots/returns are preserved meanwhile)")
    lines.append("")
    lines.append("Edge = percentage-point difference in cumulative hit rate (Radar − other).")
    lines.append("Measurement only: never fed back into Discovery / Conviction / TS / Portfolio.")
    return "\n".join(lines)


def _fmt_pp(v: Optional[float]) -> str:
    """Format a percentage-point edge, e.g. '+24.0'."""
    return f"{v:+5.1f}" if v is not None else "   -"
