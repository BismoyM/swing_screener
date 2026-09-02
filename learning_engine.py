#!/usr/bin/env python3
"""learning_engine.py -- Loop 3 of the self-improving engine: SHADOW-MODE
self-learning.

It reads the system's own realised paper-trade outcomes (the intraday paper
book -- the book that has actually been *losing* money) and turns them into
ranked, evidence-backed **recommendations** for changing entry gates and setup
whitelists. Every recommendation cites the sample it came from and the expected
rupee impact, so a human (or Claude) can accept or reject it.

CRITICAL FIREWALL -- this module is *recommend-only*:

    Nothing here ever mutates a trading gate, a config constant, a model, or a
    live position. It writes proposals to a separate shadow ledger
    (~/learning_shadow.db) with status='PROPOSED'. No other part of the system
    reads that ledger to change behaviour. Acting on a recommendation is an
    explicit, human, out-of-band decision. This preserves the project's
    deliberate "no stored outcome is ever used to auto-optimise any model"
    firewall (see OUTCOME_ENGINE_IMPLEMENTATION_REPORT.md).

Re-running is safe and idempotent: proposals are upserted by a stable key and a
human's ACCEPTED/REJECTED status is always preserved while the evidence is
refreshed with the latest numbers.

stdlib-only.

CLI::

    python3 learning_engine.py            # analyse + store proposals + print
    python3 learning_engine.py --list     # show open (PROPOSED) proposals
    python3 learning_engine.py --no-store  # analyse + print, write nothing
    python3 learning_engine.py --json     # machine-readable proposals
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent
INTRADAY_DB = os.environ.get(
    "LEARN_INTRADAY_DB", os.path.expanduser("~/intraday_paper_trading.db"))
SHADOW_DB = os.environ.get(
    "LEARN_SHADOW_DB", os.path.expanduser("~/learning_shadow.db"))

# A setup / hour / bucket needs at least this many closed trades before we will
# make a "disable it" style call. Below this we only note it as low-confidence.
MIN_ACTIONABLE_N = int(os.environ.get("LEARN_MIN_N", "8"))
# If charges eat at least this fraction of |gross P&L|, recommend throttling.
COST_DRAG_FRACTION = float(os.environ.get("LEARN_COST_FRACTION", "0.5"))

SEV_ORDER = {"INFO": 0, "WARN": 1, "CRIT": 2}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "unknown").lower()).strip("_")


# --------------------------------------------------------------------------
# recommendation model
# --------------------------------------------------------------------------
@dataclass
class Recommendation:
    key: str
    title: str
    param: str
    current: str
    suggested: str
    evidence: str
    expected_impact: str
    confidence: str      # LOW / MEDIUM / HIGH
    sample_size: int
    severity: str        # INFO / WARN / CRIT
    source: str = "intraday_paper"


def _confidence(n: int) -> str:
    if n >= 20:
        return "HIGH"
    if n >= MIN_ACTIONABLE_N:
        return "MEDIUM"
    return "LOW"


# --------------------------------------------------------------------------
# current-gate context (parsed from source WITHOUT importing the heavy runner)
# --------------------------------------------------------------------------
def _gate(name: str, default):
    try:
        txt = (ROOT / "intraday_paper_runner.py").read_text()
        m = re.search(rf"^{name}\s*=\s*([0-9]+(?:\.[0-9]+)?)", txt, re.M)
        if m:
            v = m.group(1)
            return float(v) if "." in v else int(v)
    except Exception:
        pass
    return default


def _gates() -> Dict[str, object]:
    return {
        "ICS_ENTRY": _gate("ICS_ENTRY", 70),
        "TARGET_RR": _gate("TARGET_RR", 2.2),
        "MAX_TRADES_PER_DAY": _gate("MAX_TRADES_PER_DAY", 4),
    }


# --------------------------------------------------------------------------
# data loading
# --------------------------------------------------------------------------
def load_closed_trades(db_path: str = INTRADAY_DB) -> List[Dict]:
    """Read closed intraday paper trades (read-only). Returns [] if absent."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            """SELECT symbol, sector, setup_type, ics, entry_time, exit_time,
                      exit_reason, net_pnl, gross_pnl, charges_total, status
               FROM id_positions
               WHERE status = 'CLOSED' AND net_pnl IS NOT NULL""")]
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    return rows


def _stats(pnls: List[float]) -> Dict:
    n = len(pnls)
    if n == 0:
        return {"n": 0, "win_rate": 0.0, "avg": 0.0, "total": 0.0}
    wins = sum(1 for p in pnls if p > 0)
    return {"n": n, "win_rate": round(100 * wins / n, 1),
            "avg": round(sum(pnls) / n, 1), "total": round(sum(pnls), 1)}


# --------------------------------------------------------------------------
# analyzers -- each takes the closed-trade rows, returns recommendations
# --------------------------------------------------------------------------
def analyze_overall(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    if not rows:
        return []
    pnls = [r["net_pnl"] for r in rows]
    st = _stats(pnls)
    rr = float(gates["TARGET_RR"])
    breakeven = round(100 / (1 + rr), 1)   # gross breakeven win-rate for this RR
    if st["total"] < 0 and st["n"] >= MIN_ACTIONABLE_N:
        return [Recommendation(
            key="intraday.overall_ev",
            title="Intraday book is net negative-expectancy",
            param="intraday system scope",
            current=f"all setups tradable at ICS>={gates['ICS_ENTRY']}, "
                    f"RR={rr}",
            suggested="restrict entries to the setups/hours flagged +EV below "
                      "until expectancy turns positive; consider pausing new "
                      "intraday entries",
            evidence=f"{st['n']} closed trades, win {st['win_rate']}% vs "
                     f"~{breakeven}% gross breakeven for RR {rr}; "
                     f"net {st['total']:+.0f}",
            expected_impact=f"stop the ongoing bleed (currently "
                            f"{st['total']:+.0f} over {st['n']} trades)",
            confidence=_confidence(st["n"]),
            sample_size=st["n"], severity="CRIT")]
    return []


def analyze_setups(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    buckets: Dict[str, List[float]] = defaultdict(list)
    for r in rows:
        buckets[r.get("setup_type") or "unknown"].append(r["net_pnl"])
    recs: List[Recommendation] = []
    for setup, pnls in buckets.items():
        st = _stats(pnls)
        if st["n"] < MIN_ACTIONABLE_N:
            continue
        if st["total"] < 0:
            recs.append(Recommendation(
                key=f"intraday.setup.disable.{_slug(setup)}",
                title=f"Stop taking '{setup}' intraday entries",
                param=f"intraday setup whitelist: '{setup}'",
                current="tradable",
                suggested="remove from intraday entry whitelist",
                evidence=f"{st['n']} trades, win {st['win_rate']}%, "
                         f"avg {st['avg']:+.0f}, net {st['total']:+.0f}",
                expected_impact=f"avoid ~{st['total']:+.0f} of realised loss "
                                f"(recovered if trend holds)",
                confidence=_confidence(st["n"]),
                sample_size=st["n"], severity="WARN"))
        elif st["total"] > 0 and st["win_rate"] > 0:
            recs.append(Recommendation(
                key=f"intraday.setup.prioritize.{_slug(setup)}",
                title=f"Prioritise '{setup}' -- it is the +EV edge",
                param=f"intraday setup whitelist: '{setup}'",
                current="tradable (equal weight)",
                suggested="keep whitelisted; allocate the daily trade budget "
                          "here first",
                evidence=f"{st['n']} trades, win {st['win_rate']}%, "
                         f"avg {st['avg']:+.0f}, net {st['total']:+.0f}",
                expected_impact=f"concentrate size on the +{st['total']:.0f} "
                                f"edge",
                confidence=_confidence(st["n"]),
                sample_size=st["n"], severity="INFO"))
    return recs


def analyze_time_of_day(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    buckets: Dict[str, List[float]] = defaultdict(list)
    for r in rows:
        et = r.get("entry_time") or ""
        hh = et[11:13] if len(et) >= 13 else ""
        if hh:
            buckets[hh].append(r["net_pnl"])
    recs: List[Recommendation] = []
    for hh, pnls in buckets.items():
        st = _stats(pnls)
        if st["n"] >= MIN_ACTIONABLE_N and st["total"] < 0:
            recs.append(Recommendation(
                key=f"intraday.block_hour.{hh}",
                title=f"Avoid new intraday entries in the {hh}:00 hour",
                param="intraday entry time window",
                current="entries allowed 09:15-15:15 (no intraday time gate)",
                suggested=f"block new entries during {hh}:00-{hh}:59",
                evidence=f"{st['n']} trades entered in {hh}:00h, "
                         f"win {st['win_rate']}%, net {st['total']:+.0f}",
                expected_impact=f"avoid ~{st['total']:+.0f} concentrated in "
                                f"this hour",
                confidence=_confidence(st["n"]),
                sample_size=st["n"], severity="WARN"))
    return recs


def analyze_ics_buckets(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    def bucket(i):
        i = i or 0
        if i < 70:
            return "<70"
        if i < 75:
            return "70-74"
        if i < 85:
            return "75-84"
        return "85+"
    buckets: Dict[str, List[float]] = defaultdict(list)
    for r in rows:
        buckets[bucket(r.get("ics"))].append(r["net_pnl"])
    recs: List[Recommendation] = []
    for b, pnls in buckets.items():
        st = _stats(pnls)
        if st["n"] >= MIN_ACTIONABLE_N and st["total"] < 0:
            recs.append(Recommendation(
                key=f"intraday.ics_bucket.{_slug(b)}",
                title=f"ICS {b} band is negative -- do not widen the gate to it",
                param=f"ICS_ENTRY gate (currently {gates['ICS_ENTRY']})",
                current=f"ICS_ENTRY = {gates['ICS_ENTRY']}",
                suggested=f"keep the gate; the {b} band underperforms, so "
                          f"raising ICS toward it would not help",
                evidence=f"ICS {b}: {st['n']} trades, win {st['win_rate']}%, "
                         f"net {st['total']:+.0f}",
                expected_impact="prevents a plausible but wrong 'raise the ICS "
                                "gate' change",
                confidence=_confidence(st["n"]),
                sample_size=st["n"], severity="INFO"))
    return recs


def analyze_costs(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    gross = sum((r.get("gross_pnl") or 0) for r in rows)
    charges = sum((r.get("charges_total") or 0) for r in rows)
    n = len(rows)
    if n < MIN_ACTIONABLE_N or charges <= 0:
        return []
    denom = abs(gross) if gross else charges
    frac = charges / denom if denom else 0
    if frac >= COST_DRAG_FRACTION:
        return [Recommendation(
            key="intraday.cost_drag",
            title="Charges are eating the intraday edge -- trade less",
            param="intraday trade frequency / min-move filter",
            current=f"up to {gates['MAX_TRADES_PER_DAY']} entries/day",
            suggested="lower the daily trade cap and/or raise the minimum "
                      "expected move so each trade clears its round-trip cost",
            evidence=f"{n} trades: charges {charges:,.0f} vs gross "
                     f"{gross:+,.0f} ({frac*100:.0f}% of gross)",
            expected_impact="cut fixed cost drag that currently dominates gross",
            confidence=_confidence(n), severity="WARN",
            sample_size=n)]
    return []


ANALYZERS = [analyze_overall, analyze_setups, analyze_time_of_day,
             analyze_ics_buckets, analyze_costs]


def _rank(recs: List[Recommendation]) -> List[Recommendation]:
    return sorted(recs, key=lambda r: (-SEV_ORDER.get(r.severity, 0),
                                       -abs(_impact_num(r.expected_impact))))


def _impact_num(text: str) -> float:
    m = re.search(r"([-+]?\d[\d,]*)", text or "")
    return float(m.group(1).replace(",", "")) if m else 0.0


# --------------------------------------------------------------------------
# shadow ledger (recommend-only; human status preserved on re-run)
# --------------------------------------------------------------------------
def _store_connect(path: str = SHADOW_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS recommendations (
            key TEXT PRIMARY KEY,
            title TEXT, param TEXT, current TEXT, suggested TEXT,
            evidence TEXT, expected_impact TEXT, confidence TEXT,
            sample_size INTEGER, severity TEXT,
            status TEXT DEFAULT 'PROPOSED', source TEXT,
            created_at TEXT, updated_at TEXT)""")
    conn.commit()
    return conn


def store_recommendations(recs: List[Recommendation],
                          path: str = SHADOW_DB) -> int:
    """Upsert proposals. New keys -> PROPOSED. Existing keys keep their human
    status but get refreshed evidence/metrics. Returns rows written."""
    conn = _store_connect(path)
    now = _now_iso()
    try:
        for r in recs:
            conn.execute("""
                INSERT INTO recommendations
                    (key, title, param, current, suggested, evidence,
                     expected_impact, confidence, sample_size, severity,
                     status, source, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?, 'PROPOSED', ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    title=excluded.title, param=excluded.param,
                    current=excluded.current, suggested=excluded.suggested,
                    evidence=excluded.evidence,
                    expected_impact=excluded.expected_impact,
                    confidence=excluded.confidence,
                    sample_size=excluded.sample_size,
                    severity=excluded.severity, source=excluded.source,
                    updated_at=excluded.updated_at
            """, (r.key, r.title, r.param, r.current, r.suggested, r.evidence,
                  r.expected_impact, r.confidence, r.sample_size, r.severity,
                  r.source, now, now))
        conn.commit()
        return len(recs)
    finally:
        conn.close()


def list_recommendations(status: Optional[str] = "PROPOSED",
                         path: str = SHADOW_DB) -> List[Dict]:
    if not os.path.exists(path):
        return []
    conn = _store_connect(path)
    conn.row_factory = sqlite3.Row
    try:
        if status:
            cur = conn.execute(
                "SELECT * FROM recommendations WHERE status=?", (status,))
        else:
            cur = conn.execute("SELECT * FROM recommendations")
        rows = [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()
    # order by real severity importance (SQL DESC would sort alphabetically)
    rows.sort(key=lambda r: (-SEV_ORDER.get(r.get("severity"), 0),
                             -(r.get("sample_size") or 0)))
    return rows


def set_status(key: str, status: str, path: str = SHADOW_DB) -> bool:
    """Human decision hook (ACCEPTED / REJECTED / APPLIED). Not called by any
    automation -- provided for a person or Claude to record a decision."""
    conn = _store_connect(path)
    try:
        cur = conn.execute(
            "UPDATE recommendations SET status=?, updated_at=? WHERE key=?",
            (status, _now_iso(), key))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# --------------------------------------------------------------------------
# orchestration / CLI
# --------------------------------------------------------------------------
def generate(db_path: str = INTRADAY_DB, store_path: str = SHADOW_DB,
             persist: bool = True) -> List[Recommendation]:
    rows = load_closed_trades(db_path)
    gates = _gates()
    recs: List[Recommendation] = []
    seen = set()
    for analyze in ANALYZERS:
        for rec in analyze(rows, gates):
            if rec.key in seen:
                continue
            seen.add(rec.key)
            recs.append(rec)
    recs = _rank(recs)
    if persist and recs:
        store_recommendations(recs, store_path)
    return recs


def _print(recs: List[Recommendation]) -> None:
    icon = {"INFO": "info", "WARN": "WARN", "CRIT": "CRIT"}
    if not recs:
        print("No recommendations (insufficient closed trades or book is "
              "already healthy).")
        return
    print(f"Shadow learning -- {len(recs)} recommendation(s) "
          f"[recommend-only, nothing applied]")
    print("=" * 68)
    for r in recs:
        print(f"[{icon.get(r.severity, r.severity)}] {r.title}  "
              f"({r.confidence}, n={r.sample_size})")
        print(f"    change   : {r.param}")
        print(f"    current  : {r.current}")
        print(f"    suggested: {r.suggested}")
        print(f"    evidence : {r.evidence}")
        print(f"    impact   : {r.expected_impact}")
        print()
    print("To act on any of these, a human/Claude must decide explicitly; "
          "record with set_status(key, 'ACCEPTED'|'REJECTED').")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Shadow-mode self-learning engine")
    ap.add_argument("--list", action="store_true",
                    help="show open (PROPOSED) proposals from the ledger")
    ap.add_argument("--no-store", action="store_true",
                    help="analyse and print but write nothing")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable JSON output")
    args = ap.parse_args(argv)

    if args.list:
        open_recs = list_recommendations("PROPOSED")
        if args.json:
            print(json.dumps(open_recs, indent=2))
        elif not open_recs:
            print("No open proposals in the ledger.")
        else:
            print(f"{len(open_recs)} open proposal(s):")
            for r in open_recs:
                print(f"  [{r['severity']}] {r['title']}  "
                      f"({r['confidence']}, n={r['sample_size']})  key={r['key']}")
        return 0

    recs = generate(persist=not args.no_store)
    if args.json:
        print(json.dumps([asdict(r) for r in recs], indent=2))
    else:
        _print(recs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
