#!/usr/bin/env python3
"""options_learning.py -- self-learning research layer for the options book
(Analysis tier).

WHY A SEPARATE POOL FROM THE EQUITY ENGINE
    learning_engine.py / forward_test.py reason about intraday EQUITY trades.
    Options are not comparable to those trades and must not be pooled with
    them:
        * cost structure differs by an order of magnitude (Rs 20 flat per
          order + 0.10% STT on sell premium; a round trip on a Rs 5,000 spread
          costs ~2.1% versus ~0.2% for equity intraday)
        * the payoff is non-linear and decays with time (theta), so "held N
          days" means something completely different
        * position size is quantised by lot size, not by a rupee stop
    Mixing them would let a handful of option trades swamp or mask an equity
    signal. So this keeps its own ledger at ~/options_learning.db while reusing
    the SAME tier vocabulary and the SAME firewall.

THE FIREWALL (identical to forward_test.py -- deliberately)
    * the options paper book is opened READ-ONLY
    * this module writes nothing except its own research ledger
    * it NEVER edits options_strategy / options_oi_scanner constants, the paper
      engine, live gates, or any production config
    * promotion to production remains a human decision, out of band

THE TIER LADDER (imported from learning_engine, not redefined)
    OBSERVED    seen in one window
    SUGGESTIVE  enough n and a direction, but the CI still spans zero
    REPEATED    the sign persists across out-of-sample halves
    ROBUST      REPEATED *and* the bootstrap CI excludes zero, earned on
                genuinely new days beyond the seed window

    A BACKTEST IS IN-SAMPLE. Backtest-derived evidence is capped at SUGGESTIVE
    no matter how good it looks -- that cap is enforced in code, not by
    convention, because the temptation to believe a pretty equity curve is
    exactly what this whole apparatus exists to resist.

CLI::

    python3 options_learning.py --observe-backtest results.json
    python3 options_learning.py --accumulate      # from the live paper book
    python3 options_learning.py --summary
    python3 options_learning.py --hypotheses
    python3 options_learning.py --report --json
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import evidence_quality as eq

logger = logging.getLogger(__name__)

DB_PATH = os.environ.get("OPTIONS_LEARNING_DB",
                         os.path.expanduser("~/options_learning.db"))

# Minimum comparable trades before a direction is worth naming at all.
MIN_ACTIONABLE_N = int(os.environ.get("OPTIONS_MIN_N", "20"))
# New out-of-sample days needed before ROBUST can ever be reached.
MIN_OOS_DAYS = int(os.environ.get("OPTIONS_MIN_OOS_DAYS", "4"))
BOOTSTRAP_ITERS = int(os.environ.get("OPTIONS_BOOTSTRAP_ITERS", "2000"))

SOURCE_BACKTEST = "backtest"        # in-sample; capped at SUGGESTIVE
SOURCE_PAPER = "paper_forward"      # genuinely out-of-sample

_DB_INITIALIZED = False


# ── tier vocabulary (single source of truth = learning_engine) ───────────────

def _tiers():
    import learning_engine as le
    return le


def tier_order(tier: str) -> int:
    le = _tiers()
    return le.TIER_ORDER.get(tier, 0)


# ── hypotheses ───────────────────────────────────────────────────────────────

@dataclass
class OptionHypothesis:
    """One falsifiable claim about the options strategy.

    ``param`` names the production constant it would change if it ever earned
    promotion -- recorded so the eventual human decision is unambiguous, NOT so
    anything here can apply it.
    """
    key: str
    title: str
    param: str
    current: str
    variants: List[Any]
    question: str
    favorable_if_positive: bool = True
    note: str = ""


def hypotheses() -> List[OptionHypothesis]:
    """The research questions worth spending evidence on.

    Each is a SINGLE change. Deliberately not combined: stacking changes is how
    a small sample gets overfitted into a narrative, which is precisely the
    failure the equity audit caught.
    """
    return [
        OptionHypothesis(
            key="wall_ratio",
            title="How concentrated must OI be to count as a wall?",
            param="options_oi_scanner.WALL_RATIO",
            current="1.5",
            variants=[1.5, 2.0, 2.5, 3.0],
            question=("A higher bar means fewer but supposedly higher-quality "
                      "signals. Does net P&L per trade actually improve, or do "
                      "we just trade less?"),
            note="Ratio-based, so unit differences between bhavcopy (lots) and "
                 "the live feed (units) cannot distort it.",
        ),
        OptionHypothesis(
            key="confluence_tol",
            title="How close must the level and the strike be?",
            param="options_oi_scanner.CONFLUENCE_TOL_PCT",
            current="1.0",
            variants=[0.5, 1.0, 1.5, 2.0],
            question=("Tighter tolerance should mean truer confluence. If "
                      "loosening it does not hurt, the 'confluence' idea is "
                      "doing less work than claimed."),
        ),
        OptionHypothesis(
            key="spread_vs_naked",
            title="Do debit spreads beat naked longs after charges?",
            param="options_strategy.prefer_spread",
            current="True",
            variants=[True, False],
            question=("A spread caps profit and adds two more orders of "
                      "brokerage, but cuts cost and theta. With Rs 20/order "
                      "flat this is a genuinely open question."),
        ),
        OptionHypothesis(
            key="target_pct",
            title="Is a +50% premium target the right exit?",
            param="options_strategy.TARGET_PCT",
            current="50.0",
            variants=[30.0, 50.0, 75.0, 100.0],
            question=("Options decay, so waiting for a bigger move costs theta "
                      "every day. Where is the balance?"),
        ),
        OptionHypothesis(
            key="stop_pct",
            title="Is a -40% premium stop too tight for option noise?",
            param="options_strategy.STOP_PCT",
            current="40.0",
            variants=[30.0, 40.0, 60.0],
            question=("Premium is far more volatile than spot. A tight stop may "
                      "simply harvest noise into charges."),
        ),
        OptionHypothesis(
            key="max_dte",
            title="Which expiry window works?",
            param="options_strategy.MAX_DTE",
            current="45",
            variants=[7, 15, 30, 45],
            question=("Near expiry buys cheap gamma but brutal theta. Far "
                      "expiry is the opposite."),
        ),
        OptionHypothesis(
            key="index_vs_stock",
            title="Are index options better than stock options here?",
            param="universe selection",
            current="both",
            variants=["index", "stock"],
            question=("Index options are far more liquid, so slippage should be "
                      "smaller. Stock options may carry more S/R signal."),
        ),
        OptionHypothesis(
            key="min_touches",
            title="Do repeatedly-tested levels perform better?",
            param="level touch filter",
            current="1",
            variants=[1, 2, 3],
            question=("The clustering already counts touches. If touch count "
                      "does not predict, the level model is weaker than it "
                      "looks."),
        ),
        OptionHypothesis(
            key="slippage_sensitivity",
            title="How much slippage does the edge survive?",
            param="execution assumption",
            current="2.0",
            variants=[0.0, 1.0, 2.0, 4.0],
            question=("Not a strategy knob -- a fragility probe. An edge that "
                      "dies at 2% slippage was never an edge, it was an "
                      "execution assumption."),
            note="Diagnostic only. Never promotable to production.",
        ),
    ]


def hypothesis(key: str) -> Optional[OptionHypothesis]:
    for h in hypotheses():
        if h.key == key:
            return h
    return None


# ── storage ──────────────────────────────────────────────────────────────────

def _connect(path: str = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db(path: str = None) -> None:
    global _DB_INITIALIZED
    if _DB_INITIALIZED and path is None:
        return
    conn = _connect(path)
    try:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS opt_observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL,
            variant TEXT NOT NULL,
            source TEXT NOT NULL,
            window_start TEXT,
            window_end TEXT,
            symbols TEXT,
            n_trades INTEGER,
            net_pnl REAL,
            baseline_net_pnl REAL,
            delta REAL,
            win_rate REAL,
            profit_factor REAL,
            max_drawdown REAL,
            charges REAL,
            recorded_at TEXT NOT NULL,
            detail TEXT,
            UNIQUE(key, variant, source, window_start, window_end, symbols)
        );
        CREATE INDEX IF NOT EXISTS idx_obs_key ON opt_observations(key);
        CREATE INDEX IF NOT EXISTS idx_obs_source ON opt_observations(source);

        CREATE TABLE IF NOT EXISTS opt_meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """)
        conn.commit()
    finally:
        conn.close()
    if path is None:
        _DB_INITIALIZED = True


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_observation(key: str, variant: Any, source: str, stats: Dict,
                       baseline: Optional[Dict] = None,
                       window: Optional[Tuple[str, str]] = None,
                       symbols: Optional[Sequence[str]] = None,
                       detail: Optional[Dict] = None,
                       path: str = None) -> bool:
    """Append one measurement. Idempotent on (key, variant, source, window, symbols).

    Returns True when a new row was written, False when it was a duplicate --
    so re-running a backtest cannot silently inflate the sample size, which
    would be the easiest way for this whole system to start lying.
    """
    ensure_db(path)
    if source not in (SOURCE_BACKTEST, SOURCE_PAPER):
        raise ValueError("unknown source: %s" % source)

    w0, w1 = (window or (None, None))
    syms = ",".join(sorted(symbols)) if symbols else ""
    net = stats.get("net_pnl")
    base_net = (baseline or {}).get("net_pnl")
    delta = (round(net - base_net, 2)
             if net is not None and base_net is not None else None)

    conn = _connect(path)
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO opt_observations "
            "(key, variant, source, window_start, window_end, symbols, "
            " n_trades, net_pnl, baseline_net_pnl, delta, win_rate, "
            " profit_factor, max_drawdown, charges, recorded_at, detail) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, str(variant), source, w0, w1, syms,
             stats.get("trades"), net, base_net, delta,
             stats.get("win_rate"), stats.get("profit_factor"),
             stats.get("max_drawdown"), stats.get("charges"),
             _now_iso(), json.dumps(detail or {}, default=str)),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def load_observations(key: Optional[str] = None, source: Optional[str] = None,
                      path: str = None) -> List[Dict]:
    ensure_db(path)
    conn = _connect(path)
    try:
        sql = "SELECT * FROM opt_observations WHERE 1=1"
        params: List[Any] = []
        if key:
            sql += " AND key = ?"
            params.append(key)
        if source:
            sql += " AND source = ?"
            params.append(source)
        sql += " ORDER BY window_start, id"
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


# ── statistics ───────────────────────────────────────────────────────────────

def _bootstrap_ci(values: Sequence[float], iters: int = BOOTSTRAP_ITERS,
                  alpha: float = 0.05,
                  seed: int = 12345) -> Tuple[float, float]:
    """Stationary-bootstrap CI on the SUM. Seeded so reports are reproducible.

    Politis-Romano block resampling rather than i.i.d.: option P&L is strongly
    serially correlated (vol regimes persist, and a spread's daily marks are
    not independent draws), so an i.i.d. interval would understate the spread.
    """
    return eq.stationary_bootstrap_ci(values, iters=iters, alpha=alpha,
                                      seed=seed)


def evidence(key: str, path: str = None) -> Dict:
    """Cumulative evidence for one hypothesis, with an honestly-capped tier.

    The cap is the important part: observations sourced from a backtest are
    IN-SAMPLE and can never lift the tier above SUGGESTIVE, regardless of how
    large the measured delta or how tight the interval.
    """
    le = _tiers()
    hyp = hypothesis(key)
    obs = load_observations(key, path=path)

    base = {
        "key": key,
        "title": hyp.title if hyp else key,
        "param": hyp.param if hyp else "",
        "current": hyp.current if hyp else "",
        "observations": len(obs),
        "backtest_obs": sum(1 for o in obs if o["source"] == SOURCE_BACKTEST),
        "forward_obs": sum(1 for o in obs if o["source"] == SOURCE_PAPER),
        "trades": sum((o.get("n_trades") or 0) for o in obs),
        "best_variant": None,
        "best_delta": None,
        "total_delta": 0.0,
        "oos_first": 0.0,
        "oos_second": 0.0,
        "repeated": False,
        "ci_low": 0.0,
        "ci_high": 0.0,
        "ci_family_low": 0.0,
        "ci_family_high": 0.0,
        "family_size": 1,
        "min_track_record_days": MIN_OOS_DAYS,
        "stat_caveats": [],
        "tier_capped_by_stats": False,
        "tier": le.TIER_OBSERVED,
        "capped_in_sample": False,
        "note": hyp.note if hyp else "",
        "variants": {},
    }
    if not obs:
        return base

    # per-variant aggregation
    by_variant: Dict[str, List[Dict]] = {}
    for o in obs:
        by_variant.setdefault(o["variant"], []).append(o)

    summaries = {}
    for variant, rows in by_variant.items():
        nets = [r["net_pnl"] for r in rows if r["net_pnl"] is not None]
        deltas = [r["delta"] for r in rows if r["delta"] is not None]
        summaries[variant] = {
            "observations": len(rows),
            "trades": sum((r.get("n_trades") or 0) for r in rows),
            "net_pnl": round(sum(nets), 2) if nets else None,
            "total_delta": round(sum(deltas), 2) if deltas else None,
            "win_rate": (round(sum(r["win_rate"] for r in rows
                                   if r["win_rate"] is not None) /
                               max(sum(1 for r in rows
                                       if r["win_rate"] is not None), 1), 1)
                         if any(r["win_rate"] is not None for r in rows)
                         else None),
        }
    base["variants"] = summaries

    scored = [(v, s["total_delta"]) for v, s in summaries.items()
              if s["total_delta"] is not None]
    if scored:
        scored.sort(key=lambda kv: -kv[1])
        base["best_variant"], base["best_delta"] = scored[0]

    deltas = [o["delta"] for o in obs if o["delta"] is not None]
    if not deltas:
        return base

    fav_pos = hyp.favorable_if_positive if hyp else True
    fav = [d if fav_pos else -d for d in deltas]
    base["total_delta"] = round(sum(fav), 2)

    half = len(fav) // 2
    first, second = (fav[:half], fav[half:]) if half else ([], fav)
    base["oos_first"] = round(sum(first), 2)
    base["oos_second"] = round(sum(second), 2)

    lo, hi = _bootstrap_ci(fav)
    base["ci_low"], base["ci_high"] = round(lo, 2), round(hi, 2)

    # ---- multiple comparisons ----
    # Every hypothesis in the register is scored against the SAME paper book in
    # the same run. At 5% each, a register of N manufactures ~N*0.05 apparent
    # winners by construction, so the per-hypothesis interval is the wrong
    # yardstick for a promotion. Bonferroni is crude, but unlike Benjamini-
    # Hochberg it stays valid under arbitrary dependence -- and these
    # hypotheses are heavily dependent, since they re-slice one book.
    family = max(1, len(hypotheses()))
    fam_alpha = 0.05 / family
    base["family_size"] = family
    flo_all, fhi_all = _bootstrap_ci(fav, alpha=fam_alpha)
    base["ci_family_low"] = round(flo_all, 2)
    base["ci_family_high"] = round(fhi_all, 2)

    # ---- tier ladder ----
    tier = le.TIER_OBSERVED
    n_trades = base["trades"]
    if len(fav) >= 2 and n_trades >= MIN_ACTIONABLE_N and sum(fav) != 0:
        tier = le.TIER_SUGGESTIVE

    fwd = [o for o in obs if o["source"] == SOURCE_PAPER
           and o["delta"] is not None]
    fwd_fav = [(o["delta"] if fav_pos else -o["delta"]) for o in fwd]
    # Minimum track record: the more hypotheses scanned, the longer the forward
    # record must be before the best can be told from the luckiest.
    min_days = eq.min_track_record_days(family, base=MIN_OOS_DAYS)
    base["min_track_record_days"] = min_days
    if len(fwd_fav) >= MIN_OOS_DAYS:
        fh = len(fwd_fav) // 2
        f1, f2 = fwd_fav[:fh], fwd_fav[fh:]
        if fh and sum(f1) > 0 and sum(f2) > 0:
            base["repeated"] = True
            tier = le.TIER_REPEATED
            # ROBUST needs the FAMILY-corrected interval to clear zero, and a
            # track record long enough for that interval to mean anything.
            flo, _fhi = _bootstrap_ci(fwd_fav, alpha=fam_alpha)
            base["ci_fwd_family_low"] = round(flo, 2)
            if flo > 0 and len(fwd_fav) >= min_days:
                tier = le.TIER_ROBUST

    # A sign the interval cannot separate from zero is not an effect, however
    # consistently it has landed. These can only ever LOWER the tier.
    stat_caveats = []
    if lo <= 0 <= hi:
        stat_caveats.append(eq.CAVEAT_CI_CROSSES_ZERO)
    elif family > 1 and flo_all <= 0 <= fhi_all:
        stat_caveats.append(eq.CAVEAT_NOT_FAMILY_SIGNIFICANT)
    base["stat_caveats"] = stat_caveats
    if stat_caveats:
        capped = eq.apply_cap(tier, stat_caveats)
        if tier_order(capped) < tier_order(tier):
            base["tier_capped_by_stats"] = True
        tier = capped

    # The firewall, enforced in code: in-sample evidence cannot exceed
    # SUGGESTIVE even if the numbers look spectacular.
    if not fwd and tier_order(tier) > tier_order(le.TIER_SUGGESTIVE):
        tier = le.TIER_SUGGESTIVE
        base["capped_in_sample"] = True
    if not fwd and tier_order(tier) == tier_order(le.TIER_SUGGESTIVE):
        base["capped_in_sample"] = True

    base["tier"] = tier
    return base


def summary(path: str = None) -> List[Dict]:
    keys = sorted({o["key"] for o in load_observations(path=path)})
    rows = [evidence(k, path=path) for k in keys]
    rows.sort(key=lambda r: (-tier_order(r["tier"]), -(r["trades"] or 0)))
    return rows


# ── ingestion ────────────────────────────────────────────────────────────────

def observe_backtest_sweep(key: str, sweep_rows: Sequence[Dict],
                           symbols: Sequence[str], window: Tuple[str, str],
                           baseline_value: Any = None,
                           path: str = None) -> Dict:
    """Record a one-parameter sweep from options_backtest.sweep().

    The baseline is the CURRENT production value, so every delta answers the
    only question that matters: would changing this have helped, versus what we
    actually do today?
    """
    hyp = hypothesis(key)
    if baseline_value is None and hyp is not None:
        baseline_value = hyp.current

    baseline_stats = None
    for row in sweep_rows:
        if str(row.get("value")) == str(baseline_value):
            baseline_stats = row.get("stats")
            break

    written, skipped = 0, 0
    for row in sweep_rows:
        ok = record_observation(
            key, row.get("value"), SOURCE_BACKTEST, row.get("stats") or {},
            baseline=baseline_stats, window=window, symbols=symbols,
            detail={"signals": row.get("signals"),
                    "config_label": row.get("config_label")},
            path=path,
        )
        written += 1 if ok else 0
        skipped += 0 if ok else 1

    return {"key": key, "written": written, "duplicates": skipped,
            "baseline_variant": str(baseline_value),
            "baseline_found": baseline_stats is not None}


def accumulate_from_paper(path: str = None,
                          book: Any = None) -> Dict:
    """Fold the live options paper book into the forward (out-of-sample) pool.

    Read-only against the paper book. This is the ONLY source that can lift a
    hypothesis above SUGGESTIVE, because it is the only genuinely prospective
    evidence available.
    """
    if book is None:
        import options_paper_engine as book

    trades = book.get_closed_trades() or []
    if not trades:
        return {"trades": 0, "written": 0,
                "note": "no closed options trades yet"}

    def _day(t):
        v = t.get("closed_at") or t.get("opened_at") or ""
        return str(v)[:10]

    days = sorted({_day(t) for t in trades if _day(t)})
    if not days:
        return {"trades": len(trades), "written": 0,
                "note": "trades lack timestamps"}

    written = 0
    for d in days:
        rows = [t for t in trades if _day(t) == d]
        nets = [t.get("net_pnl") or 0.0 for t in rows]
        wins = [x for x in nets if x > 0]
        stats = {
            "trades": len(rows),
            "net_pnl": round(sum(nets), 2),
            "win_rate": round(len(wins) / len(rows) * 100.0, 1) if rows else None,
            "charges": round(sum(t.get("charges_total") or 0.0 for t in rows), 2),
        }
        # Records the realised book as the live-configuration arm. Counterfactual
        # arms need a prospective shadow run, not a re-read of the same trades --
        # re-scoring history against a different rule would be in-sample again.
        if record_observation("live_config", "current", SOURCE_PAPER, stats,
                              baseline=None, window=(d, d),
                              symbols=sorted({t.get("underlying") or ""
                                              for t in rows}),
                              detail={"exit_reasons":
                                      sorted({t.get("exit_reason") or ""
                                              for t in rows})},
                              path=path):
            written += 1

    return {"trades": len(trades), "days": len(days), "written": written}


# ── reporting ────────────────────────────────────────────────────────────────

def report(path: str = None) -> Dict:
    rows = summary(path=path)
    le = _tiers()
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["tier"]] = counts.get(r["tier"], 0) + 1
    return {
        "generated_at": _now_iso(),
        "hypotheses_tracked": len(rows),
        "tier_counts": counts,
        "robust": [r["key"] for r in rows if r["tier"] == le.TIER_ROBUST],
        "rows": rows,
        "firewall": ("research only -- nothing here modifies live options "
                     "trading, gates, scoring or production config"),
    }


def _fmt(r: Dict) -> str:
    cap = " [in-sample cap]" if r.get("capped_in_sample") else ""
    best = (" best=%s(%+,.0f)" % (r["best_variant"], r["best_delta"])
            if r.get("best_delta") is not None else "")
    return ("  %-22s %-11s n=%-5s obs=%-3s%s%s"
            % (r["key"], r["tier"], r["trades"], r["observations"], best, cap))


def main(argv: Optional[List[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description="Options self-learning research layer")
    ap.add_argument("--hypotheses", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--evidence", default=None, metavar="KEY")
    ap.add_argument("--accumulate", action="store_true",
                    help="fold the live paper book into the forward pool")
    ap.add_argument("--observe-backtest", default=None, metavar="JSON",
                    help="ingest a sweep JSON produced by options_backtest")
    ap.add_argument("--key", default=None, help="hypothesis key for ingestion")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.hypotheses:
        hs = hypotheses()
        if args.json:
            print(json.dumps([h.__dict__ for h in hs], indent=2, default=str))
            return 0
        print("\nOPTIONS RESEARCH HYPOTHESES (%d)\n" % len(hs))
        for h in hs:
            print("  %-22s %s" % (h.key, h.title))
            print("  %-22s param=%s current=%s variants=%s"
                  % ("", h.param, h.current, h.variants))
            print("  %-22s %s\n" % ("", h.question))
        return 0

    if args.observe_backtest:
        if not args.key:
            print("--observe-backtest requires --key")
            return 2
        with open(args.observe_backtest) as fh:
            rows = json.load(fh)
        if not isinstance(rows, list):
            print("expected a sweep JSON list")
            return 2
        w0 = w1 = None
        syms: List[str] = []
        res = observe_backtest_sweep(args.key, rows, syms, (w0, w1))
        print(json.dumps(res, indent=2))
        return 0

    if args.accumulate:
        res = accumulate_from_paper()
        print(json.dumps(res, indent=2))
        return 0

    if args.evidence:
        e = evidence(args.evidence)
        print(json.dumps(e, indent=2, default=str))
        return 0

    if args.report or args.summary or True:
        rep = report()
        if args.json:
            print(json.dumps(rep, indent=2, default=str))
            return 0
        print("\nOPTIONS LEARNING -- EVIDENCE SUMMARY")
        print("  tracked: %d   tiers: %s"
              % (rep["hypotheses_tracked"], rep["tier_counts"] or "-"))
        if not rep["rows"]:
            print("\n  no observations yet. Run a backtest sweep and ingest it.")
        for r in rep["rows"]:
            print(_fmt(r))
        print("\n  %s" % rep["firewall"])
        print("  Backtest evidence is IN-SAMPLE and capped at SUGGESTIVE.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
