#!/usr/bin/env python3
# ─────────────────────────────────────────────────────────────
# regime_snapshot.py — persisted daily market-regime history
#
# Architecture tier: RESEARCH DATA (read-only at analysis time)
# Imported by: research_agents.py (RegimeAgent)
#
# WHY THIS EXISTS
# ---------------
# regime.py can classify BULL/SIDEWAYS/BEAR, but it needs a live Nifty
# dataframe. A research agent must be reproducible, offline-testable and
# free of network calls in its analysis path, so it cannot call that.
#
# This module splits the two concerns:
#
#   backfill()      -- network, run from cron/CLI, writes the history
#   load_history()  -- pure sqlite read, what the agent actually uses
#
# A day with no stored record is reported as UNKNOWN. It is never inferred,
# never forward-filled and never fetched on demand: an honest gap in regime
# coverage is a finding, not something to paper over.
#
# FIREWALL: nothing here reads or writes any trading table, gate or config.
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

DB_PATH = os.environ.get(
    "REGIME_HISTORY_DB",
    os.path.expanduser("~/regime_history.db"))

REGIME_BULL = "BULL"
REGIME_SIDEWAYS = "SIDEWAYS"
REGIME_BEAR = "BEAR"
REGIME_UNKNOWN = "UNKNOWN"

VOL_LOW = "LOW"
VOL_NORMAL = "NORMAL"
VOL_HIGH = "HIGH"
VOL_UNKNOWN = "UNKNOWN"

# A regime breakdown on fewer than this many days per bucket is noise.
MIN_DAYS_PER_BUCKET = int(os.environ.get("REGIME_MIN_DAYS_PER_BUCKET", "3"))
# Below this share of attributable days, regime attribution is not credible.
MIN_COVERAGE = float(os.environ.get("REGIME_MIN_COVERAGE", "0.80"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ── storage ──────────────────────────────────────────────────────────────────
def ensure_db(path: Optional[str] = None) -> str:
    path = path or DB_PATH
    conn = sqlite3.connect(path)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS regime_days (
                day             TEXT PRIMARY KEY,
                regime          TEXT NOT NULL,
                score           INTEGER,
                vol_bucket      TEXT,
                realized_vol    REAL,
                close           REAL,
                source          TEXT,
                created_at      TEXT
            )""")
        conn.commit()
    finally:
        conn.close()
    return path


def record_days(rows: Sequence[Dict], path: Optional[str] = None) -> int:
    """Upsert daily regime records. Idempotent on `day`."""
    path = ensure_db(path)
    conn = sqlite3.connect(path)
    n = 0
    try:
        for r in rows:
            day = r.get("day")
            if not day:
                continue
            conn.execute("""
                INSERT INTO regime_days
                    (day, regime, score, vol_bucket, realized_vol, close,
                     source, created_at)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(day) DO UPDATE SET
                    regime=excluded.regime, score=excluded.score,
                    vol_bucket=excluded.vol_bucket,
                    realized_vol=excluded.realized_vol,
                    close=excluded.close, source=excluded.source,
                    created_at=excluded.created_at
            """, (day, r.get("regime") or REGIME_UNKNOWN, r.get("score"),
                  r.get("vol_bucket") or VOL_UNKNOWN, r.get("realized_vol"),
                  r.get("close"), r.get("source") or "backfill", _now_iso()))
            n += 1
        conn.commit()
    finally:
        conn.close()
    return n


def load_history(path: Optional[str] = None) -> Dict[str, Dict]:
    """Every stored day, keyed by ISO date. Pure read -- no network, no fetch."""
    path = path or DB_PATH
    if not os.path.exists(path):
        return {}
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT * FROM regime_days ORDER BY day").fetchall()
        return {r["day"]: dict(r) for r in rows}
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()


def regime_for(day: str, history: Optional[Dict[str, Dict]] = None,
               path: Optional[str] = None) -> Dict:
    """Regime record for one day. A missing day is UNKNOWN, never guessed."""
    hist = history if history is not None else load_history(path)
    rec = hist.get(day)
    if not rec:
        return {"day": day, "regime": REGIME_UNKNOWN,
                "vol_bucket": VOL_UNKNOWN, "score": None, "known": False}
    out = dict(rec)
    out["known"] = rec.get("regime") not in (None, "", REGIME_UNKNOWN)
    return out


def coverage(days: Sequence[str], history: Optional[Dict[str, Dict]] = None,
             path: Optional[str] = None) -> Dict:
    """How much of a set of trading days can actually be attributed."""
    hist = history if history is not None else load_history(path)
    uniq = sorted({d for d in days if d})
    known = [d for d in uniq
             if hist.get(d, {}).get("regime") not in (None, "", REGIME_UNKNOWN)]
    missing = [d for d in uniq if d not in known]
    pct = (len(known) / len(uniq)) if uniq else 0.0
    regimes = sorted({hist[d]["regime"] for d in known})

    # Every named regime is reported even when it has zero days: "0 BULL" is
    # the finding, and a key that is simply absent is far easier to overlook.
    day_counts = {r: 0 for r in (REGIME_BULL, REGIME_SIDEWAYS, REGIME_BEAR)}
    day_counts[REGIME_UNKNOWN] = len(missing)
    for d in known:
        r = hist[d]["regime"]
        day_counts[r] = day_counts.get(r, 0) + 1
    dominant = max(regimes, key=lambda r: day_counts[r]) if regimes else None

    return {"days": len(uniq), "known": len(known), "missing": missing,
            "coverage": round(pct, 4), "sufficient": pct >= MIN_COVERAGE,
            "regimes": regimes, "single_regime": len(regimes) < 2,
            "day_counts": day_counts, "dominant": dominant,
            "dominant_pct": (round(100.0 * day_counts[dominant] / len(uniq), 1)
                             if dominant and uniq else 0.0),
            "regime_limited": len(regimes) < 2}


# ── backfill (network; CLI/cron only, never called from an agent) ────────────
def _vol_buckets(vals: List[float]) -> List[str]:
    """Tercile buckets. Deterministic and explainable -- no model, no fitting."""
    clean = sorted(v for v in vals if v is not None)
    if len(clean) < 3:
        return [VOL_UNKNOWN] * len(vals)
    lo = clean[len(clean) // 3]
    hi = clean[(2 * len(clean)) // 3]
    out = []
    for v in vals:
        if v is None:
            out.append(VOL_UNKNOWN)
        elif v <= lo:
            out.append(VOL_LOW)
        elif v >= hi:
            out.append(VOL_HIGH)
        else:
            out.append(VOL_NORMAL)
    return out


def backfill(period: str = "540d", path: Optional[str] = None) -> Dict:
    """Fetch Nifty history, classify every day, persist. Network -- CLI only.

    Reuses the exact 4-signal scoring already in regime_exit_impact so the
    stored history and the live classifier cannot drift apart.
    """
    import regime_exit_impact as rei

    hist = rei.fetch_nifty_history(period=period)
    df = rei.compute_regime_history(hist)

    close = df["Close"].astype(float)
    ret = close.pct_change()
    realized = (ret.rolling(20).std() * (252 ** 0.5) * 100.0)

    days, regimes, scores, closes, vols = [], [], [], [], []
    for idx, row in df.iterrows():
        day = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
        days.append(day)
        scores.append(int(row["score"]))
        regimes.append(rei.classify_regime_from_score(int(row["score"])))
        closes.append(float(row["Close"]))
        v = realized.get(idx)
        vols.append(None if v is None or v != v else float(v))

    buckets = _vol_buckets(vols)
    rows = [{"day": d, "regime": r, "score": s, "vol_bucket": b,
             "realized_vol": v, "close": c, "source": "nifty/%s" % period}
            for d, r, s, b, v, c in
            zip(days, regimes, scores, buckets, vols, closes)]
    n = record_days(rows, path=path)
    return {"days_written": n,
            "first": days[0] if days else None,
            "last": days[-1] if days else None}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="persisted market-regime history")
    ap.add_argument("--backfill", action="store_true",
                    help="fetch Nifty history and persist regimes (network)")
    ap.add_argument("--period", default="540d")
    ap.add_argument("--path", default=None)
    ap.add_argument("--show", type=int, default=0,
                    help="print the last N stored days")
    a = ap.parse_args(argv)

    if a.backfill:
        try:
            res = backfill(period=a.period, path=a.path)
        except Exception as e:
            print("backfill failed (%s: %s)" % (type(e).__name__, e))
            print("analysis will report UNKNOWN for uncovered days -- not fatal")
            return 1
        print("wrote %(days_written)s days  %(first)s -> %(last)s" % res)

    hist = load_history(a.path)
    print("stored regime days: %d" % len(hist))
    if a.show and hist:
        for day in sorted(hist)[-a.show:]:
            r = hist[day]
            print("  %s  %-8s score=%-3s vol=%-7s" %
                  (day, r["regime"], r["score"], r["vol_bucket"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
