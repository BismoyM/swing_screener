"""
daily_engine.report — Phase 10/15: the concise morning report (text + optional HTML).

Renders exactly what the spec asks for and nothing more:
    MARKET · 🤖 KRONOS DISCOVERIES · 🔥 FINAL SHORTLIST (ENTRY READY / WAIT / WATCH /
    AVOID) · concise CONFLUENCE SUMMARY.
No extra 20-metric dump.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List

from daily_engine import entry as _entry
from daily_engine import confluence as _conf


def _fmt_money(x):
    if x is None:
        return "—"
    return "₹%s" % ("{:,.2f}".format(float(x)))


def _kronos_line(rec: Dict) -> str:
    by_h = (rec.get("kronos") or {}).get("by_h") or {}
    parts = []
    for h in (5, 10, 20):
        cell = by_h.get(h) or by_h.get(str(h))
        if cell:
            parts.append("%dD %+.1f%% (p=%.2f)" % (h, cell["exp_move_pct"], cell["prob_up"]))
    return "  ".join(parts) if parts else "n/a"


def _our_str(rec: Dict) -> str:
    our = rec.get("our")
    if not our:
        return "—"
    return "%.0f %s" % (our["score"], our["state"])


def _buckets(ranked: List[Dict]) -> Dict[str, List[Dict]]:
    b = {"READY": [], "WAIT": [], "WATCH": [], "AVOID": []}
    for rec in ranked:
        st = rec.get("entry_status")
        if st == _entry.READY:
            b["READY"].append(rec)
        elif st == _entry.WAIT:
            b["WAIT"].append(rec)
        elif st == _entry.WATCH:
            b["WATCH"].append(rec)
        else:  # INVALID / AVOID
            b["AVOID"].append(rec)
    return b


def render_text(ctx: Dict) -> str:
    regime = ctx.get("regime") or {}
    ranked = ctx.get("ranked") or []
    summary = ctx.get("summary") or {}
    top_n = ctx.get("top_n", 10)

    L = []
    L.append("=" * 64)
    L.append("🔥 DAILY STOCK SHORTLIST — %s" % ctx.get("date", _dt.date.today().isoformat()))
    L.append("=" * 64)

    # ── MARKET ────────────────────────────────────────────────────────────────
    L.append("")
    L.append("MARKET")
    L.append("  Regime : %s %s  (score %s)" % (
        regime.get("emoji", ""), regime.get("label", "UNKNOWN"), regime.get("score", "—")))
    if regime.get("nifty_price") is not None:
        L.append("  Nifty  : %s   RSI %s" % (regime.get("nifty_price"), regime.get("nifty_rsi", "—")))
    if regime.get("description"):
        L.append("  Note   : %s" % regime["description"])
    if ctx.get("kronos_available") is False:
        L.append("  ⚠ Kronos unavailable — confirmation layer skipped (pipeline continued).")

    # ── KRONOS DISCOVERIES ─────────────────────────────────────────────────────
    krecs = [r for r in ranked if r.get("in_kronos")]
    krecs = sorted(krecs, key=lambda r: -(float((r.get("kronos") or {}).get("score") or 0)))
    L.append("")
    L.append("🤖 KRONOS DISCOVERIES (%d)" % len(krecs))
    if not krecs:
        L.append("  none")
    for i, rec in enumerate(krecs, 1):
        L.append("  %d. %-12s  %s" % (i, rec["symbol"], (rec.get("kronos") or {}).get("state", "")))
        L.append("       Kronos : %s" % _kronos_line(rec))
        L.append("       OUR    : %s     VIVEK: %s" % (_our_str(rec), rec.get("vivek", "—")))
        L.append("       Confluence: %s" % rec.get("category", "—"))

    # ── FINAL SHORTLIST ─────────────────────────────────────────────────────────
    b = _buckets(ranked[: max(top_n, len(ranked))])
    L.append("")
    L.append("🔥 FINAL MORNING SHORTLIST")

    L.append("")
    L.append("🥇 ENTRY READY (%d)" % len(b["READY"]))
    for rec in b["READY"]:
        _render_entry(L, rec)
    if not b["READY"]:
        L.append("  none")

    L.append("")
    L.append("⏳ WAIT (%d)" % len(b["WAIT"]))
    for rec in b["WAIT"]:
        L.append("  %-12s VIVEK:%s OUR:%s Kronos:%s — %s" % (
            rec["symbol"], rec.get("vivek", "—"), _our_str(rec),
            (rec.get("kronos") or {}).get("state", "—"),
            "; ".join(rec.get("entry_reasons", [])) or "—"))
    if not b["WAIT"]:
        L.append("  none")

    L.append("")
    L.append("👀 WATCH (%d)" % len(b["WATCH"]))
    for rec in b["WATCH"]:
        L.append("  %-12s %s | OUR:%s VIVEK:%s Kronos:%s" % (
            rec["symbol"], rec.get("category", "—"), _our_str(rec),
            rec.get("vivek", "—"), (rec.get("kronos") or {}).get("state", "—")))
    if not b["WATCH"]:
        L.append("  none")

    L.append("")
    L.append("🚫 AVOID / INVALID (%d)" % len(b["AVOID"]))
    for rec in b["AVOID"]:
        L.append("  %-12s %s — %s" % (
            rec["symbol"], rec.get("entry_status", ""),
            "; ".join(rec.get("entry_reasons", [])) or "—"))
    if not b["AVOID"]:
        L.append("  none")

    # ── CONFLUENCE SUMMARY ──────────────────────────────────────────────────────
    L.append("")
    L.append("CONFLUENCE SUMMARY")
    for cat in _conf.CATEGORY_ORDER:
        L.append("  %-22s %d" % (cat, summary.get(cat, 0)))

    L.append("")
    L.append("-" * 64)
    L.append("Research/decision-support only. No orders were placed. "
             "VIVEK decides setups; OUR confirms; Kronos is short-horizon confirmation/discovery.")
    return "\n".join(L)


def _render_entry(L: List[str], rec: Dict) -> None:
    risk = rec.get("risk") or {}
    L.append("  %s" % rec["symbol"])
    L.append("     VIVEK : %s     OUR: %s     Kronos: %s" % (
        rec.get("vivek", "—"), _our_str(rec), (rec.get("kronos") or {}).get("state", "—")))
    L.append("     Entry : %s   Stop: %s   T1: %s   T2: %s" % (
        _fmt_money(risk.get("entry")), _fmt_money(risk.get("stop")),
        _fmt_money(risk.get("target_1")), _fmt_money(risk.get("target_2"))))
    L.append("     Risk  : %s/sh × %s sh = %s  (capital %s)" % (
        _fmt_money(risk.get("risk_per_share")), risk.get("shares"),
        _fmt_money(risk.get("total_risk")), _fmt_money(risk.get("total_capital"))))
    L.append("     Why   : %s" % ("; ".join(rec.get("entry_reasons", [])) or "—"))


def render_html(ctx: Dict) -> str:
    """Minimal HTML wrapper around the text report (for email embedding)."""
    text = render_text(ctx)
    import html as _html

    return "<pre style='font-family:monospace;font-size:13px'>%s</pre>" % _html.escape(text)
