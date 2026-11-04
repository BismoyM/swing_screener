"""
shadow_book.py -- the counterfactual half of the learning loop.

WHY THIS EXISTS
---------------
Loop 5 (`apply_engine.py`) could only ever DE-RISK: drop a setup, block an hour,
narrow the ICS band, lower the daily cap. Every branch of its `translate()`
returned ACTION_DERISK. Nothing was ever restored, and a declined candidate left
no trace beyond a counted log line -- `summary["skipped"]` was never persisted.

That makes an exclusion **unfalsifiable**. Once a setup is deprioritised it
stops producing trades, so it can never generate the evidence that would earn it
back. The system is a one-way ratchet: it converges to "0 actionable", and over
a long enough horizon it converges to trading nothing at all. That is why the
brain looked like it had stopped -- it had finished the only kind of thinking it
was capable of.

This module records what we DECLINED, then scores those declines against what
actually happened, so an exclusion can be proven wrong and reversed.

HONESTY RULES (these matter more than the feature)
--------------------------------------------------
1. No look-ahead: only candles STRICTLY AFTER the decision timestamp are used.
2. Pessimistic tie-break: if one bar's range contains both the stop and the
   target, the STOP is assumed to have been hit first. Shadow trades must never
   look better than real ones -- otherwise we would restore setups on inflated
   evidence, which is the exact failure this is meant to prevent.
3. Same plan, same costs: entry/stop/target come from the runner's own
   `_build_plan`, and costs from the same `charges` module the live book uses.
4. A shadow fill is still a hypothetical. It is evidence, not proof, and it is
   labelled as such everywhere it surfaces.

This module is read-only with respect to the live trade book. It writes only
~/shadow_book.db.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Sequence

from ist import IST

DB_PATH = os.path.join(os.path.expanduser("~"), "shadow_book.db")

SQUARE_OFF = time(15, 15)


def _to_ist_naive(ts) -> datetime:
    """Normalise a candle timestamp to naive IST wall-clock.

    Feeds stamp 15m bars in UTC (09:15 IST arrives as 03:45+00:00). Decision
    timestamps are recorded as naive IST, so a bare ``replace(tzinfo=None)``
    compares 09:45 UTC against 10:50 IST and silently treats every bar of the
    session as pre-decision. Convert before dropping the offset.
    """
    dt = ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
    if dt.tzinfo is not None:
        dt = dt.astimezone(IST).replace(tzinfo=None)
    return dt

# A declined candidate is only worth scoring if we can say what we would have
# done. Reasons that carry a full plan are scoreable; the rest are noise.
SCOREABLE_REASONS = ("setup_deprioritised", "daily_trade_cap", "blocked_hour",
                     "ics_band", "max_concurrent")


# ── storage ─────────────────────────────────────────────────────────────────

def ensure_db(path: Optional[str] = None) -> None:
    path = path or DB_PATH
    conn = sqlite3.connect(path)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shadow_candidates (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                day           TEXT NOT NULL,
                at            TEXT NOT NULL,
                symbol        TEXT NOT NULL,
                setup_type    TEXT,
                ics           REAL,
                reason        TEXT NOT NULL,
                reason_detail TEXT,
                entry_price   REAL,
                stop_loss     REAL,
                target        REAL,
                shares        INTEGER,
                scored        INTEGER NOT NULL DEFAULT 0,
                exit_price    REAL,
                exit_reason   TEXT,
                gross_pnl     REAL,
                charges_total REAL,
                net_pnl       REAL,
                scored_at     TEXT,
                score_note    TEXT
            )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_shadow_day "
                     "ON shadow_candidates(day)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_shadow_dedupe "
                     "ON shadow_candidates(day, symbol, reason, at)")
        conn.commit()
    finally:
        conn.close()


def record(candidates: Sequence[Dict[str, Any]], path: Optional[str] = None) -> int:
    """Persist declined candidates. Never raises -- a trading run must not fail
    because bookkeeping failed."""
    path = path or DB_PATH
    if not candidates:
        return 0
    try:
        ensure_db(path)
        conn = sqlite3.connect(path)
        n = 0
        try:
            for c in candidates:
                at = c.get("at") or datetime.now().isoformat(timespec="seconds")
                try:
                    conn.execute(
                        "INSERT OR IGNORE INTO shadow_candidates "
                        "(day, at, symbol, setup_type, ics, reason, reason_detail,"
                        " entry_price, stop_loss, target, shares) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (at[:10], at, c.get("symbol"), c.get("setup_type"),
                         c.get("ics"), c.get("reason"), c.get("reason_detail"),
                         c.get("entry_price"), c.get("stop_loss"),
                         c.get("target"), c.get("shares")))
                    n += conn.total_changes and 1 or 0
                except sqlite3.Error:
                    continue
            conn.commit()
        finally:
            conn.close()
        return n
    except Exception:
        return 0


def _rows(where: str = "", args: Sequence = (), path: Optional[str] = None
          ) -> List[Dict[str, Any]]:
    path = path or DB_PATH
    if not os.path.exists(path):
        return []
    conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        sql = "SELECT * FROM shadow_candidates"
        if where:
            sql += " WHERE " + where
        return [dict(r) for r in conn.execute(sql, tuple(args))]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


# ── scoring ─────────────────────────────────────────────────────────────────

def _simulate(bars, decided_at: datetime, entry: float, stop: float,
              target: float) -> Dict[str, Any]:
    """Walk intraday bars after the decision and apply the live exit rules.

    Pessimistic by construction: a bar that straddles both stop and target is
    resolved as a STOP. See module docstring, honesty rule 2.
    """
    exit_price, exit_reason = None, None
    used = 0
    for ts, row in bars.iterrows():
        bar_time = _to_ist_naive(ts)
        if bar_time <= decided_at:
            continue                      # no look-ahead: decision bar excluded
        if bar_time.time() > SQUARE_OFF:
            break
        used += 1
        low, high = float(row["Low"]), float(row["High"])
        hit_stop = low <= stop
        hit_target = high >= target
        if hit_stop:                      # checked first on purpose
            exit_price, exit_reason = stop, "stop_loss"
            break
        if hit_target:
            exit_price, exit_reason = target, "target"
            break
        exit_price, exit_reason = float(row["Close"]), "square_off"
    if exit_price is None:
        return {"ok": False, "note": "no bars after decision"}
    return {"ok": True, "exit_price": exit_price, "exit_reason": exit_reason,
            "bars_used": used}


def score_day(day: str, path: Optional[str] = None,
              candles_fn=None) -> Dict[str, Any]:
    """Score every unscored candidate for `day`. Returns a summary."""
    path = path or DB_PATH
    pending = _rows("day = ? AND scored = 0 AND entry_price IS NOT NULL",
                    (day,), path)
    out = {"day": day, "pending": len(pending), "scored": 0, "skipped": 0,
           "errors": []}
    if not pending:
        return out

    if candles_fn is None:
        from market_data import get_candles as candles_fn  # noqa: N813

    # one fetch per symbol, reused across that symbol's candidates
    cache: Dict[str, Any] = {}
    conn = sqlite3.connect(path)
    try:
        for c in pending:
            sym = c["symbol"]
            if sym not in cache:
                try:
                    age = (date.today() - datetime.strptime(day, "%Y-%m-%d").date()).days
                    cache[sym] = candles_fn(sym, interval="15m", days=max(age + 2, 3))
                except Exception as exc:
                    cache[sym] = None
                    out["errors"].append("%s: %s" % (sym, exc))
            df = cache[sym]
            if df is None or getattr(df, "empty", True):
                out["skipped"] += 1
                continue
            try:
                same_day = df[[_to_ist_naive(i).strftime("%Y-%m-%d") == day
                               for i in df.index]]
            except Exception:
                same_day = df
            if getattr(same_day, "empty", True):
                out["skipped"] += 1
                continue
            try:
                decided_at = datetime.fromisoformat(c["at"])
            except ValueError:
                out["skipped"] += 1
                continue

            sim = _simulate(same_day, decided_at, float(c["entry_price"]),
                            float(c["stop_loss"]), float(c["target"]))
            if not sim["ok"]:
                conn.execute("UPDATE shadow_candidates SET score_note = ? "
                             "WHERE id = ?", (sim["note"], c["id"]))
                out["skipped"] += 1
                continue

            shares = int(c["shares"] or 0)
            gross = (sim["exit_price"] - float(c["entry_price"])) * shares
            try:
                import charges
                cost = charges.round_trip_cost(
                    float(c["entry_price"]) * shares)
            except Exception:
                cost = 0.0
            conn.execute(
                "UPDATE shadow_candidates SET scored=1, exit_price=?, "
                "exit_reason=?, gross_pnl=?, charges_total=?, net_pnl=?, "
                "scored_at=?, score_note=? WHERE id=?",
                (round(sim["exit_price"], 2), sim["exit_reason"], round(gross, 2),
                 round(cost, 2), round(gross - cost, 2),
                 datetime.now().isoformat(timespec="seconds"),
                 "bars=%d" % sim["bars_used"], c["id"]))
            out["scored"] += 1
        conn.commit()
    finally:
        conn.close()
    return out


def score_pending(max_days: int = 10, path: Optional[str] = None,
                  candles_fn=None) -> List[Dict[str, Any]]:
    """Score the most recent unscored days (newest first)."""
    path = path or DB_PATH
    days = sorted({r["day"] for r in
                   _rows("scored = 0 AND entry_price IS NOT NULL", (), path)},
                  reverse=True)[:max_days]
    return [score_day(d, path, candles_fn) for d in days]


# ── evidence ────────────────────────────────────────────────────────────────

def setup_stats(path: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Per-setup shadow performance for candidates declined as deprioritised."""
    rows = [r for r in _rows("scored = 1", (), path)
            if (r.get("reason") or "").startswith("setup_deprioritised")]
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r.get("setup_type") or "?", []).append(r)
    out = {}
    for setup, rs in by.items():
        rs.sort(key=lambda r: r["at"])
        nets = [r["net_pnl"] or 0.0 for r in rs]
        mid = len(rs) // 2
        h1 = sum(r["net_pnl"] or 0.0 for r in rs[:mid])
        h2 = sum(r["net_pnl"] or 0.0 for r in rs[mid:])
        wins = sum(1 for v in nets if v > 0)
        out[setup] = {
            "n": len(rs), "net": round(sum(nets), 2),
            "avg": round(sum(nets) / len(rs), 2) if rs else 0.0,
            "win_rate": round(100.0 * wins / len(rs), 1) if rs else 0.0,
            "first_half_net": round(h1, 2), "second_half_net": round(h2, 2),
            "both_halves_positive": h1 > 0 and h2 > 0 and mid > 0,
        }
    return out


def propose(min_n: int = 20, path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Restore proposals, in the shape apply_engine.translate() understands.

    A restore is proposed only when the excluded setup would have made money in
    BOTH halves of its shadow history -- the same stability bar de-risking must
    clear, applied symmetrically.
    """
    props = []
    for setup, s in sorted(setup_stats(path).items()):
        if s["n"] < min_n or not s["both_halves_positive"]:
            continue
        props.append({
            "key": "intraday.setup.restore.%s" % setup.lower().replace(" ", "_"),
            "param": "whitelist: '%s'" % setup,
            "title": "Restore '%s' -- shadow trades profitable in both halves" % setup,
            "suggested": "remove from DEPRIORITISED_SETUPS",
            "evidence_tier": "SHADOW",
            "sample_size": s["n"],
            "status": "PROPOSED",
            "detail": s,
        })
    return props


# ── CLI ─────────────────────────────────────────────────────────────────────

def _print_status(path: Optional[str] = None) -> None:
    rows = _rows("", (), path)
    scored = [r for r in rows if r["scored"]]
    print("=" * 70)
    print("SHADOW BOOK  (counterfactual: what we declined)")
    print("=" * 70)
    print("recorded : %d" % len(rows))
    print("scored   : %d" % len(scored))
    if not rows:
        print("\nNothing recorded yet. The runner records declines as they happen.")
        return
    by_reason: Dict[str, int] = {}
    for r in rows:
        by_reason[r["reason"]] = by_reason.get(r["reason"], 0) + 1
    print("\nby reason:")
    for k, v in sorted(by_reason.items(), key=lambda kv: -kv[1]):
        print("  %-38s %d" % (k, v))
    stats = setup_stats(path)
    if stats:
        print("\nshadow performance of EXCLUDED setups:")
        for setup, s in sorted(stats.items()):
            flag = "  <-- would restore" if s["both_halves_positive"] and s["n"] >= 20 else ""
            print("  %-34s n=%-4d net=%+9.0f win=%4.1f%%  h1=%+.0f h2=%+.0f%s"
                  % (setup[:34], s["n"], s["net"], s["win_rate"],
                     s["first_half_net"], s["second_half_net"], flag))
    props = propose(path=path)
    print("\nrestore proposals: %d" % len(props))
    for p in props:
        print("  %s  (n=%d)" % (p["key"], p["sample_size"]))
    print("\nNote: shadow fills are hypothetical and deliberately pessimistic")
    print("(stop assumed to win a straddled bar). Evidence, not proof.")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Shadow book: score declined candidates")
    ap.add_argument("--score", action="store_true", help="score pending days")
    ap.add_argument("--day", help="score one specific day (YYYY-MM-DD)")
    ap.add_argument("--status", action="store_true", help="show the shadow book")
    ap.add_argument("--propose", action="store_true", help="print restore proposals")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.day:
        out = score_day(args.day)
        print(json.dumps(out, indent=2) if args.json else out)
        return 0
    if args.score:
        out = score_pending()
        print(json.dumps(out, indent=2) if args.json else out)
        return 0
    if args.propose:
        print(json.dumps(propose(), indent=2, default=str))
        return 0
    _print_status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
