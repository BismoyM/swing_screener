# ─────────────────────────────────────────────────────────────
# replay.py — Historical signal replay & backtest engine
#
# Architecture tier: ANALYTICS (reads scan_snapshots DB,
#                    returns plain dicts — no Streamlit imports)
#
# What it does:
#   - Queries scan_snapshots day-by-day (or for a date range)
#   - Applies the same entry rules used by opportunity_finder
#   - Simulates trades: entry on close of signal day,
#     exit at stop / target-1 / target-2 / time-stop (20 bars)
#   - Returns per-trade P&L + aggregate stats
#
# Usage:
#   from replay import run_replay
#   result = run_replay(days=60)          # last 60 calendar days
#   result = run_replay("2026-06-01", "2026-07-31")
#
# CLI:
#   python3 replay.py --days 30 --min-score 70
#   python3 replay.py --from 2026-06-01 --to 2026-07-31 --symbol RELIANCE
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
from typing import Optional

__all__ = [
    "run_replay",
    "replay_symbol",
    "get_signal_days",
    "ReplayResult",
]

# ── DB connection ─────────────────────────────────────────────────────────────

DB_PATH = os.path.expanduser("~/swing_screener_journal.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ── Entry rules (mirrors opportunity_finder thresholds) ───────────────────────

# These are the same gate values used by get_top_opportunities_from_snapshot().
# Keeping them here as constants so replay stays in sync if they change.

MIN_SCORE_DEFAULT      = 65
MIN_RSI_LONG           = 40
MAX_RSI_LONG           = 75
MIN_ADX                = 20
MIN_VOLUME_RATIO       = 1.2
MIN_RR_T1              = 1.5
ALLOWED_RECOMMENDATIONS = {"ENTRY_READY", "WATCH", "BUY", "STRONG BUY"}
ALLOWED_REGIMES         = {"BULLISH", "MILDLY_BULLISH", "NEUTRAL", "BULL", "MILDLY BULLISH"}

# Exit simulation parameters
MAX_HOLD_DAYS          = 20    # time-stop: exit after 20 trading bars
TRAIL_STOP_ATR_MULT    = 1.5   # not used in simple simulation — placeholder


def _passes_entry_rules(row: sqlite3.Row, min_score: int) -> tuple[bool, str]:
    """
    Return (passes: bool, skip_reason: str).
    Mirrors the filter chain in opportunity_finder.
    """
    score = row["score"] or 0
    if score < min_score:
        return False, f"score {score} < {min_score}"
    rec = (row["recommendation"] or "").upper()
    if rec not in ALLOWED_RECOMMENDATIONS:
        return False, f"rec={rec}"
    regime = (row["market_regime"] or "").upper()
    if regime and regime not in ALLOWED_REGIMES:
        return False, f"regime={regime}"
    rsi = row["rsi"] or 0
    if not (MIN_RSI_LONG <= rsi <= MAX_RSI_LONG):
        return False, f"rsi={rsi:.1f} out of [{MIN_RSI_LONG},{MAX_RSI_LONG}]"
    adx = row["adx"] or 0
    if adx < MIN_ADX:
        return False, f"adx={adx:.1f} < {MIN_ADX}"
    vr = row["volume_ratio"] or 0
    if vr < MIN_VOLUME_RATIO:
        return False, f"vol_ratio={vr:.2f} < {MIN_VOLUME_RATIO}"
    rr = row["rr_t1"] or 0
    if rr < MIN_RR_T1:
        return False, f"rr_t1={rr:.2f} < {MIN_RR_T1}"
    return True, ""


# ── Signal day query ───────────────────────────────────────────────────────────

def get_signal_days(
    date_from: datetime.date,
    date_to: datetime.date,
    symbol: Optional[str] = None,
    min_score: int = MIN_SCORE_DEFAULT,
) -> list[dict]:
    """
    Return all scan_snapshot rows in [date_from, date_to] that pass
    the entry rules.  One row per (symbol, date) — deduplicated by
    taking the highest-score snapshot per symbol per calendar day.

    Args:
        date_from:  start of replay window (inclusive)
        date_to:    end of replay window (inclusive)
        symbol:     optional single-symbol filter
        min_score:  minimum score threshold (default 65)

    Returns:
        List of signal dicts ready for simulate_exit().
    """
    sql = """
        SELECT
            symbol, scan_time, close, stop, target_1, target_2, target_3,
            score, recommendation, market_regime, sector, rsi, adx,
            volume_ratio, rr_t1, setup_type, atr
        FROM scan_snapshots
        WHERE date(scan_time) BETWEEN ? AND ?
          AND score >= ?
    """
    params: list = [date_from.isoformat(), date_to.isoformat(), min_score]
    if symbol:
        sql += " AND symbol = ?"
        params.append(symbol.upper())

    sql += " ORDER BY symbol, scan_time"

    with _connect() as con:
        rows = con.execute(sql, params).fetchall()

    # Dedup: one signal per symbol per calendar day (highest score wins)
    seen: dict[tuple, dict] = {}
    for r in rows:
        passes, reason = _passes_entry_rules(r, min_score)
        if not passes:
            continue
        day = r["scan_time"][:10]
        key = (r["symbol"], day)
        entry = {
            "symbol":     r["symbol"],
            "signal_date": day,
            "entry_price": float(r["close"] or 0),
            "stop":        float(r["stop"]   or 0),
            "target_1":    float(r["target_1"] or 0),
            "target_2":    float(r["target_2"] or 0),
            "score":       float(r["score"]   or 0),
            "sector":      r["sector"] or "",
            "setup_type":  r["setup_type"] or "",
            "regime":      r["market_regime"] or "",
        }
        if key not in seen or entry["score"] > seen[key]["score"]:
            seen[key] = entry

    return list(seen.values())


# ── Exit simulation ────────────────────────────────────────────────────────────

def simulate_exit(
    signal: dict,
    future_rows: list[dict],
) -> dict:
    """
    Walk forward through future_rows (same symbol, chronologically later)
    and determine exit outcome.

    Exit rules (in priority order):
    1. Price crosses stop_loss → STOP_HIT
    2. Price crosses target_1  → T1_HIT
    3. Price crosses target_2  → T2_HIT (if available)
    4. 20 bars elapsed         → TIME_STOP (exit at last close)

    Args:
        signal:      dict from get_signal_days()
        future_rows: list of {close, high, low, scan_time} for the symbol,
                     sorted chronologically, AFTER the signal date

    Returns:
        signal dict augmented with:
            exit_price, exit_date, exit_reason,
            pnl_pct, bars_held, outcome
    """
    entry   = signal["entry_price"]
    stop    = signal["stop"]
    t1      = signal["target_1"]
    t2      = signal["target_2"]
    risk    = entry - stop if stop and stop < entry else 0

    result  = dict(signal)

    for i, row in enumerate(future_rows[:MAX_HOLD_DAYS]):
        high  = row.get("high", row["close"])
        low   = row.get("low",  row["close"])
        close = row["close"]
        date  = row["scan_time"][:10]

        # Check stop first (worst case intraday)
        if stop and low <= stop:
            result.update(
                exit_price=stop,
                exit_date=date,
                exit_reason="STOP_HIT",
                pnl_pct=round((stop - entry) / entry * 100, 2),
                bars_held=i + 1,
                outcome="LOSS",
                r_multiple=round((stop - entry) / risk, 2) if risk else 0,
            )
            return result

        # Check T2 before T1 (if T2 is hit T1 was also hit intraday)
        if t2 and high >= t2:
            result.update(
                exit_price=t2,
                exit_date=date,
                exit_reason="T2_HIT",
                pnl_pct=round((t2 - entry) / entry * 100, 2),
                bars_held=i + 1,
                outcome="WIN",
                r_multiple=round((t2 - entry) / risk, 2) if risk else 0,
            )
            return result

        if t1 and high >= t1:
            result.update(
                exit_price=t1,
                exit_date=date,
                exit_reason="T1_HIT",
                pnl_pct=round((t1 - entry) / entry * 100, 2),
                bars_held=i + 1,
                outcome="WIN",
                r_multiple=round((t1 - entry) / risk, 2) if risk else 0,
            )
            return result

    # Time stop — exit at last available close
    if future_rows:
        last   = future_rows[min(MAX_HOLD_DAYS - 1, len(future_rows) - 1)]
        close  = last["close"]
        date   = last["scan_time"][:10]
    else:
        close = entry
        date  = signal["signal_date"]

    pnl_pct = round((close - entry) / entry * 100, 2)
    result.update(
        exit_price=close,
        exit_date=date,
        exit_reason="TIME_STOP",
        pnl_pct=pnl_pct,
        bars_held=MAX_HOLD_DAYS,
        outcome="WIN" if pnl_pct > 0 else ("LOSS" if pnl_pct < 0 else "BREAK_EVEN"),
        r_multiple=round((close - entry) / risk, 2) if risk else 0,
    )
    return result


# ── Future price lookup ────────────────────────────────────────────────────────

def _fetch_future_rows(
    symbol: str,
    after_date: str,
    limit: int = MAX_HOLD_DAYS + 5,
) -> list[dict]:
    """
    Fetch up to `limit` distinct-day OHLC rows for a symbol after after_date.
    Uses scan_snapshots (daily close = last snapshot of the day).
    """
    sql = """
        SELECT scan_time,
               close,
               MAX(high) as high,
               MIN(low)  as low
        FROM scan_snapshots
        WHERE symbol = ?
          AND date(scan_time) > ?
        GROUP BY date(scan_time)
        ORDER BY scan_time
        LIMIT ?
    """
    with _connect() as con:
        rows = con.execute(sql, [symbol, after_date, limit]).fetchall()
    return [{"scan_time": r["scan_time"], "close": float(r["close"]),
             "high": float(r["high"] or r["close"]),
             "low":  float(r["low"]  or r["close"])} for r in rows]


# ── Aggregate stats ────────────────────────────────────────────────────────────

class ReplayResult:
    """Container for replay output. Holds trade list + aggregate stats."""

    def __init__(self, trades: list[dict]):
        self.trades     = trades
        self.total      = len(trades)
        self.wins       = sum(1 for t in trades if t.get("outcome") == "WIN")
        self.losses     = sum(1 for t in trades if t.get("outcome") == "LOSS")
        self.break_even = sum(1 for t in trades if t.get("outcome") == "BREAK_EVEN")
        self.pending    = sum(1 for t in trades if t.get("outcome") == "PENDING")
        self.settled    = self.wins + self.losses + self.break_even

        pnl_vals = [t["pnl_pct"] for t in trades if "pnl_pct" in t]
        self.avg_pnl_pct   = round(sum(pnl_vals) / len(pnl_vals), 2) if pnl_vals else 0
        # Win rate over SETTLED trades only (excludes pending/non-entered signals)
        self.win_rate      = round(self.wins / self.settled * 100, 1) if self.settled else 0
        self.avg_r         = round(
            sum(t.get("r_multiple", 0) for t in trades) / self.settled, 2
        ) if self.settled else 0

        win_pnl  = [t["pnl_pct"] for t in trades if t.get("outcome") == "WIN"]
        loss_pnl = [t["pnl_pct"] for t in trades if t.get("outcome") == "LOSS"]
        self.avg_win_pct  = round(sum(win_pnl)  / len(win_pnl),  2) if win_pnl  else 0
        self.avg_loss_pct = round(sum(loss_pnl) / len(loss_pnl), 2) if loss_pnl else 0

        exit_counts: dict[str, int] = {}
        for t in trades:
            reason = t.get("exit_reason", "PENDING")
            exit_counts[reason] = exit_counts.get(reason, 0) + 1
        self.exit_breakdown = exit_counts

    def summary(self) -> dict:
        return {
            "total_signals":  self.total,
            "settled":        self.settled,
            "wins":           self.wins,
            "losses":         self.losses,
            "break_even":     self.break_even,
            "pending":        self.pending,
            "win_rate_pct":   self.win_rate,   # over settled trades only
            "avg_pnl_pct":    self.avg_pnl_pct,
            "avg_win_pct":    self.avg_win_pct,
            "avg_loss_pct":   self.avg_loss_pct,
            "avg_r_multiple": self.avg_r,
            "exit_breakdown": self.exit_breakdown,
        }

    def __repr__(self) -> str:
        return (
            f"ReplayResult(trades={self.total}, win_rate={self.win_rate}%, "
            f"avg_pnl={self.avg_pnl_pct}%, avg_R={self.avg_r})"
        )


# ── Main entry point ───────────────────────────────────────────────────────────

def run_replay(
    date_from: "str | datetime.date | int" = 30,
    date_to: "str | datetime.date | None" = None,
    symbol: Optional[str] = None,
    min_score: int = MIN_SCORE_DEFAULT,
) -> ReplayResult:
    """
    Run the full replay pipeline for a date range.

    Args:
        date_from:  start date as 'YYYY-MM-DD' string, datetime.date,
                    OR an integer = number of calendar days back from today
        date_to:    end date (default: today)
        symbol:     optional symbol filter
        min_score:  minimum score to include a signal (default 65)

    Returns:
        ReplayResult with .trades list and .summary() dict.

    Example:
        result = run_replay(60)          # last 60 days, all symbols
        result = run_replay("2026-06-01", "2026-07-31")
        result = run_replay(30, symbol="RELIANCE")
        print(result.summary())
        for t in result.trades:
            print(t)
    """
    today = datetime.date.today()

    # Parse date_from
    if isinstance(date_from, int):
        d_from = today - datetime.timedelta(days=date_from)
    elif isinstance(date_from, str):
        d_from = datetime.date.fromisoformat(date_from)
    else:
        d_from = date_from

    # Parse date_to
    if date_to is None:
        d_to = today
    elif isinstance(date_to, str):
        d_to = datetime.date.fromisoformat(date_to)
    else:
        d_to = date_to

    # Get signals
    signals = get_signal_days(d_from, d_to, symbol=symbol, min_score=min_score)

    # Simulate exits
    trades = []
    for sig in signals:
        future = _fetch_future_rows(sig["symbol"], sig["signal_date"])
        if not future:
            # No future data — signal is too recent or symbol has no later rows
            trades.append(dict(sig, outcome="PENDING", exit_reason="NO_DATA"))
            continue
        trades.append(simulate_exit(sig, future))

    return ReplayResult(trades)


def replay_symbol(symbol: str, days: int = 90, min_score: int = MIN_SCORE_DEFAULT) -> ReplayResult:
    """Convenience wrapper: replay a single symbol over the last N days."""
    return run_replay(days, symbol=symbol.upper(), min_score=min_score)


# ── Intraday replay (Phase D comparison) ──────────────────────────────────────

def run_intraday_replay(
    date_from: "str | datetime.date | int" = 30,
    date_to: "str | datetime.date | None" = None,
    min_score: int = MIN_SCORE_DEFAULT,
    min_ics: int = 70,
) -> dict:
    """
    Compare two strategies using historical data:
        A) Enter at open (same as existing run_replay)
        B) Enter only when ICS >= min_ics (requires intraday_signals_YYYY-MM-DD.json files)

    Returns a dict with:
        "open_entry"     : ReplayResult  (strategy A)
        "intraday_entry" : ReplayResult  (strategy B — filtered by ICS)
        "dates_with_ics" : int  (trading days for which ICS files existed)
        "dates_without"  : int  (trading days without ICS files — skipped for B)
        "min_ics"        : int

    ICS files are read from the swing_screener project dir alongside this UI project.
    Gracefully skips dates where the file is absent (logs a warning, does not crash).

    This function does NOT modify run_replay() or any existing code.
    """
    import json as _json
    import os as _os

    # Resolve the screener project directory (one level up from UI project)
    _ui_dir       = _os.path.dirname(_os.path.abspath(__file__))
    _screener_dir = _os.path.join(_ui_dir, "..", "swing_screener")

    # ── Step 1: Get all qualifying signals the same way run_replay does ─────────
    if isinstance(date_from, int):
        _d_from = datetime.date.today() - datetime.timedelta(days=date_from)
    elif isinstance(date_from, str):
        _d_from = datetime.date.fromisoformat(date_from)
    else:
        _d_from = date_from

    if date_to is None:
        _d_to = datetime.date.today()
    elif isinstance(date_to, str):
        _d_to = datetime.date.fromisoformat(date_to)
    else:
        _d_to = date_to

    # Reuse existing helper — returns one row per (symbol, date)
    all_signals = get_signal_days(_d_from, _d_to, symbol=None, min_score=min_score)

    # ── Step 2: Build ICS lookup from saved JSON files ─────────────────────────
    # { date_str: { symbol: ics_int } }
    ics_by_date: dict[str, dict[str, int]] = {}
    date_cursor = _d_from
    while date_cursor <= _d_to:
        ds   = date_cursor.isoformat()
        path = _os.path.join(_screener_dir, f"intraday_signals_{ds}.json")
        if _os.path.exists(path):
            try:
                with open(path) as _f:
                    payload = _json.load(_f)
                ics_by_date[ds] = {
                    c["symbol"]: c.get("ics", 0)
                    for c in payload.get("candidates", [])
                }
            except Exception:
                pass
        date_cursor += datetime.timedelta(days=1)

    dates_with_ics  = len(ics_by_date)
    dates_without   = ((_d_to - _d_from).days + 1) - dates_with_ics

    # ── Step 3: For strategy B, filter signals to those with ICS >= min_ics ────
    # "date" field in signal rows is a datetime.date or ISO string
    def _sig_date(sig) -> str:
        d = sig.get("date") or sig.get("signal_date") or ""
        return d.isoformat() if isinstance(d, datetime.date) else str(d)[:10]

    filtered_signals = []
    for sig in all_signals:
        ds  = _sig_date(sig)
        sym = (sig.get("symbol") or "").upper()
        ics_map = ics_by_date.get(ds, {})
        if not ics_map:
            continue  # no ICS file for this date — skip
        if ics_map.get(sym, 0) >= min_ics:
            filtered_signals.append(sig)

    # ── Step 4: Simulate exits for both signal sets ────────────────────────────
    def _simulate(signals) -> ReplayResult:
        trades = []
        conn   = _connect()
        for sig in signals:
            ds  = _sig_date(sig)
            sym = (sig.get("symbol") or "").upper()
            # Fetch future rows for exit simulation
            future = _fetch_future_rows(conn, sym, ds, max_bars=20)
            trade  = simulate_exit(sig, future)
            if trade:
                trades.append(trade)
        conn.close()
        return ReplayResult(trades)

    open_result     = _simulate(all_signals)
    intraday_result = _simulate(filtered_signals)

    return {
        "open_entry":      open_result,
        "intraday_entry":  intraday_result,
        "dates_with_ics":  dates_with_ics,
        "dates_without":   dates_without,
        "min_ics":         min_ics,
        "total_signals_open":     len(all_signals),
        "total_signals_intraday": len(filtered_signals),
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay NSE swing screener signals")
    parser.add_argument("--days",      type=int,   default=30,              help="Look-back days (default 30)")
    parser.add_argument("--from",     dest="date_from", default=None,       help="Start date YYYY-MM-DD")
    parser.add_argument("--to",       dest="date_to",   default=None,       help="End date YYYY-MM-DD")
    parser.add_argument("--symbol",    default=None,                         help="Filter to single symbol")
    parser.add_argument("--min-score", type=int,   default=MIN_SCORE_DEFAULT, help="Minimum score (default 65)")
    parser.add_argument("--json",      action="store_true",                  help="Output JSON")
    args = parser.parse_args()

    date_from = args.date_from or args.days
    result    = run_replay(date_from, args.date_to, args.symbol, args.min_score)

    if args.json:
        import json as _json
        print(_json.dumps({
            "summary": result.summary(),
            "trades":  [
                {k: (v.isoformat() if isinstance(v, datetime.date) else v)
                 for k, v in t.items()}
                for t in result.trades
            ],
        }, indent=2))
    else:
        s = result.summary()
        print(f"\n{'='*55}")
        print(f"  REPLAY RESULTS  |  {args.symbol or 'All symbols'}")
        print(f"{'='*55}")
        print(f"  Total signals   : {s['total_signals']}")
        print(f"  Win rate        : {s['win_rate_pct']}%  "
              f"({s['wins']}W / {s['losses']}L / {s['break_even']}BE)")
        print(f"  Avg P&L         : {s['avg_pnl_pct']:+.2f}%")
        print(f"  Avg win         : {s['avg_win_pct']:+.2f}%")
        print(f"  Avg loss        : {s['avg_loss_pct']:+.2f}%")
        print(f"  Avg R           : {s['avg_r_multiple']:.2f}R")
        print(f"\n  Exit breakdown:")
        for reason, count in s["exit_breakdown"].items():
            pct = round(count / s["total_signals"] * 100) if s["total_signals"] else 0
            print(f"    {reason:15} {count:4}  ({pct}%)")

        if result.trades:
            print(f"\n  Top 10 trades by P&L:")
            sorted_t = sorted(result.trades, key=lambda x: x.get("pnl_pct", 0), reverse=True)
            for t in sorted_t[:10]:
                print(
                    f"    {t['symbol']:12} {t['signal_date']}→{t.get('exit_date','?')}  "
                    f"{t.get('pnl_pct', 0):+6.2f}%  {t.get('exit_reason','?')}"
                )
        print()
