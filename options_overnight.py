"""Overnight options research run: backtest -> sweeps -> evidence -> report.

Orchestration only. Every decision lives in options_backtest (replay) and
options_learning (evidence tiers); this module just sequences them, so there is
no place here for a rule to quietly diverge from the one that runs live.

WHAT THIS IS NOT
    This does not tune, select or promote anything. It is an in-sample historical
    replay over a single archive, and options_learning caps every observation it
    produces at SUGGESTIVE no matter how good the numbers look. Nothing here can
    reach the live path; that requires prospective paper evidence, which by
    construction cannot be manufactured from history.

    Read the output as "which hypotheses are worth forward-testing", never as
    "which settings to switch to".

Usage::

    python3 options_overnight.py                 # full run, all cached history
    python3 options_overnight.py --quick         # baseline only, no sweeps
    python3 options_overnight.py --symbols NIFTY
    python3 options_overnight.py --no-learn      # skip evidence ingestion
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
import traceback
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

OUT_DIR = os.path.expanduser("~/options_research")

# Index options first: deepest chains, tightest spreads, and the only ones with
# enough weekly expiries to produce a usable sample from a few months of data.
DEFAULT_SYMBOLS = ["NIFTY", "BANKNIFTY"]

# One-at-a-time sweeps, one per hypothesis in options_learning. Stacking these
# is how a 100-trade sample gets overfitted, so the runner never combines them
# except in the explicitly-labelled upper-bound diagnostic below.
#
# wall_ratio is swept far wider than it looks like it should be. Measured on the
# real archive, NSE index chains run 26x-198x above the chain median OI, because
# the median is dragged down by ~85 near-dead far-OTM strikes. A threshold of
# 1.5-3.0 therefore never binds -- it admits essentially every strike -- and the
# sweep returns four identical rows. The range below spans the values that
# actually filter anything.
SWEEPS = [
    ("wall_ratio", [1.5, 3.0, 10.0, 25.0, 50.0, 100.0]),
    ("confluence_tol_pct", [0.3, 0.5, 0.75, 1.0]),
    ("target_pct", [30.0, 50.0, 75.0, 100.0]),
    ("stop_pct", [25.0, 35.0, 50.0]),
    ("max_dte", [3, 7, 14, 30]),
    ("min_touches", [2, 3, 4]),
    ("slippage_pct", [0.0, 1.0, 2.0, 4.0]),
]

# Deliberately overfitted: the best value of every parameter, chosen with full
# hindsight and stacked. This is not a candidate configuration -- it is an UPPER
# BOUND. If the most flattering config the data can produce still loses money,
# no honest subset of it wins, and that is a far stronger negative result than
# any single sweep row. Paired with a zero-slippage twin to separate "the signal
# is weak" from "the costs are heavy".
UPPER_BOUND = {"confluence_tol_pct": 0.3, "max_dte": 7, "min_touches": 3,
               "wall_ratio": 25.0, "stop_pct": 50.0}


def _jsonable(obj: Any) -> Any:
    """Dates and numpy scalars are the two things that break json.dump here."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "item") and not isinstance(obj, (str, bytes)):
        try:
            return obj.item()
        except Exception:
            return str(obj)
    return obj


def _fmt(v: Any, nd: int = 2) -> str:
    if v is None:
        return "--"
    if isinstance(v, float):
        return ("%%.%df" % nd) % v
    return str(v)


def discover_window(provider: Any,
                    symbols: Sequence[str]) -> Optional[Dict[str, date]]:
    """Widest date range the cache actually covers for these symbols."""
    lo: Optional[date] = None
    hi: Optional[date] = None
    per: Dict[str, int] = {}
    for sym in symbols:
        try:
            ds = [d for d in provider.available_dates(sym) if d]
        except Exception as exc:
            logger.warning("available_dates(%s) failed: %s", sym, exc)
            continue
        per[sym] = len(ds)
        if not ds:
            continue
        lo = min(ds) if lo is None else min(lo, min(ds))
        hi = max(ds) if hi is None else max(hi, max(ds))
    if lo is None or hi is None:
        return None
    return {"start": lo, "end": hi, "days_per_symbol": per}


def run(symbols: Sequence[str] = None, quick: bool = False,
        learn: bool = True, out_dir: str = OUT_DIR) -> Dict:
    import options_backtest as bt

    symbols = list(symbols or DEFAULT_SYMBOLS)
    os.makedirs(out_dir, exist_ok=True)
    started = time.time()

    provider = bt.HistoryProvider()
    window = discover_window(provider, symbols)
    if not window:
        return {"ok": False,
                "error": "No cached bhavcopy data for %s. "
                         "Run options_history.py --download first."
                         % ", ".join(symbols)}

    start, end = window["start"], window["end"]
    logger.info("window %s -> %s  %s", start, end, window["days_per_symbol"])

    base_cfg = bt.BacktestConfig()
    result: Dict[str, Any] = {
        "ok": True,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "days_per_symbol": window["days_per_symbol"],
        "symbols": symbols,
        "in_sample_only": True,
        "firewall": ("Historical replay. options_learning caps all of this at "
                     "SUGGESTIVE; promotion requires prospective paper evidence."),
    }

    # -- baseline ----------------------------------------------------------
    logger.info("baseline backtest ...")
    try:
        baseline = bt.run_backtest(symbols, start, end, base_cfg, provider)
    except Exception as exc:
        logger.error("baseline failed: %s", exc)
        return {"ok": False, "error": "baseline backtest failed: %s" % exc,
                "traceback": traceback.format_exc()}

    trades = baseline.get("trades") or []
    result["baseline"] = {
        "stats": baseline.get("stats"),
        "by_symbol": baseline.get("by_symbol"),
        "by_exit_reason": bt.breakdown(trades, "exit_reason"),
        "diagnostics": baseline.get("diagnostics"),
        "ohlc_source": dict(getattr(provider, "ohlc_source", {}) or {}),
    }
    n = (baseline.get("stats") or {}).get("trades", 0)
    logger.info("baseline: %s trades", n)

    # -- sweeps ------------------------------------------------------------
    result["sweeps"] = {}
    if not quick:
        for param, values in SWEEPS:
            logger.info("sweep %s = %s", param, values)
            try:
                rows = bt.sweep(symbols, start, end, param, values,
                                base_cfg, provider)
                result["sweeps"][param] = rows
            except Exception as exc:
                logger.error("sweep %s failed: %s", param, exc)
                result["sweeps"][param] = {"error": str(exc)}

    # -- upper bound -------------------------------------------------------
    # Run AFTER the sweeps so it is unmistakably a diagnostic, not a proposal.
    if not quick:
        logger.info("upper-bound (deliberately overfitted) ...")
        result["upper_bound"] = {"params": dict(UPPER_BOUND), "runs": {}}
        for label, extra in [("with_slippage", {}),
                             ("zero_slippage", {"slippage_pct": 0.0})]:
            try:
                kw = dict(UPPER_BOUND)
                kw.update(extra)
                r = bt.run_backtest(symbols, start, end,
                                    bt.BacktestConfig(**kw), provider)
                result["upper_bound"]["runs"][label] = r.get("stats")
            except Exception as exc:
                logger.error("upper-bound %s failed: %s", label, exc)
                result["upper_bound"]["runs"][label] = {"error": str(exc)}

    # -- evidence ----------------------------------------------------------
    if learn:
        try:
            import options_learning as ol
            ingested = 0
            details = {}
            for param, rows in result["sweeps"].items():
                if isinstance(rows, dict):
                    continue
                try:
                    out = ol.observe_backtest_sweep(
                        param, rows,
                        symbols=symbols,
                        window=(start.isoformat(), end.isoformat()))
                    details[param] = out
                    ingested += int((out or {}).get("written", 0) or 0)
                except Exception as exc:
                    logger.warning("ingest %s failed: %s", param, exc)
                    details[param] = {"error": str(exc)}
            result["evidence"] = {"observations_recorded": ingested,
                                  "per_param": details,
                                  "report": ol.report()}
        except Exception as exc:
            logger.error("evidence stage failed: %s", exc)
            result["evidence"] = {"error": str(exc)}

    result["elapsed_sec"] = round(time.time() - started, 1)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(out_dir, "overnight_%s.json" % stamp)
    with open(path, "w") as fh:
        json.dump(_jsonable(result), fh, indent=2)
    latest = os.path.join(out_dir, "latest.json")
    with open(latest, "w") as fh:
        json.dump(_jsonable(result), fh, indent=2)
    result["output_path"] = path

    md = os.path.join(out_dir, "OPTIONS_BACKTEST_REPORT.md")
    with open(md, "w") as fh:
        fh.write(render_report(result))
    result["report_path"] = md
    return result


def render_report(res: Dict) -> str:
    if not res.get("ok"):
        return "# Options backtest\n\nFAILED: %s\n" % res.get("error")

    L: List[str] = []
    L.append("# Options Backtest - OI/SR Confluence")
    L.append("")
    L.append("Generated %s  |  window %s -> %s  |  %ss"
             % (res.get("generated_at"), res["window"]["start"],
                res["window"]["end"], res.get("elapsed_sec")))
    L.append("")
    L.append("> **In-sample historical replay.** Not evidence of a live edge. "
             "Every observation below is capped at SUGGESTIVE and none of it "
             "can reach production without prospective paper evidence.")
    L.append("")

    b = res.get("baseline", {})
    s = b.get("stats") or {}
    L.append("## Baseline")
    L.append("")
    L.append("| Metric | Value |")
    L.append("|---|---|")
    for label, key, nd in [
        ("Trades", "trades", 0), ("Win rate %", "win_rate", 1),
        ("Gross P&L", "gross_pnl", 0), ("Charges", "charges", 0),
        ("Net P&L", "net_pnl", 0), ("Profit factor", "profit_factor", 2),
        ("Expectancy", "expectancy", 0), ("Max DD", "max_drawdown", 0),
        ("Max DD %", "max_drawdown_pct", 1),
    ]:
        L.append("| %s | %s |" % (label, _fmt(s.get(key), nd)))
    L.append("")

    src = b.get("ohlc_source") or {}
    if src:
        L.append("Underlying OHLC source: %s"
                 % ", ".join("%s=%s" % kv for kv in sorted(src.items())))
        if any(v == "bhavcopy_close_only" for v in src.values()):
            L.append("")
            L.append("> Close-only underlying for some symbols: no intraday "
                     "range, so S/R levels differ from the live model. Treat "
                     "those symbols as indicative only.")
        L.append("")

    for title, key in [("By symbol", "by_symbol"),
                       ("By exit reason", "by_exit_reason")]:
        grp = b.get(key) or {}
        if not grp:
            continue
        L.append("## %s" % title)
        L.append("")
        L.append("| Group | Trades | Win % | Net | PF |")
        L.append("|---|---|---|---|---|")
        for name, st in sorted(grp.items()):
            st = st or {}
            L.append("| %s | %s | %s | %s | %s |"
                     % (name, _fmt(st.get("trades"), 0),
                        _fmt(st.get("win_rate"), 1), _fmt(st.get("net_pnl"), 0),
                        _fmt(st.get("profit_factor"), 2)))
        L.append("")

    sweeps = res.get("sweeps") or {}
    if sweeps:
        L.append("## Sweeps (one parameter at a time)")
        L.append("")
        L.append("Stacking parameters is how a small sample gets overfitted, "
                 "so each is varied alone against a fixed baseline.")
        L.append("")
        for param, rows in sorted(sweeps.items()):
            L.append("### %s" % param)
            L.append("")
            if isinstance(rows, dict):
                L.append("failed: %s" % rows.get("error"))
                L.append("")
                continue
            L.append("| Value | Trades | Win % | Net | PF | MaxDD |")
            L.append("|---|---|---|---|---|---|")
            for r in rows:
                st = r.get("stats") or {}
                L.append("| %s | %s | %s | %s | %s | %s |"
                         % (_fmt(r.get("value")), _fmt(st.get("trades"), 0),
                            _fmt(st.get("win_rate"), 1),
                            _fmt(st.get("net_pnl"), 0),
                            _fmt(st.get("profit_factor"), 2),
                            _fmt(st.get("max_drawdown"), 0)))
            L.append("")

    ub = res.get("upper_bound") or {}
    runs = ub.get("runs") or {}
    if runs:
        L.append("## Upper bound (deliberately overfitted)")
        L.append("")
        L.append("Best value of every parameter, chosen with hindsight and "
                 "stacked: `%s`. Not a candidate configuration -- a ceiling. "
                 "If the most flattering config the data can produce still "
                 "loses, no honest subset of it wins."
                 % ", ".join("%s=%s" % kv
                             for kv in sorted((ub.get("params") or {}).items())))
        L.append("")
        L.append("| Run | Trades | Win % | Gross | Charges | Net | PF |")
        L.append("|---|---|---|---|---|---|---|")
        for label in ("with_slippage", "zero_slippage"):
            st = runs.get(label) or {}
            if "error" in st:
                L.append("| %s | %s | | | | | |" % (label, st["error"]))
                continue
            L.append("| %s | %s | %s | %s | %s | %s | %s |"
                     % (label, _fmt(st.get("trades"), 0),
                        _fmt(st.get("win_rate"), 1), _fmt(st.get("gross_pnl"), 0),
                        _fmt(st.get("charges"), 0), _fmt(st.get("net_pnl"), 0),
                        _fmt(st.get("profit_factor"), 2)))
        L.append("")
        w = (runs.get("with_slippage") or {}).get("net_pnl")
        z = (runs.get("zero_slippage") or {}).get("net_pnl")
        if isinstance(w, (int, float)) and isinstance(z, (int, float)):
            if w < 0 <= z:
                L.append("> The whole apparent edge sits inside the execution "
                         "assumption: profitable only at zero slippage, losing "
                         "at realistic slippage. That is a cost problem the "
                         "signal is not strong enough to carry.")
            elif w < 0 and z < 0:
                L.append("> Negative even at zero slippage and full hindsight. "
                         "The signal itself, not execution cost, is the problem.")
            L.append("")

    ev = res.get("evidence") or {}
    if ev.get("report"):
        L.append("## Evidence tiers")
        L.append("")
        L.append("```json")
        L.append(json.dumps(_jsonable(ev["report"]), indent=2))
        L.append("```")
        L.append("")

    L.append("## What to do with this")
    L.append("")
    L.append("- Do **not** change live config from these numbers.")
    L.append("- Treat the best rows as forward-test candidates only.")
    L.append("- Re-run after paper trading has added genuinely new trades.")
    L.append("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--quick", action="store_true", help="baseline only")
    ap.add_argument("--no-learn", action="store_true")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s")

    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    res = run(syms, quick=args.quick, learn=not args.no_learn, out_dir=args.out)
    if not res.get("ok"):
        print("FAILED: %s" % res.get("error"))
        raise SystemExit(1)

    s = (res.get("baseline") or {}).get("stats") or {}
    print("")
    print("Window   : %s -> %s" % (res["window"]["start"], res["window"]["end"]))
    print("Trades   : %s" % _fmt(s.get("trades"), 0))
    print("Win rate : %s%%" % _fmt(s.get("win_rate"), 1))
    print("Net P&L  : %s (after %s charges)"
          % (_fmt(s.get("net_pnl"), 0), _fmt(s.get("charges"), 0)))
    print("PF       : %s" % _fmt(s.get("profit_factor"), 2))
    print("Report   : %s" % res.get("report_path"))
    print("")
    print("In-sample only. Capped at SUGGESTIVE. Do not change live config.")


if __name__ == "__main__":
    main()
