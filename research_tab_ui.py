"""
research_tab_ui.py — Dashboard Phase 11 Research tab.

Presentation / observability only. Reads data from:
  - phase9.db            (read-only SQLite)
  - PHASE10_SMA200_OOS_REPORT.md  (canonical markdown report, runtime-parsed)
  - PHASE8_OOS_VALIDATION_REPORT.md (may not exist — shows Data unavailable)

Never modifies strategy engines, paper trading, or broker behaviour.
No independent yfinance calls outside the Section G browser — uses existing
market_data / cache layer.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import streamlit as st

from ui_components import (
    empty_state,
    inr,
    metric_card,
    section_header,
    warn_card,
)

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
_ROOT = os.path.dirname(os.path.abspath(__file__))
_PHASE9_DB = os.path.join(_ROOT, "phase9.db")
_PHASE5_REPORT  = os.path.join(_ROOT, "PHASE5_EDGE_TRIGGER_REPORT.md")
_PHASE6_REPORT  = os.path.join(_ROOT, "PHASE6_EXIT_ISOLATION_REPORT.md")
_PHASE8_REPORT  = os.path.join(_ROOT, "PHASE8_OOS_VALIDATION_REPORT.md")
_PHASE10_REPORT = os.path.join(_ROOT, "PHASE10_SMA200_OOS_REPORT.md")


# ── helpers ───────────────────────────────────────────────────────────────────

def _ist_today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


def _clean_num(s: str) -> Optional[float]:
    """Strip ₹ / % / commas and return float, or None on failure."""
    try:
        return float(re.sub(r"[₹,%\s]", "", s))
    except (ValueError, TypeError):
        return None


# ── data loaders ──────────────────────────────────────────────────────────────

@st.cache_data(ttl=300)
def _parse_phase10_report(path: str) -> Optional[dict]:
    """
    Parse PHASE10_SMA200_OOS_REPORT.md at runtime.
    Returns dict with metrics / decision / run_date, or None if unavailable.
    """
    if not os.path.exists(path):
        return None
    try:
        text = open(path, encoding="utf-8").read()
        lines = text.splitlines()

        result: dict = {}

        # Header metadata (first 10 lines)
        for line in lines[:10]:
            if line.startswith("Run date:"):
                result["run_date"] = line.split(":", 1)[1].strip()
            elif line.startswith("OOS period:"):
                result["oos_period"] = line.split(":", 1)[1].strip()

        # Results Summary table
        in_summary = False
        header_seen = False
        metrics: Dict[str, Tuple[str, str]] = {}

        for line in lines:
            if "## Results Summary" in line:
                in_summary = True
                continue
            if not in_summary:
                continue
            if line.startswith("| Metric") or line.startswith("| metric"):
                header_seen = True
                continue
            if header_seen and line.startswith("|---"):
                continue
            if header_seen and line.startswith("|"):
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if len(cells) >= 3:
                    metrics[cells[0]] = (cells[1], cells[2])
            elif header_seen and not line.startswith("|"):
                # Table ended
                break

        result["metrics"] = metrics

        # Decision line (first non-empty line after "## Decision")
        for i, line in enumerate(lines):
            if line.strip() == "## Decision":
                for j in range(i + 1, min(i + 6, len(lines))):
                    stripped = lines[j].strip()
                    if stripped and not stripped.startswith("#"):
                        result["decision"] = stripped
                        break
                break

        if not metrics or "decision" not in result:
            logger.warning("research_tab: Phase 10 report parsed but incomplete")
            return None

        return result

    except Exception as exc:
        logger.warning("research_tab: failed to parse Phase 10 report: %s", exc)
        return None


@st.cache_data(ttl=300)
def _parse_phase5_report(path: str) -> Optional[dict]:
    """Parse PHASE5_EDGE_TRIGGER_REPORT.md. Returns {run_date, oos_period, metrics, decision} or None."""
    if not os.path.exists(path):
        return None
    try:
        text  = open(path, encoding="utf-8").read()
        lines = text.splitlines()
        result: dict = {}
        for line in lines[:5]:
            if line.startswith("Run date:"):
                result["run_date"] = line.split(":", 1)[1].strip()
            elif line.startswith("OOS period:"):
                result["oos_period"] = line.split(":", 1)[1].strip()

        in_summary   = False
        header_seen  = False
        metrics: Dict[str, Tuple[str, str]] = {}
        for line in lines:
            if "## Results Summary" in line:
                in_summary = True
                continue
            if not in_summary:
                continue
            if line.startswith("| Metric") or line.startswith("| metric"):
                header_seen = True
                continue
            if header_seen and line.startswith("|---"):
                continue
            if header_seen and line.startswith("|"):
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if len(cells) >= 3:
                    metrics[cells[0]] = (cells[1], cells[2])
            elif header_seen and not line.startswith("|"):
                break
        result["metrics"] = metrics

        for i, line in enumerate(lines):
            if line.strip() == "## Decision":
                for j in range(i + 1, min(i + 6, len(lines))):
                    stripped = lines[j].strip()
                    if stripped and not stripped.startswith("#"):
                        result["decision"] = stripped
                        break
                break

        if "decision" not in result:
            return None
        return result
    except Exception as exc:
        logger.warning("research_tab: failed to parse Phase 5 report: %s", exc)
        return None


@st.cache_data(ttl=300)
def _parse_phase6_report(path: str) -> Optional[dict]:
    """Parse PHASE6_EXIT_ISOLATION_REPORT.md. Returns {run_date, oos_period, metrics, decision} or None."""
    if not os.path.exists(path):
        return None
    try:
        text  = open(path, encoding="utf-8").read()
        lines = text.splitlines()
        result: dict = {}
        for line in lines[:5]:
            if line.startswith("Run date:"):
                result["run_date"] = line.split(":", 1)[1].strip()
            elif line.startswith("OOS period:"):
                result["oos_period"] = line.split(":", 1)[1].strip()

        in_summary  = False
        header_seen = False
        metrics: Dict[str, Tuple[str, str, str]] = {}
        for line in lines:
            if "## Results Summary" in line:
                in_summary = True
                continue
            if not in_summary:
                continue
            if line.startswith("| Metric") or line.startswith("| metric"):
                header_seen = True
                continue
            if header_seen and line.startswith("|---"):
                continue
            if header_seen and line.startswith("|"):
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if len(cells) >= 4:
                    metrics[cells[0]] = (cells[1], cells[2], cells[3])
            elif header_seen and not line.startswith("|"):
                break
        result["metrics"] = metrics

        for i, line in enumerate(lines):
            if line.strip() == "## Decision":
                for j in range(i + 1, min(i + 6, len(lines))):
                    stripped = lines[j].strip()
                    if stripped and not stripped.startswith("#"):
                        result["decision"] = stripped
                        break
                break

        if "decision" not in result:
            return None
        return result
    except Exception as exc:
        logger.warning("research_tab: failed to parse Phase 6 report: %s", exc)
        return None


@st.cache_data(ttl=60)
def _load_phase9_summary(db_path: str = _PHASE9_DB) -> dict:
    """Read phase9.db read-only and return compact summary for the Research tab."""
    empty: dict = {
        "open": 0, "closed": 0, "pending": 0,
        "realized_pnl": 0.0, "profit_factor": None,
        "run_date": None, "run_status": None,
        "our_signals": 0,
        "available": False,
    }
    if not os.path.exists(db_path):
        return empty
    try:
        uri = f"file:{os.path.abspath(db_path)}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)

        open_n = conn.execute(
            "SELECT COUNT(*) FROM p9_vivek_positions WHERE status='OPEN'"
        ).fetchone()[0]
        closed_n = conn.execute(
            "SELECT COUNT(*) FROM p9_vivek_positions WHERE status='CLOSED'"
        ).fetchone()[0]
        pending_n = conn.execute(
            "SELECT COUNT(*) FROM p9_vivek_positions WHERE status='PENDING'"
        ).fetchone()[0]
        realized = float(
            conn.execute(
                "SELECT COALESCE(SUM(net_pnl),0.0) FROM p9_vivek_positions WHERE status='CLOSED'"
            ).fetchone()[0]
        )

        wins = float(
            conn.execute(
                "SELECT COALESCE(SUM(net_pnl),0) FROM p9_vivek_positions "
                "WHERE status='CLOSED' AND net_pnl>0"
            ).fetchone()[0]
        )
        losses = float(
            conn.execute(
                "SELECT COALESCE(SUM(net_pnl),0) FROM p9_vivek_positions "
                "WHERE status='CLOSED' AND net_pnl<0"
            ).fetchone()[0]
        )
        pf = round(wins / abs(losses), 2) if losses < 0 and wins > 0 else None

        our_n = conn.execute("SELECT COUNT(*) FROM p9_our_shadow").fetchone()[0]

        run_row = conn.execute(
            "SELECT run_id, status FROM p9_run_log ORDER BY id DESC LIMIT 1"
        ).fetchone()

        conn.close()
        return {
            "open": open_n,
            "closed": closed_n,
            "pending": pending_n,
            "realized_pnl": realized,
            "profit_factor": pf,
            "run_date": run_row[0] if run_row else None,
            "run_status": run_row[1] if run_row else None,
            "our_signals": our_n,
            "available": True,
        }
    except Exception as exc:
        logger.warning("research_tab: phase9 summary error: %s", exc)
        return empty


@st.cache_data(ttl=60)
def _load_confluence_data(db_path: str = _PHASE9_DB) -> dict:
    """
    Compare latest-run VIVEK positions vs OUR shadow signals.
    Returns counts: agree / vivek_only / our_only and symbol lists.
    """
    empty = {"agree": [], "vivek_only": [], "our_only": [], "available": False}
    if not os.path.exists(db_path):
        return empty
    try:
        uri = f"file:{os.path.abspath(db_path)}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row

        run_row = conn.execute(
            "SELECT run_id FROM p9_run_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not run_row:
            conn.close()
            return empty

        today = run_row["run_id"]

        vivek_syms = set(
            r["symbol"]
            for r in conn.execute(
                "SELECT symbol FROM p9_vivek_positions "
                "WHERE status IN ('OPEN','PENDING') AND run_id=?",
                (today,),
            ).fetchall()
        )
        our_syms = set(
            r["symbol"]
            for r in conn.execute(
                "SELECT symbol FROM p9_our_shadow WHERE run_id=?", (today,)
            ).fetchall()
        )
        conn.close()

        agree = sorted(vivek_syms & our_syms)
        vivek_only = sorted(vivek_syms - our_syms)
        our_only = sorted(our_syms - vivek_syms)

        return {
            "agree": agree,
            "vivek_only": vivek_only,
            "our_only": our_only,
            "available": True,
            "run_date": today,
        }
    except Exception as exc:
        logger.warning("research_tab: confluence load error: %s", exc)
        return empty


# ── Section A — Strategy Status ───────────────────────────────────────────────

def render_strategy_status() -> None:
    st.markdown(section_header("STRATEGY ARCHITECTURE"), unsafe_allow_html=True)
    cols = st.columns(4)
    cards = [
        ("🥇 VIVEK", "PRIMARY", "Forward paper validation · CONFIRMED_BUY only", "gain"),
        ("🔬 OUR", "RESEARCH / SHADOW", "Signal recording only · no paper positions", "neutral"),
        ("⭐ CONFLUENCE", "COMPARISON ONLY", "Agreement check · does NOT generate trades", "neutral"),
        ("🧪 SMA200", "RESEARCH ONLY", "Not enabled in paper trading · OOS INCONCLUSIVE", "neutral"),
    ]
    for col, (label, value, sub, variant) in zip(cols, cards):
        with col:
            st.markdown(
                metric_card(label, value, sub=sub, variant=variant),
                unsafe_allow_html=True,
            )


# ── Section B — Phase 9 Forward Test Summary ──────────────────────────────────

def render_phase9_summary(summary: dict) -> None:
    st.markdown(section_header("PHASE 9 — VIVEK FORWARD PAPER TEST"), unsafe_allow_html=True)

    if not summary["available"]:
        warn_card("phase9.db not found — forward paper data unavailable.")
        return

    c1, c2, c3, c4, c5 = st.columns(5)
    pf_str = f"{summary['profit_factor']:.2f}" if summary["profit_factor"] else "—"
    pnl_variant = (
        "gain" if summary["realized_pnl"] > 0
        else "loss" if summary["realized_pnl"] < 0
        else "neutral"
    )
    with c1:
        st.markdown(metric_card("Open", str(summary["open"]), sub="positions"), unsafe_allow_html=True)
    with c2:
        st.markdown(metric_card("Pending", str(summary["pending"]), sub="entry next session"), unsafe_allow_html=True)
    with c3:
        st.markdown(metric_card("Closed", str(summary["closed"]), sub="completed trades"), unsafe_allow_html=True)
    with c4:
        st.markdown(
            metric_card("Realized P&L", inr(summary["realized_pnl"]), variant=pnl_variant),
            unsafe_allow_html=True,
        )
    with c5:
        st.markdown(metric_card("Profit Factor", pf_str, sub="closed trades only"), unsafe_allow_html=True)

    run_info = summary["run_date"] or "—"
    st.caption(
        f"Last run: {run_info}  ·  OUR shadow signals recorded: {summary['our_signals']}  "
        f"·  For full paper detail → **Strategy Center** tab"
    )

    if summary["open"] == 0 and summary["closed"] == 0:
        st.markdown(
            empty_state(
                "📋",
                "No VIVEK paper positions yet",
                "CONFIRMED_BUY positions appear after the morning scan.",
            ),
            unsafe_allow_html=True,
        )


# ── Section C — Historical Validation ────────────────────────────────────────

def render_historical_validation() -> None:
    st.markdown(section_header("HISTORICAL VALIDATION"), unsafe_allow_html=True)

    tab_p8, tab_p10 = st.tabs(["Phase 8 — Genuine OOS", "Phase 10 — SMA200 Research"])

    with tab_p8:
        _render_phase8()

    with tab_p10:
        _render_phase10()


def _render_phase8() -> None:
    phase8_exists = os.path.exists(_PHASE8_REPORT)

    if not phase8_exists:
        warn_card(
            "PHASE8_OOS_VALIDATION_REPORT.md not found. "
            "Phase 8 Genuine OOS results are unavailable — data will not be fabricated.",
            style="border-left:4px solid #f59e0b;",
        )
        st.markdown(
            """
            <div style="padding:16px;background:var(--surface,#1a1a2e);
                        border-radius:8px;margin-top:8px;">
              <p style="color:#888;font-size:13px;margin:0;">
                <strong>Phase 8 — Genuine OOS</strong>
                (Period: 2022-01-01 → 2025-03-01 · Universe: 50 symbols)<br><br>
                VIVEK results: <span style="color:#f59e0b;">Data unavailable</span><br>
                OUR results:   <span style="color:#f59e0b;">Data unavailable</span>
              </p>
              <p style="color:#666;font-size:11px;margin:8px 0 0;">
                Re-run the Phase 8 validation script and commit
                PHASE8_OOS_VALIDATION_REPORT.md to display verified numbers here.
              </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    # If the report ever exists, read and display it here.
    # (Implementation deferred until the report is committed.)
    st.info("Phase 8 report found — display logic pending implementation.")


def _render_phase10() -> None:
    report = _parse_phase10_report(_PHASE10_REPORT)

    if report is None:
        warn_card(
            "PHASE10_SMA200_OOS_REPORT.md missing or unreadable. "
            "Phase 10 results are unavailable.",
            style="border-left:4px solid #f59e0b;",
        )
        return

    metrics = report.get("metrics", {})
    decision = report.get("decision", "UNKNOWN")
    run_date = report.get("run_date", "—")
    oos_period = report.get("oos_period", "—")

    st.markdown(
        f"<p style='color:#888;font-size:12px;margin:0 0 12px;'>"
        f"Run: {run_date} · OOS period: {oos_period}</p>",
        unsafe_allow_html=True,
    )

    def _metric_pair(key: str) -> Tuple[str, str]:
        vals = metrics.get(key, ("—", "—"))
        return vals[0], vals[1]

    # Comparison cards
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**VIVEK BASELINE** *(no SMA200 filter)*")
        tc, _ = _metric_pair("trade_count")
        pf, _ = _metric_pair("profit_factor")
        pnl, _ = _metric_pair("net_pnl")
        dd, _ = _metric_pair("max_drawdown")
        st.markdown(
            metric_card("Trades", tc) + metric_card("Profit Factor", pf),
            unsafe_allow_html=True,
        )
        st.markdown(
            metric_card("Net P&L", pnl) + metric_card("Max Drawdown", dd),
            unsafe_allow_html=True,
        )

    with c2:
        st.markdown("**VIVEK + SMA200 FILTER** *(research variant)*")
        _, tc2 = _metric_pair("trade_count")
        _, pf2 = _metric_pair("profit_factor")
        _, pnl2 = _metric_pair("net_pnl")
        _, dd2 = _metric_pair("max_drawdown")
        st.markdown(
            metric_card("Trades", tc2) + metric_card("Profit Factor", pf2),
            unsafe_allow_html=True,
        )
        st.markdown(
            metric_card("Net P&L", pnl2) + metric_card("Max Drawdown", dd2),
            unsafe_allow_html=True,
        )

    verdict_color = "#f59e0b" if "INCONCLUSIVE" in decision else "#22c55e"
    st.markdown(
        f"""
        <div style="margin-top:16px;padding:12px 18px;background:var(--surface,#1a1a2e);
                    border-left:4px solid {verdict_color};border-radius:6px;">
          <span style="color:{verdict_color};font-weight:700;font-size:13px;">
            VERDICT: {decision}
          </span><br>
          <span style="color:#aaa;font-size:12px;">
            SMA200 is <strong>NOT enabled</strong> in VIVEK paper trading.
            Gather more forward data before adoption or rejection.
          </span>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── Section D — Research Timeline ────────────────────────────────────────────

_TIMELINE: List[dict] = [
    {
        "phase": "Phase 5",
        "name": "Edge Trigger",
        "description": "OUR: crossup-only entry, eliminates repeated signals while score stays elevated",
        "status": "DATA UNAVAILABLE",
        "production": "RESEARCH ONLY",
        "color": "#6b7280",
        "report_file": _PHASE5_REPORT,
        "parser": "_parse_phase5_report",
    },
    {
        "phase": "Phase 6",
        "name": "Exit Isolation",
        "description": "OUR entry + VIVEK exit — demonstrated exit mechanics improvement",
        "status": "DATA UNAVAILABLE",
        "production": "RESEARCH ONLY",
        "color": "#6b7280",
        "report_file": _PHASE6_REPORT,
        "parser": "_parse_phase6_report",
    },
    {
        "phase": "Phase 7",
        "name": "Strategy Championship",
        "description": "OUR vs VIVEK in fair IS/OOS comparison — VIVEK won overall",
        "status": "CODE BROKEN (missing phase4_fair_comparison)",
        "production": "RESEARCH ONLY",
        "color": "#f59e0b",
    },
    {
        "phase": "Phase 8",
        "name": "Genuine OOS",
        "description": "Period 2022-01-01 → 2025-03-01 · VIVEK: supportive · OUR: descriptive only",
        "status": "DATA UNAVAILABLE",
        "production": "RESEARCH ONLY",
        "color": "#6b7280",
    },
    {
        "phase": "Phase 9",
        "name": "Forward Paper Validation",
        "description": "VIVEK paper trading · CONFIRMED_BUY only · OUR shadow-only",
        "status": "ONGOING",
        "production": "PAPER",
        "color": "#22c55e",
    },
    {
        "phase": "Phase 10",
        "name": "SMA200 Structure Filter",
        "description": "OOS 2025-01-01 → 2026-08-11 · VIVEK baseline PF 1.64 vs filtered PF 1.96",
        "status": "OOS INCONCLUSIVE",
        "production": "RESEARCH ONLY",
        "color": "#f59e0b",
    },
]


def render_research_timeline() -> None:
    st.markdown(section_header("RESEARCH PROGRESSION"), unsafe_allow_html=True)
    st.caption(
        "Earlier experiments are exploratory. Later phases carry more weight. "
        "Phase 9 (forward paper) is the current live evidence source."
    )

    _parsers = {
        "_parse_phase5_report": _parse_phase5_report,
        "_parse_phase6_report": _parse_phase6_report,
    }

    for entry in _TIMELINE:
        # Resolve dynamic status from report file if available
        status = entry["status"]
        color  = entry["color"]

        report_file = entry.get("report_file")
        parser_name = entry.get("parser")
        if report_file and parser_name and os.path.exists(report_file):
            parser_fn = _parsers.get(parser_name)
            if parser_fn:
                parsed = parser_fn(report_file)
                if parsed and "decision" in parsed:
                    decision = parsed["decision"]
                    status   = decision
                    # Color by decision type
                    if "WINS" in decision or "PREFERRED" in decision:
                        if "INCONCLUSIVE" not in decision:
                            color = "#22c55e"
                    if "INCONCLUSIVE" in decision:
                        color = "#f59e0b"

        prod_color = {
            "PAPER": "#22c55e",
            "LIVE": "#22c55e",
            "RESEARCH ONLY": "#6b7280",
            "REJECTED": "#ef4444",
            "INCONCLUSIVE": "#f59e0b",
        }.get(entry["production"], "#6b7280")

        st.markdown(
            f"""
            <div style="display:flex;gap:12px;align-items:flex-start;
                        margin-bottom:8px;padding:10px 14px;
                        background:var(--surface,#111);border-radius:6px;
                        border-left:3px solid {color};">
              <div style="min-width:80px;">
                <span style="font-size:11px;color:#888;">{entry['phase']}</span><br>
                <span style="font-size:13px;font-weight:700;color:#ccc;">{entry['name']}</span>
              </div>
              <div style="flex:1;">
                <span style="font-size:12px;color:#aaa;">{entry['description']}</span>
              </div>
              <div style="text-align:right;min-width:170px;">
                <span style="font-size:11px;color:{color};font-weight:600;">
                  {status}
                </span><br>
                <span style="font-size:10px;color:{prod_color};
                             background:rgba(0,0,0,0.3);padding:1px 6px;border-radius:3px;">
                  {entry['production']}
                </span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ── Section E — Confluence Summary ───────────────────────────────────────────

def render_confluence_summary(conf: dict) -> None:
    st.markdown(section_header("CONFLUENCE"), unsafe_allow_html=True)
    st.markdown(
        """
        <div style="font-size:12px;color:#888;margin-bottom:12px;">
          Confluence checks whether VIVEK and OUR agree — it is a comparison layer, NOT a
          third strategy. An OUR-only signal is never turned into a paper trade.
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not conf["available"]:
        st.markdown(
            empty_state("📭", "No confluence data", "Run the morning scan to populate signals."),
            unsafe_allow_html=True,
        )
        return

    run_date = conf.get("run_date", "—")
    agree = conf["agree"]
    vivek_only = conf["vivek_only"]
    our_only = conf["our_only"]

    c1, c2, c3 = st.columns(3)
    with c1:
        color = "#22c55e" if agree else "#6b7280"
        st.markdown(
            f'<div style="padding:12px;background:var(--surface,#111);border-radius:6px;'
            f'border:1px solid {color};">'
            f'<div style="color:{color};font-weight:700;font-size:13px;">✅ AGREE</div>'
            f'<div style="color:#aaa;font-size:12px;margin-top:4px;">'
            f'{", ".join(agree) if agree else "None"}</div>'
            f'<div style="color:#666;font-size:10px;margin-top:4px;">VIVEK paper + OUR shadow</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with c2:
        color = "#3b82f6" if vivek_only else "#6b7280"
        st.markdown(
            f'<div style="padding:12px;background:var(--surface,#111);border-radius:6px;'
            f'border:1px solid {color};">'
            f'<div style="color:{color};font-weight:700;font-size:13px;">🥇 VIVEK ONLY</div>'
            f'<div style="color:#aaa;font-size:12px;margin-top:4px;">'
            f'{", ".join(vivek_only) if vivek_only else "None"}</div>'
            f'<div style="color:#666;font-size:10px;margin-top:4px;">Paper trade — OUR not confirming</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with c3:
        color = "#8b5cf6" if our_only else "#6b7280"
        st.markdown(
            f'<div style="padding:12px;background:var(--surface,#111);border-radius:6px;'
            f'border:1px solid {color};">'
            f'<div style="color:{color};font-weight:700;font-size:13px;">🔬 OUR ONLY</div>'
            f'<div style="color:#aaa;font-size:12px;margin-top:4px;">'
            f'{", ".join(our_only) if our_only else "None"}</div>'
            f'<div style="color:#666;font-size:10px;margin-top:4px;">Research only — no paper trade</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    st.caption(f"Run date: {run_date}")


# ── Section F — Research Conclusions ─────────────────────────────────────────

def render_research_conclusions() -> None:
    st.markdown(section_header("RESEARCH CONCLUSIONS"), unsafe_allow_html=True)

    conclusions = [
        ("🥇 VIVEK", "PRIMARY — Forward paper test ONGOING",
         "Phase 7 championship winner. Phase 8 OOS supportive (data unavailable to display). "
         "CONFIRMED_BUY is the only actionable entry. Accumulating forward evidence via Phase 9.",
         "#22c55e"),
        ("🔬 OUR", "RESEARCH / SHADOW — Descriptive only",
         "OUR score captures momentum quality but MIN_SCORE=40 provenance is unresolved. "
         "Phase 8 OUR results are descriptive only — not validated for production. "
         "No paper positions created.",
         "#3b82f6"),
        ("🧪 SMA200", "OOS INCONCLUSIVE — Not in production",
         "Phase 10 shows PF improvement but removed-trade net benefit is negative and "
         "H1 subsample failed. More forward data required before adoption or rejection.",
         "#f59e0b"),
        ("⭐ CONFLUENCE", "COMPARISON LAYER — Not a strategy",
         "Measures VIVEK/OUR agreement. AGREE = strongest signal confirmation. "
         "OUR-only signals do not become paper trades.",
         "#8b5cf6"),
    ]

    for label, status, explanation, color in conclusions:
        st.markdown(
            f"""
            <div style="padding:12px 16px;margin-bottom:8px;
                        background:var(--surface,#111);border-radius:6px;
                        border-left:3px solid {color};">
              <div style="display:flex;justify-content:space-between;align-items:baseline;">
                <span style="font-weight:700;color:#ccc;font-size:13px;">{label}</span>
                <span style="font-size:11px;color:{color};font-weight:600;">{status}</span>
              </div>
              <div style="color:#888;font-size:12px;margin-top:4px;">{explanation}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ── Section G — VIVEK Symbol Browser ─────────────────────────────────────────

def render_vivek_browser() -> None:
    """
    Per-symbol VIVEK indicator browser. Adapted from the original Research tab.
    Signal filter relabeled: CONFIRMED_BUY (Golden Cross + BULLISH) replaces plain BUY.
    CONFIRMED_BUY is the only VIVEK signal that triggers paper trading.
    """
    st.markdown(section_header("VIVEK INDICATOR BROWSER"), unsafe_allow_html=True)
    st.markdown(
        """
        <div style="font-size:12px;color:#888;margin-bottom:8px;">
          Browse per-symbol VIVEK indicator state. <strong>CONFIRMED_BUY</strong>
          (Golden Cross + BULLISH trend) is the only paper-trading trigger.
          Plain BUY is a watch signal — not actionable.
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        from strategy.vivek_equity_tool import get_vivek_state, generate_vivek_signals
        from market_data import get_candles, is_market_open
        import config

        _VEQ_PAGE_SIZE = 20

        col1, col2, col3 = st.columns([3, 2, 1])
        with col1:
            _search = st.text_input(
                "Filter symbols",
                value="",
                placeholder="Type to filter (e.g. HDFC, TATA…)",
                key="rt_veq_search",
                label_visibility="collapsed",
            )
        with col2:
            _sig_filter = st.radio(
                "Signal filter",
                ["All", "CONFIRMED_BUY", "SELL / Close"],
                horizontal=True,
                key="rt_veq_sig_filter",
                label_visibility="collapsed",
            )
        with col3:
            _search_upper = _search.strip().upper()
            _pool = (
                [s for s in config.WATCHLIST if _search_upper in s]
                if _search_upper
                else config.WATCHLIST
            )
            _total_pages = max(1, (len(_pool) + _VEQ_PAGE_SIZE - 1) // _VEQ_PAGE_SIZE)
            _page = st.number_input(
                f"Page (1–{_total_pages})",
                min_value=1, max_value=_total_pages,
                value=1, step=1, key="rt_veq_page",
                label_visibility="collapsed",
            )

        _start = (_page - 1) * _VEQ_PAGE_SIZE
        _symbols = _pool[_start: _start + _VEQ_PAGE_SIZE]

        st.caption(
            f"Showing {_start + 1}–{min(_start + _VEQ_PAGE_SIZE, len(_pool))} "
            f"of {len(_pool)} symbols · Page {int(_page)}/{_total_pages}"
        )

        for sym in _symbols:
            try:
                _df_hdr = get_candles(sym, interval="1d", days=60)
                if _df_hdr is not None and len(_df_hdr) >= 40:
                    if is_market_open() and len(_df_hdr) > 1:
                        _df_hdr = _df_hdr.iloc[:-1]
                    _vstate_hdr = get_vivek_state(_df_hdr)
                    _sig_hdr = _vstate_hdr.get("signal", "HOLD")
                    _trend_hdr = _vstate_hdr.get("trend", "—")
                else:
                    _sig_hdr, _trend_hdr = "HOLD", "—"
            except Exception:
                _sig_hdr, _trend_hdr = "HOLD", "—"

            # CONFIRMED_BUY = Golden Cross + BULLISH trend
            _is_confirmed_buy = (_sig_hdr == "GOLDEN_CROSS" and _trend_hdr == "BULLISH")

            if _sig_filter == "CONFIRMED_BUY" and not _is_confirmed_buy:
                continue
            if _sig_filter == "SELL / Close" and _sig_hdr not in ("SELL", "CLOSE", "DEATH_CROSS"):
                continue

            _icon = (
                "🟢" if _is_confirmed_buy
                else "🔵" if _sig_hdr in ("BUY", "GOLDEN_CROSS")
                else "🔴" if _sig_hdr in ("SELL", "DEATH_CROSS")
                else "🟡" if _sig_hdr == "CLOSE"
                else "⚪"
            )
            _label = "CONFIRMED_BUY" if _is_confirmed_buy else _sig_hdr

            with st.expander(
                f"{_icon} **{sym}** — {_label} · Trend: {_trend_hdr}",
                expanded=False,
            ):
                with st.spinner(f"Loading {sym}…"):
                    try:
                        _df = get_candles(sym, interval="1d", days=200)
                        if _df is None or len(_df) < 40:
                            st.warning(f"{sym}: insufficient data (need ≥40 candles)")
                            continue
                        if is_market_open() and len(_df) > 1:
                            _df = _df.iloc[:-1]

                        _vstate = get_vivek_state(_df)

                        def _veq_metric(lbl, val, color="#ccc"):
                            return (
                                f'<div style="display:inline-block;background:#111;'
                                f'border-radius:6px;padding:8px 14px;margin:4px;">'
                                f'<div style="font-size:10px;color:#888;">{lbl}</div>'
                                f'<div style="font-size:14px;font-weight:700;color:{color};">'
                                f"{val}</div></div>"
                            )

                        def _fmt(v):
                            return f"₹{v:,.2f}" if v is not None else "—"

                        _tc = {
                            "BULLISH": "#006400", "BEARISH": "#8B0000", "NEUTRAL": "#f57f17"
                        }.get(_vstate.get("trend", "NEUTRAL"), "#808080")
                        _sc = {
                            "GOLDEN_CROSS": "#006400", "BUY": "#3b82f6",
                            "SELL": "#8B0000", "DEATH_CROSS": "#8B0000",
                            "CLOSE": "#f57f17", "HOLD": "#555",
                        }.get(_vstate.get("signal", "HOLD"), "#555")

                        _confirmed = (
                            _vstate.get("signal") == "GOLDEN_CROSS"
                            and _vstate.get("trend") == "BULLISH"
                        )
                        _paper_label = (
                            "CONFIRMED_BUY ✅ paper trigger"
                            if _confirmed
                            else "Not a paper trigger"
                        )
                        _paper_color = "#22c55e" if _confirmed else "#6b7280"

                        st.markdown(
                            _veq_metric("EMA10", _fmt(_vstate.get("ema10")))
                            + _veq_metric("EMA20", _fmt(_vstate.get("ema20")))
                            + _veq_metric("SMA40", _fmt(_vstate.get("sma40")))
                            + _veq_metric("ATR40", _fmt(_vstate.get("atr40"))),
                            unsafe_allow_html=True,
                        )
                        st.markdown(
                            _veq_metric("Trend", _vstate.get("trend", "—"), _tc)
                            + _veq_metric("Signal", _vstate.get("signal", "HOLD"), _sc)
                            + _veq_metric("Golden Cross",
                                          "YES" if _vstate.get("golden_cross") else "no",
                                          "#006400" if _vstate.get("golden_cross") else "#555")
                            + _veq_metric("Paper Status", _paper_label, _paper_color),
                            unsafe_allow_html=True,
                        )

                        # Recent non-HOLD signals
                        _vr = generate_vivek_signals(_df)
                        _recent = _vr.tail(30)[
                            ["VEQ_EMA10", "VEQ_EMA20", "VEQ_SMA40", "VEQ_Trend", "VEQ_Signal"]
                        ].copy()
                        _recent.index = _recent.index.strftime("%d %b")
                        _recent.columns = ["EMA10", "EMA20", "SMA40", "Trend", "Signal"]
                        _recent = _recent[_recent["Signal"] != "HOLD"]
                        if len(_recent):
                            st.dataframe(_recent, use_container_width=True)
                        else:
                            st.caption("No non-HOLD signals in the last 30 candles.")

                    except Exception as ve:
                        st.error(f"{sym}: {ve}")

    except ImportError as ie:
        st.error(f"Could not load VIVEK strategy module: {ie}")


# ── main entry point ──────────────────────────────────────────────────────────

def render_research_tab() -> None:
    """Called by dashboard.py's tab_research block. No strategy logic here."""
    st.markdown(
        "<h2 style='margin-bottom:4px'>Research</h2>"
        "<p style='color:#888;margin-top:0;font-size:13px;'>"
        "Validation dashboard · Read-only · "
        "Strategy architecture · Historical OOS · Forward paper test"
        "</p>",
        unsafe_allow_html=True,
    )

    render_strategy_status()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    p9 = _load_phase9_summary()
    render_phase9_summary(p9)
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    render_historical_validation()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    render_research_timeline()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    conf = _load_confluence_data()
    render_confluence_summary(conf)
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    render_research_conclusions()
    st.markdown("<hr style='margin:12px 0'>", unsafe_allow_html=True)

    render_vivek_browser()
