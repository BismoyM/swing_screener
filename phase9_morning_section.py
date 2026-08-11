"""
phase9_morning_section.py — Phase 9 morning brief helpers.

Read-only access to phase9.db plus formatting/tagging helpers for
morning_brief.py. No broker calls, no writes, paper-only reporting.
"""

from __future__ import annotations

import html
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

_IST = timezone(timedelta(hours=5, minutes=30))
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phase9.db")

_TIER_LABELS = {
    "CONFLUENCE": "CONFLUENCE — Vivek + Our Strategy",
    "VIVEK ONLY": "VIVEK ONLY — Paper Position",
    "OUR ONLY": "OUR ONLY — Shadow Watchlist",
}

_TIER_ORDER = {
    "CONFLUENCE": 0,
    "VIVEK ONLY": 1,
    "OUR ONLY": 2,
    None: 3,
}


def _ist_today() -> str:
    return datetime.now(_IST).strftime("%Y-%m-%d")


def _empty_phase9_data(error: Optional[str] = None) -> dict:
    return {
        "vivek_signals": [],
        "our_crossups": [],
        "confluence": [],
        "open_positions": [],
        "run_log": None,
        "today": _ist_today(),
        "error": error,
    }


def _connect_read_only(db_path: str) -> sqlite3.Connection:
    uri = "file:{0}?mode=ro".format(os.path.abspath(db_path))
    return sqlite3.connect(uri, uri=True)


def _fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> List[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _safe_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _format_pnl(value: Any) -> str:
    pnl = _safe_float(value)
    sign = "+" if pnl > 0 else ""
    return "{0}₹{1:,.0f}".format(sign, pnl)


def _format_time_ist(value: Any) -> str:
    if not value:
        return "—"
    text = str(value).strip()
    candidates = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
    ]
    for fmt in candidates:
        try:
            parsed = datetime.strptime(text, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_IST)
            else:
                parsed = parsed.astimezone(_IST)
            return parsed.strftime("%I:%M %p").lstrip("0") + " IST"
        except ValueError:
            continue
    return text


def _symbols(rows: List[dict], key: str = "symbol") -> set:
    return {str(row.get(key, "")).upper() for row in rows if row.get(key)}


def get_phase9_morning_data() -> dict:
    """
    Load Phase 9 morning data from phase9.db in read-only mode.
    Returns an error-bearing empty structure instead of raising.
    """
    if not os.path.exists(_DB_PATH):
        return _empty_phase9_data("phase9.db not found")

    conn = None
    today = _ist_today()
    try:
        conn = _connect_read_only(_DB_PATH)
        conn.row_factory = sqlite3.Row

        vivek_signals = _fetch_all(
            conn,
            "SELECT * FROM p9_vivek_positions "
            "WHERE status='OPEN' AND signal_date=? "
            "ORDER BY COALESCE(signal_timestamp, '') DESC, symbol ASC",
            (today,),
        )
        our_crossups = _fetch_all(
            conn,
            "SELECT * FROM p9_our_shadow "
            "WHERE signal_date=? AND our_crossup=1 "
            "ORDER BY COALESCE(signal_timestamp, '') DESC, symbol ASC",
            (today,),
        )
        open_positions = _fetch_all(
            conn,
            "SELECT * FROM p9_vivek_positions "
            "WHERE status='OPEN' "
            "ORDER BY signal_date DESC, COALESCE(signal_timestamp, '') DESC, symbol ASC"
        )
        run_rows = _fetch_all(
            conn,
            "SELECT * FROM p9_run_log "
            "ORDER BY COALESCE(run_timestamp, '') DESC, id DESC LIMIT 1"
        )
        run_log = run_rows[0] if run_rows else None

        confluence = sorted(_symbols(vivek_signals) & _symbols(our_crossups))
        return {
            "vivek_signals": vivek_signals,
            "our_crossups": our_crossups,
            "confluence": confluence,
            "open_positions": open_positions,
            "run_log": run_log,
            "today": today,
            "error": None,
        }
    except Exception as exc:
        return _empty_phase9_data(str(exc))
    finally:
        if conn is not None:
            conn.close()


def tag_opportunities(opportunities: list, p9_data: dict) -> list:
    """
    Add Phase 9 strategy tier tags to top opportunities without mutating input.
    """
    p9_data = p9_data or {}
    confluence = {sym.upper() for sym in (p9_data.get("confluence") or []) if sym}
    vivek_only = _symbols(p9_data.get("vivek_signals") or []) - confluence
    our_only = _symbols(p9_data.get("our_crossups") or []) - confluence - vivek_only

    tagged: List[dict] = []
    for idx, opportunity in enumerate(opportunities or []):
        row = dict(opportunity)
        symbol = str(row.get("symbol", "")).upper()
        tier = None
        if symbol in confluence:
            tier = "CONFLUENCE"
        elif symbol in vivek_only:
            tier = "VIVEK ONLY"
        elif symbol in our_only:
            tier = "OUR ONLY"

        row["strategy_tier"] = tier
        row["strategy_tag"] = _TIER_LABELS.get(tier)
        row["_sort_idx"] = idx
        tagged.append(row)

    tagged.sort(key=lambda row: (_TIER_ORDER.get(row.get("strategy_tier"), 3), row["_sort_idx"]))
    for row in tagged:
        row.pop("_sort_idx", None)
    return tagged


def format_phase9_morning_html(p9_data: dict) -> str:
    """
    Build the Phase 9 HTML card for the morning email.
    """
    if not p9_data or p9_data.get("error"):
        return ""

    run_log = p9_data.get("run_log")
    vivek_signals = p9_data.get("vivek_signals") or []
    our_crossups = p9_data.get("our_crossups") or []
    if not run_log and not vivek_signals and not our_crossups and not (p9_data.get("open_positions") or []):
        return ""

    confluence = {sym.upper() for sym in (p9_data.get("confluence") or []) if sym}
    vivek_only_rows = [row for row in vivek_signals if str(row.get("symbol", "")).upper() not in confluence]
    our_only_rows = [row for row in our_crossups if str(row.get("symbol", "")).upper() not in confluence]

    def _symbol_line(rows: List[dict], include_score: bool = False) -> str:
        if not rows:
            return "none"
        items = []
        for row in rows:
            label = str(row.get("symbol", "—"))
            if include_score and row.get("our_score") is not None:
                label = "{0} (score={1:.0f})".format(label, float(row.get("our_score")))
            items.append(html.escape(label))
        return ", ".join(items)

    run_ts = _format_time_ist((run_log or {}).get("run_timestamp"))
    source = html.escape(str((run_log or {}).get("data_source") or "—"))
    symbols_processed = (run_log or {}).get("symbols_processed") or 0
    fresh = "Fresh" if (run_log or {}).get("data_fresh") else "Stale"
    unrealized = _format_pnl((run_log or {}).get("unrealized_pnl"))
    open_count = len(p9_data.get("open_positions") or [])

    return """
    <div style="background:white;padding:20px;margin-top:2px">
      <h3 style="margin:0 0 10px;color:#2c3e50;font-family:Arial,sans-serif">Phase 9 Paper Trading</h3>
      <div style="font-size:13px;color:#555;line-height:1.7;font-family:Arial,sans-serif">
        <div><strong>Run status:</strong> {run_ts} &nbsp;&#124;&nbsp; {symbols_processed} symbols &nbsp;&#124;&nbsp; Data: {source} ({fresh})</div>
        <div style="margin-top:10px;padding:8px 10px;background:#eafaf1;border-left:4px solid #27ae60;border-radius:4px"><strong>CONFLUENCE:</strong> {confluence_line}</div>
        <div style="margin-top:8px;padding:8px 10px;background:#eef5ff;border-left:4px solid #3498db;border-radius:4px"><strong>VIVEK ONLY:</strong> {vivek_line}</div>
        <div style="margin-top:8px;padding:8px 10px;background:#f2f4f6;border-left:4px solid #7f8c8d;border-radius:4px"><strong>OUR SHADOW:</strong> {our_line}</div>
        <div style="margin-top:10px"><strong>Open positions:</strong> {open_count} &nbsp;&#124;&nbsp; <strong>Unrealized P&amp;L:</strong> {unrealized}</div>
      </div>
    </div>""".format(
        run_ts=html.escape(run_ts),
        symbols_processed=html.escape(str(symbols_processed)),
        source=source,
        fresh=html.escape(fresh),
        confluence_line=html.escape(", ".join(sorted(confluence))) if confluence else "none",
        vivek_line=_symbol_line(vivek_only_rows),
        our_line=_symbol_line(our_only_rows, include_score=True),
        open_count=html.escape(str(open_count)),
        unrealized=html.escape(unrealized),
    )


def format_phase9_morning_text(p9_data: dict) -> str:
    """
    Render a plain-text Phase 9 block for the CLI morning brief.
    """
    W = 74
    lines = [
        "═" * W,
        "  PHASE 9 PAPER TRADING  (Vivek + Our Strategy)",
        "═" * W,
    ]

    if not p9_data:
        lines.extend([
            "  No Phase 9 data available.",
            "═" * W,
        ])
        return "\n".join(lines)

    if p9_data.get("error"):
        lines.extend([
            "  Phase 9 data unavailable: {0}".format(p9_data.get("error")),
            "═" * W,
        ])
        return "\n".join(lines)

    run_log = p9_data.get("run_log") or {}
    confluence = sorted(sym for sym in (p9_data.get("confluence") or []) if sym)
    vivek_signals = p9_data.get("vivek_signals") or []
    our_crossups = p9_data.get("our_crossups") or []
    confluence_set = {sym.upper() for sym in confluence}
    vivek_only = [
        str(row.get("symbol", "—"))
        for row in vivek_signals
        if str(row.get("symbol", "")).upper() not in confluence_set
    ]
    our_only = []
    for row in our_crossups:
        symbol = str(row.get("symbol", "—"))
        if symbol.upper() in confluence_set:
            continue
        score = row.get("our_score")
        if score is None:
            our_only.append(symbol)
        else:
            our_only.append("{0} (score={1:.0f})".format(symbol, float(score)))

    if run_log or vivek_signals or our_crossups or p9_data.get("open_positions"):
        lines.append(
            "  Last run: {0} | {1} symbols | Data: {2}".format(
                _format_time_ist(run_log.get("run_timestamp")),
                run_log.get("symbols_processed") or 0,
                run_log.get("data_source") or "—",
            )
        )
        lines.append("  CONFLUENCE (both strategies): {0}".format(", ".join(confluence) or "none"))
        lines.append("  VIVEK ONLY: {0}".format(", ".join(vivek_only) or "none"))
        lines.append("  OUR SHADOW:  {0}".format(", ".join(our_only) or "none"))
        lines.append(
            "  Open positions: {0} | Unrealized P&L: {1}".format(
                len(p9_data.get("open_positions") or []),
                _format_pnl(run_log.get("unrealized_pnl")),
            )
        )
    else:
        lines.append("  No Phase 9 data available.")

    lines.append("═" * W)
    return "\n".join(lines)
