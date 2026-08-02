# ─────────────────────────────────────────────────────────────
# paper_qa_report.py — QA Report for Test Mode Paper Trading
#
# Generates an end-of-day QA report summarising the full paper
# trading pipeline run under PAPER_TEST_MODE = True.
#
# Run manually: python3 paper_qa_report.py
# Called by:    automate.py paper_eod (when test mode is active)
#
# Architecture tier: PRESENTATION (coordinator only, no business logic)
# ─────────────────────────────────────────────────────────────

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List


def _fmt_inr(v) -> str:
    if v is None:
        return "—"
    try:
        v = float(v)
        if abs(v) >= 1_00_000:
            return f"₹{v/1_00_000:.2f}L"
        return f"₹{v:,.0f}"
    except (TypeError, ValueError):
        return "—"


def _fmt_pct(v, decimals: int = 1) -> str:
    if v is None:
        return "—"
    try:
        sign = "+" if float(v) >= 0 else ""
        return f"{sign}{float(v):.{decimals}f}%"
    except (TypeError, ValueError):
        return "—"


def generate_qa_report() -> Dict[str, Any]:
    """
    Build the full QA report dict.  Safe to call at any time during market hours.
    """
    now = datetime.now()
    report: Dict[str, Any] = {
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"),
        "test_mode": False,
        "regime": "UNKNOWN",
        "sections": {},
        "errors": [],
    }

    # ── 1. Test mode status ────────────────────────────────────────────────────
    try:
        from paper_risk import is_test_mode, PAPER_TEST_MODE, TEST_MODE_SIDEWAYS_OVERRIDES, REGIME_RULES
        report["test_mode"] = is_test_mode()
        report["test_overrides"] = TEST_MODE_SIDEWAYS_OVERRIDES if is_test_mode() else {}
        report["production_sideways"] = REGIME_RULES.get("SIDEWAYS", {})
    except Exception as e:
        report["errors"].append(f"paper_risk import: {e}")

    # ── 2. Market regime ───────────────────────────────────────────────────────
    try:
        from decision_engine import get_market_decision
        from drawdown import get_drawdown_stats
        dd = get_drawdown_stats()
        md = get_market_decision(dd)
        report["regime"] = md.get("regime", "UNKNOWN")
        report["nifty"]  = md.get("nifty_price")
        report["vix"]    = md.get("vix")
        report["regime_score"] = md.get("regime_score")
    except Exception as e:
        report["errors"].append(f"market regime: {e}")

    # ── 3. Paper portfolio state ───────────────────────────────────────────────
    try:
        from paper_engine import get_open_positions, get_portfolio_state, get_all_positions
        positions = get_open_positions()
        state     = get_portfolio_state()
        history   = get_all_positions(limit=500)

        report["sections"]["portfolio"] = {
            "open_positions":    len(positions),
            "total_value":       state.get("total_value"),
            "cash":              state.get("cash"),
            "equity_value":      state.get("equity_value"),
            "total_pnl":         state.get("total_pnl"),
            "total_pnl_pct":     state.get("total_pnl_pct"),
            "positions":         positions,
        }
    except Exception as e:
        report["errors"].append(f"paper_engine: {e}")
        report["sections"]["portfolio"] = {}

    # ── 4. Today's signals ────────────────────────────────────────────────────
    try:
        from opportunity_finder import get_top_opportunities
        opps = get_top_opportunities(n=30)
        today_str = now.strftime("%Y-%m-%d")

        # Classify against test-mode rules
        from paper_risk import get_regime_rules, validate_entry
        regime = report.get("regime", "SIDEWAYS")
        rules  = get_regime_rules(regime)

        candidates: List[Dict] = []
        rejected:   List[Dict] = []

        for o in opps:
            ok, reason = validate_entry(o, market_regime=regime)
            entry = {
                "symbol":     o.get("symbol", "?"),
                "score":      o.get("score", 0),
                "confidence": o.get("confidence", 0),
                "setup":      o.get("setup_type", "—"),
                "sector":     o.get("sector") or o.get("ind", {}).get("sector", "—"),
                "entry":      o.get("entry_low") or o.get("entry"),
                "stop":       o.get("stop"),
                "target_1":   o.get("target_1"),
                "target_2":   o.get("target_2"),
                "rr":         o.get("rr_ratio"),
                "passed":     ok,
                "reason":     reason,
            }
            if ok:
                candidates.append(entry)
            else:
                rejected.append(entry)

        report["sections"]["signals"] = {
            "total_scanned":     len(opps),
            "candidates_passed": len(candidates),
            "candidates_rejected": len(rejected),
            "active_rules": {
                "min_score":      rules.get("min_score"),
                "min_confidence": rules.get("min_confidence"),
                "min_rr":         rules.get("min_rr"),
                "max_positions":  rules.get("max_positions"),
                "size_mult":      rules.get("size_mult"),
            },
            "candidates": candidates,
            "rejected":   rejected[:10],   # show top 10 rejections only
        }
    except Exception as e:
        report["errors"].append(f"opportunity scan: {e}")
        report["sections"]["signals"] = {}

    # ── 5. Today's executions ──────────────────────────────────────────────────
    try:
        from paper_engine import get_all_positions
        all_trades = get_all_positions(limit=500)
        today_str  = now.strftime("%Y-%m-%d")
        todays_trades = [
            t for t in all_trades
            if (t.get("entry_date") or t.get("exit_date") or "").startswith(today_str)
        ]
        report["sections"]["executions"] = {
            "trades_today": len(todays_trades),
            "trades":       todays_trades,
        }
    except Exception as e:
        report["errors"].append(f"trade history: {e}")
        report["sections"]["executions"] = {}

    # ── 6. Pipeline health ─────────────────────────────────────────────────────
    pipeline_checks = {}
    for component, fn in [
        ("scanner",          lambda: __import__("opportunity_finder").get_top_opportunities(n=1)),
        ("paper_engine",     lambda: __import__("paper_engine").get_portfolio_state()),
        ("paper_risk",       lambda: __import__("paper_risk").get_effective_rules()),
        ("decision_engine",  lambda: __import__("decision_engine").get_market_decision()),
    ]:
        try:
            fn()
            pipeline_checks[component] = "✅ OK"
        except Exception as e:
            pipeline_checks[component] = f"❌ {e}"

    report["sections"]["pipeline_health"] = pipeline_checks

    return report


def print_qa_report(report: Dict[str, Any]) -> None:
    """Pretty-print QA report to stdout."""
    sep = "=" * 60
    print(f"\n{sep}")
    print("  🧪 PAPER TRADING QA REPORT")
    print(f"  {report['generated_at']}")
    print(sep)

    tm = report.get("test_mode", False)
    print(f"\n  Mode      : {'🧪 TEST MODE' if tm else '✅ PRODUCTION'}")
    print(f"  Regime    : {report.get('regime', '?')}")
    print(f"  Nifty     : {report.get('nifty', '?')}")
    print(f"  VIX       : {report.get('vix', '?')}")

    if tm:
        print("\n  ── Test Mode Overrides (SIDEWAYS) ──────────────────")
        overrides = report.get("test_overrides", {})
        production = report.get("production_sideways", {})
        for k, v in overrides.items():
            prod_v = production.get(k, "—")
            print(f"    {k:20s}: {prod_v} → {v}  (relaxed for QA)")

    # Signals
    sig = report["sections"].get("signals", {})
    print(f"\n  ── Scanner Results ──────────────────────────────────")
    print(f"    Scanned   : {sig.get('total_scanned', 0)}")
    print(f"    Passed    : {sig.get('candidates_passed', 0)}")
    print(f"    Rejected  : {sig.get('candidates_rejected', 0)}")

    rules = sig.get("active_rules", {})
    print(f"\n  ── Active Rules ─────────────────────────────────────")
    for k, v in rules.items():
        print(f"    {k:20s}: {v}")

    candidates = sig.get("candidates", [])
    if candidates:
        print(f"\n  ── Qualified Candidates ({len(candidates)}) ───────────────────")
        for c in candidates:
            print(f"    {c['symbol']:12s} score={c['score']}  conf={c['confidence']}%  "
                  f"setup={c['setup']}  rr={c.get('rr', '?')}  entry={c.get('entry', '?')}"
                  f"  stop={c.get('stop', '?')}  T1={c.get('target_1', '?')}")

    rejected = sig.get("rejected", [])
    if rejected:
        print(f"\n  ── Top Rejections (showing {len(rejected)}) ─────────────────────")
        for r in rejected:
            print(f"    {r['symbol']:12s} score={r['score']}  reason: {r['reason']}")

    # Portfolio
    port = report["sections"].get("portfolio", {})
    print(f"\n  ── Portfolio ────────────────────────────────────────")
    print(f"    Open positions : {port.get('open_positions', 0)}")
    print(f"    Total value    : {_fmt_inr(port.get('total_value'))}")
    print(f"    Cash           : {_fmt_inr(port.get('cash'))}")
    print(f"    Total P&L      : {_fmt_inr(port.get('total_pnl'))} "
          f"({_fmt_pct(port.get('total_pnl_pct'))})")

    for p in port.get("positions", []):
        sym = p.get("symbol", "?")
        pnl = p.get("unrealised_pnl") or p.get("pnl", 0)
        pct = p.get("unrealised_pct") or 0
        print(f"    {sym:12s} pnl={_fmt_inr(pnl)} ({_fmt_pct(pct)})")

    # Executions
    execs = report["sections"].get("executions", {})
    print(f"\n  ── Today's Trades ({execs.get('trades_today', 0)}) ──────────────────────")
    for t in execs.get("trades", []):
        print(f"    {t.get('symbol','?'):12s} side={t.get('side','?')}  "
              f"qty={t.get('quantity','?')}  price={t.get('entry_price','?')}")

    # Pipeline health
    health = report["sections"].get("pipeline_health", {})
    print(f"\n  ── Pipeline Health ──────────────────────────────────")
    for comp, status in health.items():
        print(f"    {comp:20s}: {status}")

    if report.get("errors"):
        print(f"\n  ── Errors ({len(report['errors'])}) ──────────────────────────────────")
        for e in report["errors"]:
            print(f"    ⚠ {e}")

    print(f"\n{sep}\n")


if __name__ == "__main__":
    r = generate_qa_report()
    print_qa_report(r)
    # Also save JSON for dashboard/email
    out_path = f"/tmp/paper_qa_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
    with open(out_path, "w") as f:
        # positions may contain non-serialisable objects — coerce to str where needed
        json.dump(r, f, default=str, indent=2)
    print(f"JSON saved to {out_path}")
