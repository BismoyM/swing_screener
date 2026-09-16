"""Prospective data collection for the multibagger overlay shadow experiment.

This is the piece that makes the experiment stop reading N = 0. It records one
snapshot per arm per day into the EXISTING outcome engine, so the arms accrue
the same forward observations and can later be compared on identical dates.

STANDALONE BY DESIGN. This is deliberately NOT wired into `automate.py` or
`install_schedule.py`: adding a scheduled job would be a production change, and
this experiment is advisory-only. Invoke it manually, or from your own cron,
once you are satisfied with what a dry run reports.

WHAT IT DOES NOT DO
  - does not modify VIVEK, OUR, Conviction V2, ICS, the entry engine, or any
    live configuration
  - does not alter the swing screener's output; it READS `main.run()` and
    classifies the result
  - does not write anything unless `--live` is passed (dry run is the default)
  - does not touch the live cohorts (`control`, `morning_engine`,
    `radar_top10`, `radar_selection_v2`) -- a hard guard refuses to run if an
    arm name ever collides with one

ARM B WAS BLOCKED UNTIL 2026-09-10
  The fundamental arm needs 3-year revenue and profit CAGR. Neither existed in
  this repo, and substituting TTM YoY would silently test a *different*
  hypothesis than the one on record, so arm B was excluded rather than
  approximated. `fetch._compute_growth_cagr` now derives both from four
  audited annual income statements, so the arm collects for real.

  TTM YoY is still not a substitute and is still never used here. If the
  fundamentals feed degrades, arm B stops recording for the day rather than
  building a cohort out of whichever symbols happened to answer first.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import multibagger_overlay_experiment as ox
import outcome_store as store

# ── governance ─────────────────────────────────────────────────────────────
ADVISORY_ONLY = True
PRODUCTION_EFFECT = "NONE"

RUNNABLE_ARMS: Tuple[str, ...] = (ox.ARM_A, ox.ARM_B, ox.ARM_C, ox.ARM_D)
BLOCKED_ARMS: Dict[str, str] = {}

# Arm B only records when enough of the day's symbols actually resolved to a
# PASS/FAIL. A partial fundamentals feed (yfinance throttling mid-run) would
# otherwise yield a cohort selected by fetch order rather than by fundamentals
# -- a bias that would look like a result. Mirrors how a missing benchmark
# stops arms C and D.
FUNDAMENTALS_MIN_COVERAGE = 0.60

LIVE_COHORTS = frozenset({"control", "morning_engine",
                          "radar_top10", "radar_selection_v2"})

# Trend template needs a 200-day SMA plus a 22-day slope lookback and a 52-week
# range, so a full year of trading days is the floor, not a preference.
PRICE_LOOKBACK_DAYS = 400
MIN_BARS_FOR_TREND = 200
RS_PERIOD = 63


def assert_arms_are_isolated(arms: Sequence[str] = RUNNABLE_ARMS) -> None:
    """Refuse to run if an arm name would write into a live cohort."""
    collision = set(arms) & LIVE_COHORTS
    if collision:
        raise RuntimeError(
            "REFUSING TO RUN: overlay arm(s) %s collide with live cohorts. "
            "The shadow experiment must never write into production cohorts."
            % sorted(collision))


# ── providers (injectable, so the runner is testable without the network) ──
def _default_baseline(top_n: int) -> List[Dict[str, Any]]:
    """Arm A = whatever the CURRENT swing screener endorses today.

    `main.run()` prints a report and returns its candidate list; it performs no
    writes, sends nothing, and is not modified here.
    """
    import main
    return list(main.run(fast=True, top_n=top_n) or [])


def _default_prices(symbol: str, days: int):
    from market_data import get_candles_with_source
    df, _source = get_candles_with_source(symbol, days=days)
    return df


def _default_benchmark(days: int):
    from market_data import get_candles_with_source
    df, _source = get_candles_with_source("^NSEI", days=days)
    return df


def _default_fundamentals(symbol: str) -> Dict[str, Any]:
    """Fundamentals for the arm B gates.

    Reads `roe_effective` / `debt_to_equity_ratio` / `revenue_cagr_3y` /
    `profit_cagr_3y` from `fetch.get_fundamentals`. The CAGRs are compounded
    across four audited annual periods -- TTM year-on-year is never used here,
    because it tests a different hypothesis than the one on record.
    """
    from fetch import get_fundamentals
    return get_fundamentals(symbol)


def _default_rs_reference(sample_size: int = 150) -> Dict[str, float]:
    """RS for a broad slice of the universe, used for RANKING ONLY.

    The `rs_rank` hypothesis is defined against the universe, not against the
    screener's own output. Without this the percentile is computed inside an
    already-screened subset, which mechanically discards ~70% of the baseline
    no matter how strong those names are market-wide.
    """
    from universe import get_universe
    syms = list(get_universe())[:sample_size]
    bench = _default_benchmark(PRICE_LOOKBACK_DAYS)
    if bench is None or len(bench) < RS_PERIOD + 1:
        return {}
    out: Dict[str, float] = {}
    for s in syms:
        try:
            df = _default_prices(s, PRICE_LOOKBACK_DAYS)
        except Exception:                                         # noqa: BLE001
            continue
        rs = _relative_strength(df, bench)
        if rs is not None:
            out[s] = rs
    return out


def _weekly(df_daily):
    from patterns.registry import _resample_weekly
    return _resample_weekly(df_daily)


def _relative_strength(df, nifty_df) -> Optional[float]:
    """RS vs Nifty, or None when there is not enough history.

    `technical.relative_strength` falls back to a neutral 1.0 on short input.
    That fallback is indistinguishable from a genuine RS of 1.0, and feeding it
    into a cross-sectional percentile would invent a rank for a symbol that has
    no measurable relative strength. Short series therefore return None.
    """
    if df is None or nifty_df is None:
        return None
    if len(df) < RS_PERIOD + 1 or len(nifty_df) < RS_PERIOD + 1:
        return None
    try:
        from technical import relative_strength
        return float(relative_strength(df, nifty_df, period=RS_PERIOD))
    except Exception:                                             # noqa: BLE001
        return None


# ── relative-strength reference set ────────────────────────────────────────
# The `rs_rank` hypothesis is "RS rank in the top 30% of the UNIVERSE".
# Ranking the screener's own output against itself is NOT that: the baseline is
# an already-screened elite subset, so a fixed 70th-percentile cut mechanically
# discards ~70% of it regardless of how strong those names are relative to the
# market. Supplying a reference set fixes this; without one, the run is labelled
# so the weaker interpretation can never be mistaken for the stated hypothesis.
RS_REFERENCE_BASELINE_ONLY = "baseline_only"
RS_REFERENCE_EXTERNAL = "external_reference_set"
RS_BASELINE_ONLY_CAVEAT = (
    "RS percentile was ranked WITHIN the screener baseline, not against the "
    "broad universe the hypothesis specifies. Arm C/D membership is therefore "
    "relative to an already-screened subset and is NOT a test of "
    "'top 30% of the universe'.")



# ── collection ─────────────────────────────────────────────────────────────
def collect(*, top_n: int = 15,
            limit: Optional[int] = None,
            as_of: Optional[date] = None,
            baseline_provider: Optional[Callable[..., Any]] = None,
            price_provider: Optional[Callable[..., Any]] = None,
            benchmark_provider: Optional[Callable[..., Any]] = None,
            rs_reference_provider: Optional[Callable[..., Any]] = None,
            fundamentals_provider: Optional[Callable[..., Any]] = None,
            ) -> Dict[str, Any]:
    """Classify today's swing baseline into arms A / B / C / D.

    Returns verdicts, entry prices and per-symbol diagnostics. Writes nothing.
    """
    as_of = as_of or date.today()
    baseline_provider = baseline_provider or _default_baseline
    price_provider = price_provider or _default_prices
    benchmark_provider = benchmark_provider or _default_benchmark
    fundamentals_provider = fundamentals_provider or _default_fundamentals

    baseline = list(baseline_provider(top_n) or [])
    if limit is not None:
        baseline = baseline[:limit]

    nifty_df = None
    benchmark_error = None
    try:
        nifty_df = benchmark_provider(PRICE_LOOKBACK_DAYS)
    except Exception as exc:                                      # noqa: BLE001
        benchmark_error = str(exc)

    # The benchmark fetch can also FAIL SILENTLY by returning None or a stub
    # frame. If that goes unnoticed every symbol gets an unknown RS, arms C/D
    # come back empty, and the run looks like a legitimate "nothing qualified"
    # day. That would write false observations into the experiment, so an
    # unusable benchmark is detected explicitly and treated as UNAVAILABLE.
    if nifty_df is None or len(nifty_df) < RS_PERIOD + 1:
        rs_available = False
        if benchmark_error is None:
            benchmark_error = ("benchmark returned %s rows (need %d)"
                               % (0 if nifty_df is None else len(nifty_df),
                                  RS_PERIOD + 1))
        print("[overlay] BENCHMARK UNAVAILABLE (%s) -- relative strength cannot "
              "be computed, so arms C/D are NOT evaluable today" % benchmark_error)
    else:
        rs_available = True

    frames: Dict[str, Any] = {}
    rs_raw: Dict[str, Optional[float]] = {}
    entry_prices: Dict[str, float] = {}
    skipped: List[Dict[str, str]] = []

    for rec in baseline:
        symbol = rec.get("symbol") if isinstance(rec, dict) else getattr(rec, "symbol", None)
        if not symbol:
            continue
        try:
            df = price_provider(symbol, PRICE_LOOKBACK_DAYS)
        except Exception as exc:                                  # noqa: BLE001
            skipped.append({"symbol": symbol, "reason": "price fetch failed: %s" % exc})
            continue
        if df is None or len(df) < MIN_BARS_FOR_TREND:
            skipped.append({"symbol": symbol,
                            "reason": "insufficient history (%s bars, need %d)"
                                      % (0 if df is None else len(df), MIN_BARS_FOR_TREND)})
            continue

        frames[symbol] = df
        rs_raw[symbol] = _relative_strength(df, nifty_df)

        from outcome_tracker import price_on_or_before
        px, _ = price_on_or_before(df, as_of)
        if px is None and isinstance(rec, dict):
            px = rec.get("price")
        if px is not None:
            entry_prices[symbol] = float(px)

    rs_pct = ox.rs_percentiles(rs_raw)

    # Rank against a broad reference set when one is supplied; the reference
    # symbols influence RANKING ONLY and never become arm members.
    rs_reference = RS_REFERENCE_BASELINE_ONLY
    rs_reference_size = 0
    if rs_reference_provider is not None:
        try:
            ref = dict(rs_reference_provider() or {})
        except Exception as exc:                                  # noqa: BLE001
            print("[overlay] RS reference unavailable (%s); ranking within baseline" % exc)
            ref = {}
        if ref:
            merged = dict(ref)
            merged.update(rs_raw)
            ranked = ox.rs_percentiles(merged)
            rs_pct = {s: ranked[s] for s in rs_raw}
            rs_reference = RS_REFERENCE_EXTERNAL
            rs_reference_size = len(ref)

    verdicts: Dict[str, Dict[str, ox.OverlayVerdict]] = {}
    fundamentals_by_symbol: Dict[str, Dict[str, Any]] = {}
    if fundamentals_provider is not None:
        for symbol in frames:
            try:
                fundamentals_by_symbol[symbol] = dict(
                    fundamentals_provider(symbol) or {})
            except Exception as exc:                              # noqa: BLE001
                skipped.append({"symbol": symbol,
                                "reason": "fundamentals failed: %s" % exc})

    for symbol, df in frames.items():
        trend = ox.trend_features(df, rs_percentile=rs_pct.get(symbol))
        vcp = None
        # VCP is only meaningful once the trend template is satisfied; arm D is
        # defined as C + VCP, and evaluating it otherwise just burns time.
        probe = ox.apply_hypotheses(symbol, trend, ox.TREND_HYPOTHESES, ox.ARM_C)
        if probe.included:
            try:
                vcp = ox.evaluate_vcp(symbol, df, _weekly(df))
            except Exception as exc:                              # noqa: BLE001
                skipped.append({"symbol": symbol, "reason": "vcp failed: %s" % exc})
        verdicts[symbol] = ox.assign_arms(
            symbol, fundamentals=fundamentals_by_symbol.get(symbol),
            trend=trend, vcp=vcp)

    # Arm B is only recordable when the fundamentals feed actually answered for
    # most symbols. `insufficient_data` here means the gates read UNKNOWN, so a
    # low ratio signals a degraded feed rather than a genuine leverage/growth
    # rejection.
    resolved = sum(1 for v in verdicts.values()
                   if not v[ox.ARM_B].insufficient_data)
    fundamentals_coverage = (resolved / len(verdicts)) if verdicts else 0.0
    fundamentals_ok = (fundamentals_provider is not None
                       and fundamentals_coverage >= FUNDAMENTALS_MIN_COVERAGE)

    recordable: List[str] = [ox.ARM_A]
    if rs_available:
        recordable += [ox.ARM_C, ox.ARM_D]
    if fundamentals_ok:
        recordable.append(ox.ARM_B)

    return {
        "as_of": as_of.isoformat(),
        "baseline_count": len(baseline),
        "evaluated": len(frames),
        "skipped": skipped,
        "entry_prices": entry_prices,
        "verdicts": verdicts,
        "coverage": ox.coverage(verdicts) if verdicts else None,
        "blocked_arms": dict(BLOCKED_ARMS),
        "rs_reference": rs_reference,
        "rs_reference_size": rs_reference_size,
        "rs_available": rs_available,
        "benchmark_error": benchmark_error,
        "fundamentals_coverage": round(fundamentals_coverage, 3),
        "fundamentals_available": fundamentals_ok,
        "recordable_arms": [a for a in RUNNABLE_ARMS if a in set(recordable)],
        "rs_caveat": (RS_BASELINE_ONLY_CAVEAT
                      if rs_available and rs_reference == RS_REFERENCE_BASELINE_ONLY
                      else None),
    }


def _runnable_only(verdicts: Dict[str, Dict[str, ox.OverlayVerdict]],
                   recordable: Sequence[str] = RUNNABLE_ARMS,
                   ) -> Dict[str, Dict[str, ox.OverlayVerdict]]:
    """Strip blocked / non-evaluable arms so they cannot accrue rows."""
    keep = set(recordable) & set(RUNNABLE_ARMS)
    return {sym: {arm: v for arm, v in arms.items() if arm in keep}
            for sym, arms in verdicts.items()}


def run(db_path: str = store.DEFAULT_DB, *,
        top_n: int = 15,
        limit: Optional[int] = None,
        as_of: Optional[date] = None,
        dry_run: bool = True,
        **providers) -> Dict[str, Any]:
    """Collect and (optionally) record one day of arm snapshots."""
    assert_arms_are_isolated()
    res = collect(top_n=top_n, limit=limit, as_of=as_of, **providers)
    write = ox.record_arm_snapshots(
        db_path,
        snapshot_date=res["as_of"],
        verdicts_by_symbol=_runnable_only(res["verdicts"], res["recordable_arms"]),
        entry_prices=res["entry_prices"],
        dry_run=dry_run,
    )
    res["write"] = write
    return res


# ── reporting ──────────────────────────────────────────────────────────────
def _wrap(text: str, width: int) -> List[str]:
    import textwrap
    return textwrap.wrap(text, width) or [""]


def format_run(res: Dict[str, Any]) -> str:
    L: List[str] = []
    L.append("=" * 78)
    L.append(" MULTIBAGGER OVERLAY — ARM COLLECTION (advisory only)")
    L.append("=" * 78)
    L.append(" date       : %s" % res["as_of"])
    L.append(" EVIDENCE   : SHADOW / PROSPECTIVE")
    L.append(" ACTION     : NONE (records observations only)")
    L.append(" PRODUCTION : %s" % PRODUCTION_EFFECT)
    w = res.get("write") or {}
    L.append(" MODE       : %s" % ("DRY RUN (nothing written)" if w.get("dry_run")
                                   else "LIVE WRITE"))

    L.append("")
    L.append(" BASELINE")
    L.append(" " + "-" * 75)
    L.append("   swing screener returned : %d" % res["baseline_count"])
    L.append("   evaluated (enough bars) : %d" % res["evaluated"])
    L.append("   skipped                 : %d" % len(res["skipped"]))
    for s in res["skipped"][:10]:
        L.append("     - %-14s %s" % (s["symbol"], s["reason"]))

    cov = res.get("coverage")
    if cov:
        L.append("")
        L.append(" ARM ASSIGNMENT (universe = %d evaluated)" % cov["universe"])
        L.append(" " + "-" * 75)
        for arm in RUNNABLE_ARMS:
            a = cov["arms"][arm]
            L.append("   %-26s retained %3d   excluded %3d (%d no-data)"
                     % (ox.ARM_LABELS[arm][:26], a["retained"],
                        a["excluded"], a["excluded_insufficient_data"]))

    L.append("")
    L.append(" RELATIVE STRENGTH REFERENCE")
    L.append(" " + "-" * 75)
    if not res.get("rs_available", True):
        L.append("   \u274c BENCHMARK UNAVAILABLE — %s" % res.get("benchmark_error"))
        for line in _wrap(
                "Relative strength could not be computed, so arms C/D are NOT "
                "evaluable today and will NOT be recorded. Recording them would "
                "log a false 'nothing qualified' observation caused by missing "
                "data rather than by the hypothesis.", 68):
            L.append("     " + line)
    else:
        L.append("   ranked against : %s (n=%d)"
                 % (res.get("rs_reference"), res.get("rs_reference_size", 0)))
        if res.get("rs_caveat"):
            L.append("   \u26a0 CAVEAT")
            for line in _wrap(res["rs_caveat"], 68):
                L.append("     " + line)

    L.append("")
    L.append(" ARMS RECORDABLE TODAY")
    L.append(" " + "-" * 75)
    for arm in RUNNABLE_ARMS:
        mark = "yes" if arm in res.get("recordable_arms", []) else "NO (not evaluable)"
        L.append("   %-28s %s" % (arm, mark))

    L.append("")
    L.append(" BLOCKED ARMS (not collected)")
    L.append(" " + "-" * 75)
    if not res["blocked_arms"]:
        L.append("   none — all four arms are collectable")
    for arm, why in res["blocked_arms"].items():
        L.append("   %s" % ox.ARM_LABELS[arm])
        for line in _wrap(why, 68):
            L.append("     " + line)

    L.append("")
    L.append(" FUNDAMENTALS FEED (gates arm B)")
    L.append(" " + "-" * 75)
    L.append("   resolved to PASS/FAIL   %.0f%% of evaluated symbols"
             % (100.0 * res.get("fundamentals_coverage", 0.0)))
    L.append("   arm B recordable        %s"
             % ("yes" if res.get("fundamentals_available") else
                "NO — below the %.0f%% coverage floor, so a partial feed "
                "cannot select the cohort" % (100.0 * FUNDAMENTALS_MIN_COVERAGE)))

    L.append("")
    L.append(" WRITE")
    L.append(" " + "-" * 75)
    if w.get("dry_run"):
        L.append("   would insert %d snapshot rows (pass --live to record)"
                 % w.get("would_insert", 0))
    else:
        L.append("   inserted %d snapshot rows" % w.get("inserted", 0))

    L.append("=" * 78)
    return "\n".join(L)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--top-n", type=int, default=15,
                   help="how many screener candidates form the baseline arm")
    p.add_argument("--limit", type=int, default=None,
                   help="evaluate only the first N candidates (smoke testing)")
    p.add_argument("--db", default=store.DEFAULT_DB)
    p.add_argument("--rs-reference-size", type=int, default=150,
                   help="universe sample used to rank relative strength; "
                        "0 disables it and falls back to baseline-only ranking "
                        "(which is NOT the stated hypothesis)")
    p.add_argument("--update-outcomes", action="store_true",
                   help="after recording, recompute forward outcomes for every "
                        "stored snapshot (idempotent; this is what makes the "
                        "arms accrue evidence over time)")
    p.add_argument("--live", action="store_true",
                   help="actually record rows (default is a dry run)")
    args = p.parse_args(argv)

    providers = {}
    if args.rs_reference_size > 0:
        providers["rs_reference_provider"] = (
            lambda: _default_rs_reference(args.rs_reference_size))

    res = run(args.db, top_n=args.top_n, limit=args.limit,
              dry_run=not args.live, **providers)
    print(format_run(res))

    if args.update_outcomes:
        if not args.live:
            print("\n[overlay] --update-outcomes ignored during a dry run")
        else:
            import outcome_tracker as tracker
            tally = tracker.update_outcomes(args.db)
            print("\n OUTCOME REFRESH")
            print(" " + "-" * 75)
            for k in ("complete", "partial", "pending", "missing_data"):
                print("   %-14s %d" % (k, tally.get(k, 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
