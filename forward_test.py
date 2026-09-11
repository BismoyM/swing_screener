#!/usr/bin/env python3
"""forward_test.py -- out-of-sample evidence accumulator for the self-learning
engine (Analysis tier).

The audit of the shadow proposals reached one blunt conclusion: with only ~9
trading days of data, every interesting pattern is a *hypothesis*, not an edge.
Optimising the same 67 trades harder cannot fix that -- only NEW, comparable
trades can. This module is that mechanism.

For every trading day it answers one question per hypothesis::

        what did the live strategy actually make that day?
                        vs
        what WOULD the hypothesis-with-proposal have made?

and appends the (day, key) -> delta observation to its own ledger
(~/forward_test.db). Over time it accumulates:

    * sample size (comparable trades seen)
    * out-of-sample history (first-half vs second-half sign)
    * a bootstrap confidence interval on the cumulative delta
    * an auto-computed evidence tier: OBSERVED -> SUGGESTIVE -> REPEATED -> ROBUST

CRITICAL FIREWALL -- research only, recommend only:

    * intraday DB is opened READ-ONLY (via learning_engine.load_closed_trades)
    * the ONLY thing this writes back to the shadow ledger is `evidence_tier`
      (the auto lane) -- never `status`, never a gate, never a model, never a
      config constant, never a live position.
    * nothing downstream reads ~/forward_test.db or `evidence_tier` to change
      live trading behaviour. Promotion to production stays a human decision.

It reuses the hypothesis predicate registry defined in learning_engine.py so the
counterfactuals here can never drift from the ones analysed in-sample.

stdlib-only.

CLI::

    python3 forward_test.py --accumulate        # seed/update from the paper book
    python3 forward_test.py --summary           # cumulative evidence table
    python3 forward_test.py --evidence KEY      # one hypothesis, in detail
    python3 forward_test.py --audit             # rerun-the-audit style report
    python3 forward_test.py --sync-tiers        # write tiers to the shadow ledger
    python3 forward_test.py --summary --json    # machine-readable
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional

import evidence_quality as eq
import learning_engine as le

FORWARD_DB = os.environ.get(
    "FORWARD_TEST_DB", os.path.expanduser("~/forward_test.db"))

# minimum comparable trades before we bother suggesting a re-audit
REAUDIT_MIN_TRADES = int(os.environ.get("FORWARD_REAUDIT_MIN", "50"))
REAUDIT_TGT_TRADES = int(os.environ.get("FORWARD_REAUDIT_TGT", "100"))
# need at least this many out-of-sample days before we will claim REPEATED
MIN_OOS_DAYS = int(os.environ.get("FORWARD_MIN_OOS_DAYS", "4"))
BOOTSTRAP_ITERS = int(os.environ.get("FORWARD_BOOTSTRAP_ITERS", "2000"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day_of(row: Dict) -> str:
    return (row.get("entry_time") or "")[:10]


# --------------------------------------------------------------------------
# per-day evaluation of one hypothesis against the actual book
# --------------------------------------------------------------------------
def evaluate_day(day_rows: List[Dict], hyp: "le.Hypothesis") -> Dict:
    """Compare the actual book for a day against the hypothesis's counterfactual
    book for the same day. Returns a plain dict (no I/O).

    `delta` is (hypothetical net - actual net). It is stored raw; the favourable
    direction is applied later using hyp.favorable_if_positive so a guardrail
    like 'raising ICS' is scored correctly (there, a NEGATIVE delta is the
    supportive result).

    `delta_low`/`delta_high` bound that delta once the freed slot is assumed to
    be refilled. They are computed HERE, while the day's raw trades are in hand,
    rather than re-derived later from the store -- the store keeps counts, not
    P&L, and a bound recomputed against a different book would not describe this
    observation."""
    actual_net = le._net(day_rows)
    if not hyp.simulable or hyp.keep is None:
        return {"actual_net": actual_net, "hypo_net": None, "delta": None,
                "n_actual": len(day_rows), "n_hypo": None,
                "delta_low": None, "delta_high": None,
                "simulable": 0, "favorable_if_positive": int(hyp.favorable_if_positive)}
    kept = hyp.keep(day_rows)
    hypo_net = le._net(kept)
    delta = hypo_net - actual_net

    day = eq._day_of(day_rows[0]) if day_rows else ""
    cap = eq.cap_for_day(day, eq.KNOWN_EPOCHS) if day else None
    at_cap = bool(cap and len(day_rows) >= cap)
    freed = max(0, len(day_rows) - len(kept)) if at_cap else 0
    bound = eq.refill_adjustment(day_rows, kept, freed)
    lo = bound.get("delta_low")
    hi = bound.get("delta_high")

    return {"actual_net": actual_net, "hypo_net": hypo_net,
            "delta": delta,
            "delta_low": lo if lo is not None else delta,
            "delta_high": hi if hi is not None else delta,
            "n_actual": len(day_rows), "n_hypo": len(kept),
            "simulable": 1, "favorable_if_positive": int(hyp.favorable_if_positive)}


# --------------------------------------------------------------------------
# store (writes ONLY here -- never the intraday book, never live config)
# --------------------------------------------------------------------------
def _connect(path: str = FORWARD_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS observations (
            day TEXT, key TEXT,
            actual_net REAL, hypo_net REAL, delta REAL,
            n_actual INTEGER, n_hypo INTEGER,
            simulable INTEGER, favorable_if_positive INTEGER,
            created_at TEXT, updated_at TEXT,
            PRIMARY KEY (day, key))""")
    # added after the first stores were written; ALTER is the only way to reach
    # an existing file, and a duplicate-column error just means it is present
    for _col in ("delta_low REAL", "delta_high REAL"):
        try:
            conn.execute("ALTER TABLE observations ADD COLUMN %s" % _col)
        except sqlite3.OperationalError:
            pass
    conn.execute("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY, value TEXT)""")
    conn.commit()
    return conn


def _get_meta(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO meta(key, value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (key, str(value)))


def accumulate(db_path: str = le.INTRADAY_DB, store_path: str = FORWARD_DB,
               day: Optional[str] = None) -> int:
    """Idempotently record one observation per (day, hypothesis). With no `day`
    it (re)builds the whole history from the paper book -- safe to run nightly,
    safe to run to seed the existing days. Returns rows upserted.

    On the very first run it stamps a BASELINE (the trades/day already known when
    forward-testing began). Everything at or before that baseline day is the same
    data the audit already saw; only days AFTER it count as genuinely new
    out-of-sample evidence -- which is what gates the ROBUST tier. This is the
    concrete encoding of 'don't let it learn off the same 67 trades'."""
    rows = le.load_closed_trades(db_path)
    by_day: Dict[str, List[Dict]] = defaultdict(list)
    for r in rows:
        d = _day_of(r)
        if d and (day is None or d == day):
            by_day[d].append(r)
    hyps = le.hypotheses()
    conn = _connect(store_path)
    now = _now_iso()
    written = 0
    try:
        for d in sorted(by_day):
            for hyp in hyps:
                ev = evaluate_day(by_day[d], hyp)
                conn.execute("""
                    INSERT INTO observations
                        (day, key, actual_net, hypo_net, delta, n_actual,
                         n_hypo, simulable, favorable_if_positive,
                         delta_low, delta_high, created_at, updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(day, key) DO UPDATE SET
                        actual_net=excluded.actual_net,
                        hypo_net=excluded.hypo_net, delta=excluded.delta,
                        n_actual=excluded.n_actual, n_hypo=excluded.n_hypo,
                        simulable=excluded.simulable,
                        favorable_if_positive=excluded.favorable_if_positive,
                        delta_low=excluded.delta_low,
                        delta_high=excluded.delta_high,
                        updated_at=excluded.updated_at
                """, (d, hyp.key, ev["actual_net"], ev["hypo_net"], ev["delta"],
                      ev["n_actual"], ev["n_hypo"], ev["simulable"],
                      ev["favorable_if_positive"], ev.get("delta_low"),
                      ev.get("delta_high"), now, now))
                written += 1
        # stamp the baseline exactly once, from the full known book
        if _get_meta(conn, "baseline_day") is None:
            all_days = defaultdict(int)
            for r in rows:
                dd = _day_of(r)
                if dd:
                    all_days[dd] += 1
            if all_days:
                _set_meta(conn, "baseline_day", max(all_days))
                _set_meta(conn, "baseline_trades", sum(all_days.values()))
                _set_meta(conn, "baseline_stamped_at", now)
        conn.commit()
    finally:
        conn.close()
    return written


def _baseline(store_path: str = FORWARD_DB) -> Dict:
    if not os.path.exists(store_path):
        return {"day": None, "trades": 0}
    conn = _connect(store_path)
    try:
        return {"day": _get_meta(conn, "baseline_day"),
                "trades": int(_get_meta(conn, "baseline_trades") or 0)}
    finally:
        conn.close()


def _load_observations(key: Optional[str] = None,
                       store_path: str = FORWARD_DB) -> List[Dict]:
    if not os.path.exists(store_path):
        return []
    conn = _connect(store_path)
    conn.row_factory = sqlite3.Row
    try:
        if key:
            cur = conn.execute(
                "SELECT * FROM observations WHERE key=? ORDER BY day", (key,))
        else:
            cur = conn.execute("SELECT * FROM observations ORDER BY key, day")
        return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# --------------------------------------------------------------------------
# evidence + tier computation (the whole point)
# --------------------------------------------------------------------------
def _bootstrap_ci(values: List[float], iters: int = BOOTSTRAP_ITERS,
                  seed: int = 12345, alpha: float = 0.05) -> (float, float):
    """Bootstrap CI on the SUM of per-day values (resampling days). Small
    day-counts are exactly why we bootstrap rather than trust a normal CI.

    Uses the Politis-Romano STATIONARY bootstrap (see evidence_quality): daily
    P&L is serially correlated, so resampling days independently would produce
    an interval that is too narrow and promote hypotheses too easily.

    `alpha` is two-sided and defaults to the conventional 5%. Pass a smaller
    value to widen the interval for multiple comparisons: scanning N hypotheses
    at 5% each means roughly N*0.05 expected false positives, so the family-wise
    interval is the one that should gate a promotion."""
    if not values:
        return (0.0, 0.0)
    return eq.stationary_bootstrap_ci(values, iters=iters, alpha=alpha,
                                      seed=seed)


def evidence(key: str, store_path: str = FORWARD_DB) -> Dict:
    """Cumulative out-of-sample evidence for one hypothesis, plus its auto tier.

    Tier ladder (never asserted from a single window -- see learning_engine):
        OBSERVED   : <2 usable days
        SUGGESTIVE : >=2 days with a favourable direction
        REPEATED   : favourable sign holds in BOTH out-of-sample halves
        ROBUST     : REPEATED, bootstrap CI excludes 0 (favourable side), AND at
                     least MIN_OOS_DAYS of genuinely NEW days beyond the baseline
                     (so ROBUST can never be earned from the seed window alone).
    """
    hyp = {h.key: h for h in le.hypotheses()}.get(key)
    obs = _load_observations(key, store_path)
    fav_pos = bool(hyp.favorable_if_positive) if hyp else True
    simulable = bool(hyp.simulable) if hyp else True
    baseline_day = _baseline(store_path)["day"]

    base = {"key": key, "days": len(obs),
            "trades": sum((o.get("n_actual") or 0) for o in obs),
            "simulable": simulable, "favorable_if_positive": fav_pos,
            "total_delta_favorable": 0.0, "oos_first": 0.0, "oos_second": 0.0,
            "repeated": False, "new_days": 0, "ci_low": 0.0, "ci_high": 0.0,
            "ci_family_low": 0.0, "ci_family_high": 0.0, "family_size": 1,
            "stat_caveats": [], "quality_caveats": [], "quality_notes": [],
            "epoch_consistency": None, "epoch_replicated": False,
            "capacity_tested": False, "tier_capped_by_quality": False,
            "tier_uncapped": le.TIER_OBSERVED,
            "tier": le.TIER_OBSERVED,
            "note": (hyp.note if hyp else "")}

    if not simulable:
        base["note"] = (base["note"] or
                        "not simulable -- awaiting a real prospective forward-test")
        base["tier"] = le.TIER_OBSERVED
        return base

    usable = [o for o in obs if o.get("delta") is not None]
    if not usable:
        return base

    # favourable-direction daily deltas (positive == supports the change)
    fav = [(o["delta"] if fav_pos else -o["delta"]) for o in usable]
    total = sum(fav)
    base["total_delta_favorable"] = round(total, 2)

    half = len(usable) // 2
    first = fav[:half] if half else []
    second = fav[half:] if half else fav
    base["oos_first"] = round(sum(first), 2)
    base["oos_second"] = round(sum(second), 2)

    # genuinely new evidence = days strictly after the baseline day
    new_days = sum(1 for o in usable
                   if baseline_day and o["day"] > baseline_day)
    base["new_days"] = new_days

    lo, hi = _bootstrap_ci(fav)
    base["ci_low"], base["ci_high"] = round(lo, 2), round(hi, 2)

    # Family-wise interval. Every hypothesis in the register is evaluated on the
    # same book at the same time, so the per-hypothesis 95% interval is the
    # wrong yardstick: at 5% each, a register of N produces about N*0.05 false
    # positives by construction. Bonferroni is crude but it is the honest floor,
    # and the alternative -- quoting the uncorrected interval -- is what makes a
    # scan of six subgroups look like six independent discoveries.
    family = max(1, len(le.hypotheses()))
    flo, fhi = _bootstrap_ci(fav, alpha=0.05 / family)
    base["family_size"] = family
    base["ci_family_low"], base["ci_family_high"] = round(flo, 2), round(fhi, 2)

    # tier ladder
    tier = le.TIER_OBSERVED
    if len(usable) >= 2 and total != 0:
        tier = le.TIER_SUGGESTIVE
    repeated = (len(usable) >= MIN_OOS_DAYS
                and sum(first) > 0 and sum(second) > 0)
    base["repeated"] = repeated
    if repeated:
        tier = le.TIER_REPEATED
        # ROBUST demands new forward evidence, not just the seed window
        if lo > 0 and new_days >= MIN_OOS_DAYS:
            tier = le.TIER_ROBUST
    base["tier"] = tier

    # An effect the interval cannot separate from zero is not a repeated signal,
    # however consistently its sign happens to have landed.
    stat_caveats = []
    if usable and lo <= 0 <= hi:
        stat_caveats.append(eq.CAVEAT_CI_CROSSES_ZERO)
    elif usable and family > 1 and flo <= 0 <= fhi:
        stat_caveats.append(eq.CAVEAT_NOT_FAMILY_SIGNIFICANT)
    base["stat_caveats"] = stat_caveats

    # Evidence-quality gate: a tier earned on a malformed sample is not earned.
    # This can only ever LOWER the tier, and it records why, so a dashboard
    # cannot render a confounded comparison as a strong one.
    #
    # The capacity objection is bounded against the raw book rather than assumed
    # fatal: the daily store holds counts, not P&L, so the refill range has to
    # be computed from the trades themselves.
    cap_survives = _capacity_sign_survives(obs, fav_pos)
    q = eq.assess_observations(obs, favorable_if_positive=fav_pos,
                               capacity_sign_survives=cap_survives)
    all_caveats = list(q["caveats"]) + stat_caveats
    capped = eq.apply_cap(tier, all_caveats)
    base["quality_caveats"] = all_caveats
    base["quality_notes"] = eq.explain(all_caveats)
    base["epoch_consistency"] = q["consistency"]
    base["epoch_replicated"] = eq.NOTE_EPOCH_REPLICATED in (q["notes"] or [])
    base["capacity_tested"] = eq.NOTE_CAPACITY_TESTED in (q["notes"] or [])
    base["tier_uncapped"] = tier
    base["tier"] = capped
    base["tier_capped_by_quality"] = capped != tier
    return base


def _capacity_sign_survives(obs, favorable_if_positive=True):
    """Does the result hold once every freed slot is assumed to be refilled?

    Aggregates the per-day bounds recorded at observation time. Returns
    True/False when the store can answer and None when it cannot -- and None is
    treated as unproven by the caller, so a gap here can only ever make the gate
    stricter, never looser."""
    lows, highs = [], []
    for o in obs:
        lo, hi = o.get("delta_low"), o.get("delta_high")
        if lo is None or hi is None:
            continue
        if not favorable_if_positive:
            lo, hi = -hi, -lo
        lows.append(lo)
        highs.append(hi)
    if not lows:
        return None
    total_low, total_high = sum(lows), sum(highs)
    return (total_low > 0 and total_high > 0) or (total_low < 0 and total_high < 0)


def summary(store_path: str = FORWARD_DB) -> List[Dict]:
    """One evidence row per hypothesis that has any observations, richest first."""
    keys = sorted({o["key"] for o in _load_observations(None, store_path)})
    out = [evidence(k, store_path) for k in keys]
    out.sort(key=lambda e: (-le.TIER_ORDER.get(e["tier"], 0), -e["trades"]))
    return out


def sync_tiers(store_path: str = FORWARD_DB,
               shadow_path: str = le.SHADOW_DB) -> int:
    """Write each hypothesis's computed evidence_tier into the shadow ledger
    (the sanctioned AUTO lane). Never touches human `status`. Only upgrades keys
    that already exist as proposals. Returns the number updated."""
    updated = 0
    for ev in summary(store_path):
        if le.set_evidence_tier(ev["key"], ev["tier"], shadow_path):
            updated += 1
    return updated


def audit_report(store_path: str = FORWARD_DB) -> Dict:
    """A 'rerun the audit' snapshot over accumulated forward-test evidence,
    plus how far we are from a statistically meaningful re-audit. Readiness is
    measured in NEW comparable trades accumulated AFTER the baseline -- not the
    seed window, which is the same data the original audit already used."""
    rows = _load_observations(None, store_path)
    days = sorted({o["day"] for o in rows})
    per_day_trades = {}
    for o in rows:
        per_day_trades[o["day"]] = o.get("n_actual") or 0
    trades = sum(per_day_trades.values())
    bl = _baseline(store_path)
    new_trades = max(0, trades - (bl["trades"] or 0))
    new_days = [d for d in days if bl["day"] and d > bl["day"]]
    ev = summary(store_path)
    remaining_50 = max(0, REAUDIT_MIN_TRADES - new_trades)
    remaining_100 = max(0, REAUDIT_TGT_TRADES - new_trades)
    return {
        "generated_at": _now_iso(),
        "days_accumulated": len(days),
        "day_range": [days[0], days[-1]] if days else [],
        "baseline_day": bl["day"],
        "baseline_trades": bl["trades"],
        "comparable_trades_total": trades,
        "new_comparable_trades": new_trades,
        "new_days": len(new_days),
        "reaudit_ready": new_trades >= REAUDIT_MIN_TRADES,
        "new_trades_to_min_reaudit": remaining_50,
        "new_trades_to_target_reaudit": remaining_100,
        "hypotheses": ev,
        "firewall": "research/recommend only -- no live gate, model or config "
                    "is touched; promotion to production remains a human "
                    "decision after the re-audit.",
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _fmt_ev(e: Dict) -> str:
    if not e["simulable"]:
        return (f"  [{e['tier']:<10}] {e['key']}\n"
                f"      days={e['days']} trades={e['trades']}  "
                f"NON-SIMULABLE -- {e['note']}")
    arrow = "supports change" if e["favorable_if_positive"] else \
            "supports baseline (delta<0 wanted)"
    return (f"  [{e['tier']:<10}] {e['key']}\n"
            f"      days={e['days']} trades={e['trades']} "
            f"favΔ={e['total_delta_favorable']:+,.0f} "
            f"(OOS {e['oos_first']:+,.0f} / {e['oos_second']:+,.0f}) "
            f"CI[{e['ci_low']:+,.0f}, {e['ci_high']:+,.0f}] "
            f"repeated={e['repeated']}  [{arrow}]"
            + (f"\n      note: {e['note']}" if e["note"] else ""))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Out-of-sample forward-test evidence accumulator "
                    "(research/recommend only)")
    ap.add_argument("--accumulate", action="store_true",
                    help="record one observation per (day, hypothesis) from the "
                         "paper book (idempotent; seeds existing days)")
    ap.add_argument("--day", metavar="YYYY-MM-DD",
                    help="restrict --accumulate to a single day")
    ap.add_argument("--summary", action="store_true",
                    help="cumulative evidence + tier per hypothesis")
    ap.add_argument("--evidence", metavar="KEY",
                    help="detailed evidence for one hypothesis key")
    ap.add_argument("--audit", action="store_true",
                    help="rerun-the-audit snapshot + re-audit readiness")
    ap.add_argument("--sync-tiers", action="store_true",
                    help="write computed evidence tiers into the shadow ledger "
                         "(auto lane; never touches human status)")
    ap.add_argument("--json", action="store_true", help="machine-readable JSON")
    args = ap.parse_args(argv)

    # read the paths from the current module globals (so tests / env overrides
    # take effect) rather than relying on def-time default binding.
    intraday = le.INTRADAY_DB
    store = FORWARD_DB
    shadow = le.SHADOW_DB

    if args.accumulate:
        n = accumulate(db_path=intraday, store_path=store, day=args.day)
        print(json.dumps({"observations_written": n}) if args.json
              else f"forward-test: wrote {n} observation(s)"
                   + (f" for {args.day}" if args.day else " (all days)"))
        return 0

    if args.sync_tiers:
        n = sync_tiers(store_path=store, shadow_path=shadow)
        print(json.dumps({"tiers_synced": n}) if args.json
              else f"synced evidence_tier into the shadow ledger for {n} key(s)")
        return 0

    if args.evidence:
        e = evidence(args.evidence, store_path=store)
        print(json.dumps(e, indent=2) if args.json else _fmt_ev(e))
        return 0

    if args.audit:
        rep = audit_report(store_path=store)
        if args.json:
            print(json.dumps(rep, indent=2))
        else:
            print("Forward-test audit snapshot "
                  "[research only -- nothing applied]")
            print("=" * 68)
            print(f"days accumulated : {rep['days_accumulated']} "
                  f"{rep['day_range']}")
            print(f"baseline         : {rep['baseline_trades']} trades "
                  f"through {rep['baseline_day']} (seed = the audit's own data)")
            print(f"NEW evidence     : {rep['new_comparable_trades']} trades "
                  f"over {rep['new_days']} new day(s)")
            print(f"re-audit at {REAUDIT_MIN_TRADES} NEW trades: "
                  f"{'READY' if rep['reaudit_ready'] else str(rep['new_trades_to_min_reaudit']) + ' to go'}")
            print("-" * 68)
            for e in rep["hypotheses"]:
                print(_fmt_ev(e))
            print("-" * 68)
            print(rep["firewall"])
        return 0

    # default: summary
    rows = summary(store_path=store)
    if args.json:
        print(json.dumps(rows, indent=2))
    elif not rows:
        print("No forward-test observations yet. Run --accumulate first.")
    else:
        print(f"Forward-test evidence -- {len(rows)} hypothesis(es) "
              f"[research only]")
        print("=" * 68)
        for e in rows:
            print(_fmt_ev(e))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
