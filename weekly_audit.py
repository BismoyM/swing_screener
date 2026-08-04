# ─────────────────────────────────────────────────────────────
# weekly_audit.py — Weekly trading performance audit
#
# Architecture tier: ANALYTICS (reads DB, no Streamlit)
#
# Covers last 7 days (or custom range):
#   - Trades: entries, exits, open positions
#   - Win rate, profit factor
#   - Worst / best trade
#   - Missed opportunities (high-score signals not traded)
#   - False positives (trades that hit stop within 2 bars)
#   - Rotation candidates (open trades with deteriorating scores)
#   - Sector concentration
#   - Capital utilization
#
# Usage:
#   python3 weekly_audit.py
#   python3 weekly_audit.py --days 14
#   from weekly_audit import generate_weekly_audit
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3

__all__ = ["generate_weekly_audit"]

DB_PATH = os.path.expanduser("~/swing_screener_journal.db")

# ── Score deterioration threshold ─────────────────────────────────────────────
ROTATION_SCORE_DROP = 10   # flag if current score ≤ entry_score − 10


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _get_trades_this_week(days: int) -> list[dict]:
    """Return journal trades entered or exited in the last `days` days."""
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    with _connect() as con:
        rows = con.execute("""
            SELECT * FROM trades
            WHERE entry_date >= ? OR exit_date >= ?
            ORDER BY entry_date DESC
        """, [cutoff, cutoff]).fetchall()
    return [dict(r) for r in rows]


def _get_missed_opportunities(days: int, min_score: int = 75) -> list[dict]:
    """
    Return high-score signals that were NOT converted to journal trades.
    A signal is 'missed' if it had score ≥ min_score but no journal entry
    exists for that symbol within ±2 days of the signal.
    """
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    today  = datetime.date.today().isoformat()

    with _connect() as con:
        # Get all high-score signals in window
        signals = con.execute("""
            SELECT symbol, date(scan_time) as day, MAX(score) as score,
                   MAX(close) as close, MAX(recommendation) as rec
            FROM scan_snapshots
            WHERE date(scan_time) BETWEEN ? AND ?
              AND score >= ?
            GROUP BY symbol, date(scan_time)
            ORDER BY score DESC
        """, [cutoff, today, min_score]).fetchall()

        # Get traded symbols in the same window
        traded = con.execute("""
            SELECT DISTINCT symbol FROM trades
            WHERE entry_date >= ?
        """, [cutoff]).fetchall()

    traded_syms = {r["symbol"].upper() for r in traded}

    missed = []
    for s in signals:
        if s["symbol"].upper() not in traded_syms:
            missed.append({
                "symbol":  s["symbol"],
                "day":     s["day"],
                "score":   s["score"],
                "close":   s["close"],
                "rec":     s["rec"],
            })

    # Deduplicate by symbol (keep highest score)
    seen: dict[str, dict] = {}
    for m in missed:
        sym = m["symbol"]
        if sym not in seen or m["score"] > seen[sym]["score"]:
            seen[sym] = m
    return sorted(seen.values(), key=lambda x: -x["score"])[:20]


def _get_false_positives(trades: list[dict]) -> list[dict]:
    """Trades that hit stop within 2 bars — quick-failure signals."""
    return [
        t for t in trades
        if t.get("exit_reason") in ("STOP", "STOP_LOSS", "MANUAL_STOP", "stop")
        and t.get("bars_held") is not None and int(t.get("bars_held") or 99) <= 2
    ]


def _get_rotation_candidates(days: int) -> list[dict]:
    """
    Open trades where current snapshot score has dropped significantly
    vs entry score — may be worth rotating out.
    """
    with _connect() as con:
        open_trades = con.execute("""
            SELECT id, symbol, entry_date, entry_price, score as entry_score,
                   stop_loss, target_1, sector
            FROM trades
            WHERE status IN ('OPEN', 'WATCHING', 'PARTIAL')
        """).fetchall()

        if not open_trades:
            return []

        symbols = tuple(r["symbol"] for r in open_trades)
        placeholders = ",".join("?" * len(symbols))
        latest_scores = con.execute(f"""
            SELECT symbol, score as current_score
            FROM scan_snapshots
            WHERE symbol IN ({placeholders})
              AND scan_time = (SELECT MAX(scan_time) FROM scan_snapshots s2
                               WHERE s2.symbol = scan_snapshots.symbol)
        """, list(symbols)).fetchall()

    score_map = {r["symbol"]: r["current_score"] for r in latest_scores}

    candidates = []
    for t in open_trades:
        sym           = t["symbol"]
        entry_score   = t["entry_score"] or 0
        current_score = score_map.get(sym, entry_score)
        drop          = entry_score - current_score
        if drop >= ROTATION_SCORE_DROP:
            candidates.append({
                "symbol":        sym,
                "entry_date":    t["entry_date"],
                "entry_price":   t["entry_price"],
                "entry_score":   entry_score,
                "current_score": current_score,
                "score_drop":    round(drop, 1),
                "sector":        t["sector"],
            })
    return sorted(candidates, key=lambda x: -x["score_drop"])


def _sector_concentration(trades: list[dict]) -> dict:
    """Count trades per sector — identify over-concentration."""
    counts: dict[str, int] = {}
    for t in trades:
        s = t.get("sector") or "Unknown"
        counts[s] = counts.get(s, 0) + 1
    return dict(sorted(counts.items(), key=lambda x: -x[1]))


def _capital_utilization(trades: list[dict]) -> dict:
    """Rough capital utilization from open trades."""
    open_trades = [t for t in trades if t.get("status") in ("OPEN", "WATCHING", "PARTIAL")]
    total_invested = sum(
        (t.get("entry_price") or 0) * (t.get("shares") or 0)
        for t in open_trades
    )
    return {
        "open_positions": len(open_trades),
        "estimated_deployed_inr": round(total_invested, 2),
    }


def generate_weekly_audit(days: int = 7) -> dict:
    """
    Generate a complete weekly trading audit.

    Args:
        days: look-back window (default 7 calendar days)

    Returns:
        Structured audit dict.
    """
    trades   = _get_trades_this_week(days)
    today    = datetime.date.today()
    cutoff   = today - datetime.timedelta(days=days)

    # Split into entered/exited this week
    entered = [t for t in trades if t.get("entry_date", "") >= cutoff.isoformat()]
    exited  = [t for t in trades if t.get("exit_date", "") and t["exit_date"] >= cutoff.isoformat()]
    open_t  = [t for t in trades if t.get("status") in ("OPEN", "WATCHING", "PARTIAL")]

    # P&L on exited trades this week
    settled     = [t for t in exited if t.get("pnl_pct") is not None]
    wins        = [t for t in settled if (t.get("pnl_pct") or 0) > 0]
    losses      = [t for t in settled if (t.get("pnl_pct") or 0) < 0]
    win_rate    = round(len(wins) / len(settled) * 100, 1) if settled else 0
    avg_pnl     = round(sum(t["pnl_pct"] for t in settled) / len(settled), 2) if settled else 0
    best_trade  = max(settled, key=lambda x: x.get("pnl_pct", 0)) if settled else None
    worst_trade = min(settled, key=lambda x: x.get("pnl_pct", 0)) if settled else None

    gross_profit = sum(t["pnl_pct"] for t in wins)
    gross_loss   = abs(sum(t["pnl_pct"] for t in losses))
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else float("inf")

    def _fmt(t: dict | None) -> dict | None:
        if t is None:
            return None
        return {
            "symbol":     t.get("symbol"),
            "entry_date": t.get("entry_date"),
            "exit_date":  t.get("exit_date"),
            "pnl_pct":    t.get("pnl_pct"),
            "exit_reason":t.get("exit_reason"),
            "sector":     t.get("sector"),
        }

    false_positives     = _get_false_positives(exited)
    rotation_candidates = _get_rotation_candidates(days)
    missed_opportunities = _get_missed_opportunities(days)
    sector_conc         = _sector_concentration(trades)
    cap_util            = _capital_utilization(trades)

    return {
        "meta": {
            "lookback_days": days,
            "date_from":     cutoff.isoformat(),
            "date_to":       today.isoformat(),
        },
        "trades": {
            "entered_this_week":  len(entered),
            "exited_this_week":   len(exited),
            "open_positions":     len(open_t),
            "settled_trades":     len(settled),
            "wins":               len(wins),
            "losses":             len(losses),
            "win_rate_pct":       win_rate,
            "avg_pnl_pct":        avg_pnl,
            "profit_factor":      profit_factor,
        },
        "best_trade":            _fmt(best_trade),
        "worst_trade":           _fmt(worst_trade),
        "false_positives":       [_fmt(t) for t in false_positives],
        "rotation_candidates":   rotation_candidates,
        "missed_opportunities":  missed_opportunities[:10],
        "sector_concentration":  sector_conc,
        "capital_utilization":   cap_util,
        "generated_at":          datetime.datetime.now().isoformat(),
    }


def _print_audit(a: dict) -> None:
    m  = a["meta"]
    tr = a["trades"]

    print(f"\n{'='*60}")
    print(f"  WEEKLY TRADING AUDIT  —  {m['date_from']} → {m['date_to']}")
    print(f"{'='*60}")

    print(f"\n  TRADES ({m['lookback_days']}-day window)")
    print(f"  {'Entries this week':<28}: {tr['entered_this_week']}")
    print(f"  {'Exits this week':<28}: {tr['exited_this_week']}  ({tr['settled_trades']} with P&L)")
    print(f"  {'Open positions':<28}: {tr['open_positions']}")
    print(f"  {'Win rate':<28}: {tr['win_rate_pct']}%  ({tr['wins']}W / {tr['losses']}L)")
    print(f"  {'Avg P&L':<28}: {tr['avg_pnl_pct']:+.2f}%")
    pf = tr['profit_factor']
    pf_str = f"{pf:.2f}" if pf != float('inf') else "∞ (no losses)"
    print(f"  {'Profit Factor':<28}: {pf_str}")

    bt = a["best_trade"]
    wt = a["worst_trade"]
    if bt:
        print(f"\n  BEST TRADE   : {bt['symbol']}  {bt['pnl_pct']:+.2f}%  ({bt['exit_reason']})")
    if wt:
        print(f"  WORST TRADE  : {wt['symbol']}  {wt['pnl_pct']:+.2f}%  ({wt['exit_reason']})")

    fp = a["false_positives"]
    if fp:
        print(f"\n  FALSE POSITIVES ({len(fp)} — stopped out ≤2 bars):")
        for t in fp:
            print(f"    {t['symbol']:<12} {t['pnl_pct']:+.2f}%  {t['exit_reason']}")

    rc = a["rotation_candidates"]
    if rc:
        print(f"\n  ROTATION CANDIDATES ({len(rc)} — score deteriorated):")
        for t in rc:
            print(f"    {t['symbol']:<12} score {t['entry_score']:.0f}→{t['current_score']:.0f}  "
                  f"(−{t['score_drop']} pts)  entry {t['entry_date']}")

    mo = a["missed_opportunities"]
    if mo:
        print(f"\n  MISSED OPPORTUNITIES (score≥75, not traded — top 10):")
        for o in mo:
            print(f"    {o['symbol']:<12} score={o['score']:.0f}  {o['day']}  {o['rec']}")

    sc = a["sector_concentration"]
    if sc:
        print(f"\n  SECTOR CONCENTRATION")
        total = sum(sc.values())
        for sector, count in list(sc.items())[:8]:
            pct = round(count / total * 100) if total else 0
            warn = " ⚠️" if pct > 40 else ""
            print(f"    {sector:<25} {count:3}  ({pct}%){warn}")

    cu = a["capital_utilization"]
    print(f"\n  CAPITAL UTILIZATION")
    print(f"    Open positions  : {cu['open_positions']}")
    if cu['estimated_deployed_inr'] > 0:
        print(f"    Deployed (est.) : ₹{cu['estimated_deployed_inr']:,.0f}")

    print(f"\n  Generated: {a['generated_at']}")
    print()


if __name__ == "__main__":
    import sys
    parser = argparse.ArgumentParser(description="Weekly trading audit")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    audit = generate_weekly_audit(args.days)
    if args.json:
        print(json.dumps(audit, indent=2, default=str))
    else:
        _print_audit(audit)
