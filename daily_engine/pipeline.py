"""
daily_engine.pipeline — the single self-contained morning orchestration.

Ties the phases together, reusing existing modules end-to-end:

    regime → working universe → evaluate VIVEK/OUR/Kronos on every name →
    UNION → confluence categories/tiers → entry-readiness/gap/pretrade/risk →
    report → immutable outcome telemetry.

Places NO orders. Kronos failure degrades gracefully. Stale data can never be READY.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List, Optional, Sequence

from daily_engine import (
    settings,
    candidates,
    confluence,
    entry as entry_mod,
    report as report_mod,
    telemetry,
    kronos_confirm,
)


def _regime_and_nifty_ret():
    """One Nifty fetch → regime dict + 1-month Nifty return (for OUR relative strength)."""
    nifty_ret = 0.0
    regime = {"label": "UNKNOWN"}
    try:
        from market_data import get_candles
        from regime import detect_regime

        nifty = get_candles("^NSEI", interval="1d", days=400)
        regime = detect_regime(nifty)
        if nifty is not None and len(nifty) >= 21:
            close = nifty["Close"] if "Close" in nifty.columns else nifty[nifty.columns[3]]
            nifty_ret = float(close.iloc[-1] / close.iloc[-21] - 1.0) * 100.0
    except Exception:
        pass
    return regime, nifty_ret


def run(
    index: Optional[str] = None,
    extra_symbols: Optional[Sequence[str]] = None,
    our_full: bool = False,
    run_kronos: bool = True,
    run_pretrade: bool = True,
    persist: bool = True,
    db_path: Optional[str] = None,
    top_n: int = None,
    max_universe: int = 250,
    only_symbols: Optional[Sequence[str]] = None,
) -> Dict:
    """Execute the full morning pipeline and return a context dict (+ rendered report)."""
    top_n = top_n or settings.TOP_N_WATCHLIST
    started = _dt.datetime.now()

    regime, nifty_ret = _regime_and_nifty_ret()
    regime_label = (regime or {}).get("label", "UNKNOWN")

    universe = candidates.build_working_universe(
        index=index, extra_symbols=extra_symbols, our_full=our_full,
        max_size=max_universe, only_symbols=only_symbols,
    )

    records = candidates.evaluate_universe(universe, nifty_ret_1m=nifty_ret, run_kronos=run_kronos)

    # Drop heavy DataFrames early — nothing downstream needs them.
    for rec in records:
        rec.pop("df", None)

    kronos_available = run_kronos and any(
        (r.get("kronos") or {}).get("state") != kronos_confirm.UNAVAILABLE for r in records
    )

    union = candidates.union_records(records)
    ranked = confluence.rank(union)
    entry_mod.apply(ranked, run_pretrade=run_pretrade)
    summary = confluence.summary(ranked)

    rows_written = 0
    if persist:
        rows_written = telemetry.snapshot_records(ranked, regime_label, db_path=db_path)

    ctx = {
        "date": _dt.date.today().isoformat(),
        "regime": regime,
        "ranked": ranked,
        "summary": summary,
        "top_n": top_n,
        "kronos_available": kronos_available,
        "universe_size": len(universe),
        "union_size": len(union),
        "rows_written": rows_written,
        "elapsed_s": round((_dt.datetime.now() - started).total_seconds(), 1),
    }
    ctx["report_text"] = report_mod.render_text(ctx)
    return ctx


def entry_ready(ctx: Dict) -> List[Dict]:
    return [r for r in ctx.get("ranked", []) if r.get("entry_status") == entry_mod.READY]
