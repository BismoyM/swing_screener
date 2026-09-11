#!/usr/bin/env python3
# ─────────────────────────────────────────────────────────────
# strategy_rotation.py — RECOMMEND-ONLY strategy rotation layer
#
# Architecture tier: RESEARCH ONLY (read-only, recommend-only)
#
# WHAT THIS ANSWERS
# -----------------
#       "Given what we currently know, which EXISTING strategy
#        deserves more or less attention?"
#
# It does not create strategies, tune thresholds, size positions or touch a
# single line of production configuration. It reads the evidence the
# self-learning layer has already accumulated and maps it onto one of four
# attention levels, then states plainly why -- and what would have to be true
# before the recommendation could be trusted.
#
# THE TIER GATE (the whole point)
# -------------------------------
#       ROBUST      -> rotation recommendation allowed
#       REPEATED    -> cautious recommendation (one step, never PAUSE)
#       SUGGESTIVE  -> monitor only, no status change
#       OBSERVED    -> no rotation at all
#
# Nothing about the regime->setup mapping is hard-coded. Which setup suits
# which regime is COMPUTED from attribution; if the book has only ever traded
# one regime, the engine says so and refuses to generalise.
#
# FIREWALL (absolute)
# -------------------
# This module never enables/disables a strategy, changes a threshold, a score,
# capital allocation, or opens/closes a position. It emits text.
# ─────────────────────────────────────────────────────────────
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import evidence_quality as eq
import regime_snapshot as rs
import research_agents as ra

log = logging.getLogger("strategy_rotation")

FIREWALL = ("recommend-only -- rotation never enables or disables a strategy, "
            "changes a threshold, a score, capital allocation, or opens or "
            "closes any position. A human decides, out-of-band.")

# What this layer changes in production: nothing, ever, by construction.
# Published on every recommendation so "MONITOR_ONLY" can never be misread
# as something that already took effect.
PRODUCTION_EFFECT = "NONE"

# ── attention levels ────────────────────────────────────────────────────────
PRIORITISE = "PRIORITISE"
NORMAL = "NORMAL"
DEPRIORITISE = "DEPRIORITISE"
PAUSE_CANDIDATE = "PAUSE_CANDIDATE"

STATUS_ORDER = {PAUSE_CANDIDATE: 0, DEPRIORITISE: 1, NORMAL: 2, PRIORITISE: 3}

# Shadow-simulator capital multipliers. These are ASSUMPTIONS, declared openly
# in the simulator output -- not measured behaviour.
ROTATION_WEIGHT = {PRIORITISE: 1.25, NORMAL: 1.0,
                   DEPRIORITISE: 0.5, PAUSE_CANDIDATE: 0.0}

# ── what each evidence tier permits ─────────────────────────────────────────
ACT_NONE = "NO_ROTATION"        # OBSERVED
ACT_MONITOR = "MONITOR_ONLY"    # SUGGESTIVE
ACT_CAUTIOUS = "CAUTIOUS"       # REPEATED
ACT_ALLOWED = "ALLOWED"         # ROBUST

TIER_PERMISSION = {
    ra.TIER_OBSERVED: ACT_NONE,
    ra.TIER_SUGGESTIVE: ACT_MONITOR,
    ra.TIER_REPEATED: ACT_CAUTIOUS,
    ra.TIER_ROBUST: ACT_ALLOWED,
}

CONFIDENCE_BY_TIER = {
    ra.TIER_OBSERVED: "NONE",
    ra.TIER_SUGGESTIVE: "LOW",
    ra.TIER_REPEATED: "MEDIUM",
    ra.TIER_ROBUST: "HIGH",
}

MIN_N = int(os.environ.get("ROTATION_MIN_N", "8"))
MIN_NEW_DAYS = int(os.environ.get("ROTATION_MIN_NEW_DAYS", "4"))
DEFAULT_STATUS = NORMAL


def _tier_rank(t: Optional[str]) -> int:
    return ra.TIER_ORDER.get(t or ra.TIER_OBSERVED, 0)


# ═══════════════════════════════════════════════════════════════════════════
# per-strategy evidence  (pure; `as_of` enforces no look-ahead)
# ═══════════════════════════════════════════════════════════════════════════
def strategy_evidence(trades: Sequence[Dict],
                      regime_history: Optional[Dict[str, Dict]] = None,
                      baseline_day: Optional[str] = None,
                      as_of: Optional[str] = None,
                      family: Optional[int] = None) -> Dict[str, Dict]:
    """Evidence per EXISTING setup, computed only from data strictly before
    `as_of`. That cutoff is what makes the shadow simulator honest.
    """
    hist = regime_history or {}
    rows = [t for t in trades if t.get("entry_time")]
    if as_of:
        rows = [t for t in rows if t["entry_time"][:10] < as_of]

    groups: Dict[str, List[Dict]] = {}
    for t in rows:
        groups.setdefault(t.get("setup_type") or "?", []).append(t)

    # The rotation family is the set of strategies being ranked together --
    # ranking 5 setups and reporting the best is 5 tests, not one.
    fam = family or max(1, len(groups))

    out: Dict[str, Dict] = {}
    for setup, rs_ in groups.items():
        rs_ = sorted(rs_, key=lambda t: t["entry_time"])
        n = len(rs_)
        net = sum(float(t.get("net_pnl") or 0) for t in rs_)
        gross = sum(float(t.get("gross_pnl") or 0) for t in rs_)
        charges = sum(float(t.get("charges_total") or 0) for t in rs_)
        wins = sum(1 for t in rs_ if float(t.get("net_pnl") or 0) > 0)

        by_day: Dict[str, float] = {}
        for t in rs_:
            d = t["entry_time"][:10]
            by_day[d] = by_day.get(d, 0.0) + float(t.get("net_pnl") or 0)
        days = sorted(by_day)
        daily = [by_day[d] for d in days]

        half = len(daily) // 2
        first = sum(daily[:half]) if half else 0.0
        second = sum(daily[half:]) if half else sum(daily)
        stable = bool(half) and ((first > 0) == (second > 0)) and net != 0

        lo, hi = eq.stationary_bootstrap_ci(daily)
        flo, fhi = eq.stationary_bootstrap_ci(daily, alpha=0.05 / fam)

        new_days = ([d for d in days if baseline_day and d > baseline_day]
                    if baseline_day else [])

        # regime attribution -- computed, never assumed
        by_regime: Dict[str, Dict] = {}
        for t in rs_:
            rec = rs.regime_for(t["entry_time"][:10], hist)
            b = by_regime.setdefault(rec["regime"],
                                     {"trades": 0, "net": 0.0})
            b["trades"] += 1
            b["net"] += float(t.get("net_pnl") or 0)
        for b in by_regime.values():
            b["net"] = round(b["net"], 2)
        known_regimes = [k for k in by_regime if k != rs.REGIME_UNKNOWN]

        caveats: List[str] = []
        if n < MIN_N:
            caveats.append("THIN_SAMPLE: %d trade(s) < %d" % (n, MIN_N))
        if half and not stable:
            caveats.append("SIGN_FLIP: %+.0f then %+.0f" % (first, second))
        if lo <= 0 <= hi:
            caveats.append("CI_CROSSES_ZERO: [%.0f, %.0f]" % (lo, hi))
        elif flo <= 0 <= fhi:
            caveats.append("NOT_FAMILY_SIGNIFICANT across %d strategies" % fam)
        if len(known_regimes) < 2:
            only = known_regimes[0] if known_regimes else "UNKNOWN"
            caveats.append("SINGLE_REGIME: all evidence from %s" % only)
        if len(new_days) < MIN_NEW_DAYS:
            caveats.append("INSUFFICIENT_FORWARD: %d new day(s) < %d"
                           % (len(new_days), MIN_NEW_DAYS))

        # tier ladder, scoped to this strategy
        tier = ra.TIER_OBSERVED
        if n >= MIN_N and net != 0:
            tier = ra.TIER_SUGGESTIVE
        if tier == ra.TIER_SUGGESTIVE and stable and len(new_days) >= MIN_NEW_DAYS:
            tier = ra.TIER_REPEATED
            if flo > 0 or fhi < 0:
                tier = ra.TIER_ROBUST

        out[setup] = {
            "strategy": setup,
            "sample_size": n,
            "days": len(days),
            "net_pnl": round(net, 2),
            "gross_pnl": round(gross, 2),
            "charges": round(charges, 2),
            "net_expectancy": round(net / n, 2) if n else 0.0,
            "win_rate": round(100.0 * wins / n, 1) if n else 0.0,
            "first_half": round(first, 2), "second_half": round(second, 2),
            "stable": stable,
            "ci_low": round(lo, 2), "ci_high": round(hi, 2),
            "ci_family_low": round(flo, 2), "ci_family_high": round(fhi, 2),
            "rotation_family": fam,
            "new_days": len(new_days),
            "by_regime": by_regime,
            "regimes_observed": sorted(known_regimes),
            "regime": (known_regimes[0] if len(known_regimes) == 1
                       else ("MIXED" if known_regimes else rs.REGIME_UNKNOWN)),
            "evidence_tier": tier,
            "blocking_caveats": caveats,
            "as_of": as_of,
        }
    return out


# ═══════════════════════════════════════════════════════════════════════════
# recommendation
# ═══════════════════════════════════════════════════════════════════════════
def _direction(ev: Dict) -> int:
    """+1 deserves more attention, -1 less, 0 indifferent. Sign of net only."""
    net = ev["net_pnl"]
    if net > 0:
        return 1
    if net < 0:
        return -1
    return 0


def _criteria(ev: Dict) -> List[Dict]:
    """The explicit checklist behind a recommendation.

    Every item is read off values the evidence builder already computed -- this
    adds no analysis, it only makes the reasoning legible. "Why NOT rotate" is
    more useful than a green/red verdict, so unmet criteria are first-class
    output rather than something the reader has to infer from a missing badge.
    """
    n = ev["sample_size"]
    direction = _direction(ev)
    regimes = ev.get("regimes_observed") or []
    flo, fhi = ev.get("ci_family_low", 0.0), ev.get("ci_family_high", 0.0)
    family_sig = flo > 0 or fhi < 0
    return [
        {"code": "SAMPLE", "met": n >= MIN_N,
         "label": ("enough observations (%d trades)" % n if n >= MIN_N
                   else "too few observations (%d < %d)" % (n, MIN_N))},
        {"code": "DIRECTION", "met": direction != 0,
         "label": ("recent performance %s (net %+.0f)"
                   % ("favourable" if direction > 0 else "weak", ev["net_pnl"])
                   if direction else "no directional signal (flat)")},
        {"code": "STABILITY", "met": bool(ev.get("stable")),
         "label": ("effect holds across both halves"
                   if ev.get("stable") else
                   "effect does not hold across both halves (%+.0f then %+.0f)"
                   % (ev.get("first_half", 0.0), ev.get("second_half", 0.0)))},
        {"code": "FAMILY_ADJUSTED", "met": family_sig,
         "label": ("family-adjusted evidence is robust across %d strategies"
                   % ev.get("rotation_family", 1) if family_sig else
                   "family-adjusted evidence not robust")},
        {"code": "CROSS_REGIME", "met": len(regimes) >= 2,
         "label": ("confirmed across %d regimes (%s)"
                   % (len(regimes), ", ".join(regimes)) if len(regimes) >= 2
                   else "only %s regime observed"
                   % (regimes[0] if regimes else "UNKNOWN"))},
        {"code": "FORWARD", "met": ev.get("new_days", 0) >= MIN_NEW_DAYS,
         "label": ("%d new forward day(s)" % ev.get("new_days", 0)
                   if ev.get("new_days", 0) >= MIN_NEW_DAYS else
                   "insufficient forward confirmation (%d new day(s) < %d)"
                   % (ev.get("new_days", 0), MIN_NEW_DAYS))},
    ]


def recommend_for(ev: Dict, current_status: str = DEFAULT_STATUS,
                  global_caveats: Optional[Sequence[str]] = None) -> Dict:
    """Map one strategy's evidence to an attention level under the tier gate."""
    tier = ev["evidence_tier"]
    permission = TIER_PERMISSION.get(tier, ACT_NONE)
    caveats = list(ev.get("blocking_caveats") or [])
    caveats += list(global_caveats or [])

    direction = _direction(ev)
    recommended = current_status
    reason: str

    if permission == ACT_NONE:
        recommended = current_status
        reason = ("evidence tier is OBSERVED (%d trade(s)); no rotation is "
                  "permitted at this tier" % ev["sample_size"])
    elif permission == ACT_MONITOR:
        recommended = current_status
        reason = ("evidence tier is SUGGESTIVE -- direction is %s (net %+.0f "
                  "over %d trades) but this tier permits monitoring only, not "
                  "a status change"
                  % ("favourable" if direction > 0 else
                     "unfavourable" if direction < 0 else "flat",
                     ev["net_pnl"], ev["sample_size"]))
    elif permission == ACT_CAUTIOUS:
        # one step only, and never all the way to PAUSE_CANDIDATE
        step = STATUS_ORDER[current_status] + (1 if direction > 0
                                               else -1 if direction < 0 else 0)
        step = max(STATUS_ORDER[DEPRIORITISE], min(STATUS_ORDER[PRIORITISE], step))
        recommended = next(k for k, v in STATUS_ORDER.items() if v == step)
        reason = ("evidence tier is REPEATED -- the sign held across both "
                  "out-of-sample halves (net %+.0f, expectancy %+.0f/trade); a "
                  "cautious single-step change is permitted, PAUSE is not"
                  % (ev["net_pnl"], ev["net_expectancy"]))
    else:  # ACT_ALLOWED
        if direction > 0:
            recommended = PRIORITISE
        elif direction < 0:
            recommended = (PAUSE_CANDIDATE
                           if ev["net_expectancy"] < 0 and ev["stable"]
                           else DEPRIORITISE)
        else:
            recommended = NORMAL
        reason = ("evidence tier is ROBUST -- stable sign, family-corrected "
                  "interval excludes zero (net %+.0f over %d trades in %d "
                  "regime(s))" % (ev["net_pnl"], ev["sample_size"],
                                  len(ev["regimes_observed"]) or 1))

    confidence = CONFIDENCE_BY_TIER.get(tier, "NONE")
    if caveats and confidence in ("HIGH", "MEDIUM"):
        confidence = "MEDIUM" if confidence == "HIGH" else "LOW"

    return {
        "strategy": ev["strategy"],
        "current_status": current_status,
        "recommended_status": recommended,
        "changed": recommended != current_status,
        "evidence_tier": tier,
        "permission": permission,
        "production_effect": PRODUCTION_EFFECT,
        "criteria": _criteria(ev),
        "sample_size": ev["sample_size"],
        "regime": ev["regime"],
        "regimes_observed": ev["regimes_observed"],
        "by_regime": ev["by_regime"],
        "net_pnl": ev["net_pnl"],
        "net_expectancy": ev["net_expectancy"],
        "win_rate": ev["win_rate"],
        "confidence": confidence,
        "reason": reason,
        "blocking_caveats": caveats,
    }


class RotationCoordinator:
    """Combines per-strategy evidence with the specialist agents' findings.

    The specialists supply GLOBAL caveats (single regime, cost dominance,
    integrity failure); the per-strategy evidence supplies the direction. A
    global FAIL freezes every recommendation, because a book whose integrity
    is in doubt cannot justify moving attention anywhere.
    """

    def __init__(self, agents: Optional[Sequence[ra.ResearchAgent]] = None):
        self.agents = agents

    def run(self, snap: Optional[ra.Snapshot] = None,
            report: Optional[Dict] = None,
            current: Optional[Dict[str, str]] = None,
            as_of: Optional[str] = None) -> Dict:
        snap = snap or ra.load_snapshot()
        if report is None:
            orch = ra.ResearchOrchestrator(self.agents)
            report = orch.run(snap=snap)

        recon = report["reconciliation"]
        gate = report["gate"]

        # Global caveats worth attaching to every strategy recommendation.
        global_caveats: List[str] = []
        for a in report["agents"]:
            for f in a["findings"]:
                if f["code"] in ("SINGLE_REGIME", "PARTIAL_REGIME_COVERAGE",
                                 "COST_DRAG", "COSTS_INVERT_EDGE",
                                 "STALE_EVIDENCE", "RECENT_DETERIORATION"):
                    global_caveats.append("%s/%s" % (a["name"], f["code"]))
        for c in recon["conflicts"]:
            global_caveats.append("conflict:%s" % "+".join(c["between"]))

        frozen = bool(recon["blocked"])
        ev = strategy_evidence(snap.trades, snap.regime_history,
                               baseline_day=snap.baseline_day, as_of=as_of)
        current = current or {}

        recs: List[Dict] = []
        for setup in sorted(ev):
            cur = current.get(setup, DEFAULT_STATUS)
            rec = recommend_for(ev[setup], cur, global_caveats)
            if frozen:
                rec["recommended_status"] = cur
                rec["changed"] = False
                rec["confidence"] = "NONE"
                rec["reason"] = ("research integrity FAILED (%s); all rotation "
                                 "is frozen until it is resolved"
                                 % ", ".join(recon["failed_agents"]))
                rec["blocking_caveats"] = (["integrity:FAIL"]
                                           + rec["blocking_caveats"])
            recs.append(rec)

        recs.sort(key=lambda r: (-STATUS_ORDER[r["recommended_status"]],
                                 -r["net_pnl"]))

        tiers = [r["evidence_tier"] for r in recs]
        best = max(tiers, key=_tier_rank) if tiers else ra.TIER_OBSERVED
        return {
            "run_id": snap.run_id,
            "created_at": snap.created_at,
            "snapshot_id": snap.snapshot_id(),
            "as_of": as_of,
            "frozen": frozen,
            "best_tier": best,
            "permission": TIER_PERMISSION.get(best, ACT_NONE),
            "any_change_recommended": any(r["changed"] for r in recs),
            "production_effect": PRODUCTION_EFFECT,
            "global_caveats": sorted(set(global_caveats)),
            "regime_coverage": report.get("regime_coverage"),
            "gate": {"final_tier": gate["final_tier"],
                     "blocking_reasons": gate["blocking_reasons"],
                     "reaudit_progress": gate["reaudit_progress"]},
            "recommendations": recs,
            "firewall": FIREWALL,
        }


# ═══════════════════════════════════════════════════════════════════════════
# shadow simulator  (fixed mix vs evidence-based rotation, NEW data only)
# ═══════════════════════════════════════════════════════════════════════════
SIM_ASSUMPTIONS = [
    "capital multipliers are assumptions, not measured behaviour: "
    "PRIORITISE 1.25x, NORMAL 1.0x, DEPRIORITISE 0.5x, PAUSE_CANDIDATE 0x",
    "net P&L is scaled linearly by the multiplier; charges scale with it too, "
    "which slightly flatters de-prioritisation because per-order brokerage is "
    "flat in reality",
    "no trades are invented -- PRIORITISE re-weights trades that actually "
    "happened, it does not create new ones",
    "recommendations for day D are computed ONLY from trades before D "
    "(no look-ahead)",
]


def simulate(snap: Optional[ra.Snapshot] = None,
             current: Optional[Dict[str, str]] = None,
             baseline_day: Optional[str] = None) -> Dict:
    """Replay the NEW forward days under fixed-mix vs evidence-based rotation.

    For every new day D the rotation status is recomputed from trades strictly
    BEFORE D, so the simulator can never use a day's own outcome to decide how
    that day should have been weighted.
    """
    snap = snap or ra.load_snapshot()
    baseline = baseline_day or snap.baseline_day
    trades = [t for t in snap.trades if t.get("entry_time")]
    if not baseline:
        return {"error": "no baseline day stamped; cannot isolate NEW data",
                "assumptions": SIM_ASSUMPTIONS, "firewall": FIREWALL}

    new_days = sorted({t["entry_time"][:10] for t in trades
                       if t["entry_time"][:10] > baseline})
    current = current or {}

    fixed_net = 0.0
    rot_net = 0.0
    per_day: List[Dict] = []
    changes: List[Dict] = []

    for day in new_days:
        # evidence available BEFORE this day only
        ev = strategy_evidence(trades, snap.regime_history,
                               baseline_day=baseline, as_of=day)
        day_trades = [t for t in trades if t["entry_time"][:10] == day]

        d_fixed = 0.0
        d_rot = 0.0
        for t in day_trades:
            setup = t.get("setup_type") or "?"
            net = float(t.get("net_pnl") or 0)
            cur = current.get(setup, DEFAULT_STATUS)
            status = cur
            if setup in ev:
                rec = recommend_for(ev[setup], cur)
                status = rec["recommended_status"]
                if rec["changed"]:
                    changes.append({"day": day, "strategy": setup,
                                    "from": cur, "to": status,
                                    "tier": rec["evidence_tier"]})
            w = ROTATION_WEIGHT.get(status, 1.0)
            d_fixed += net
            d_rot += net * w

        fixed_net += d_fixed
        rot_net += d_rot
        per_day.append({"day": day, "trades": len(day_trades),
                        "fixed_net": round(d_fixed, 2),
                        "rotation_net": round(d_rot, 2),
                        "delta": round(d_rot - d_fixed, 2)})

    delta = rot_net - fixed_net
    return {
        "baseline_day": baseline,
        "new_days": len(new_days),
        "new_trades": sum(d["trades"] for d in per_day),
        "fixed_net": round(fixed_net, 2),
        "rotation_net": round(rot_net, 2),
        "delta": round(delta, 2),
        "verdict": ("rotation would have helped" if delta > 0 else
                    "rotation would have hurt" if delta < 0 else
                    "rotation changed nothing"),
        "status_changes": changes,
        "per_day": per_day,
        "assumptions": SIM_ASSUMPTIONS,
        "firewall": FIREWALL,
        "note": ("a difference over %d new day(s) is not evidence that "
                 "rotation works; it is a sanity check on the mechanism"
                 % len(new_days)),
    }


# ── CLI ─────────────────────────────────────────────────────────────────────
def print_rotation(out: Dict) -> None:
    print("=" * 78)
    print(" STRATEGY ROTATION (recommend-only)   run %s" % out["run_id"])
    print("=" * 78)
    # The three concepts are printed apart so SUGGESTIVE cannot be read as
    # "almost proven", and MONITOR_ONLY cannot be read as "already applied".
    print(" EVIDENCE   : %s" % out["best_tier"])
    print(" ACTION     : %s" % out["permission"])
    print(" PRODUCTION : %s" % out.get("production_effect", "NONE"))
    cov = out.get("regime_coverage") or {}
    if cov:
        counts = cov.get("day_counts") or {}
        print(" REGIME     : %d day(s) -- %s"
              % (cov.get("days", 0),
                 "  ".join("%s %d" % (k, counts.get(k, 0))
                           for k in ("BULL", "SIDEWAYS", "BEAR"))))
        if cov.get("regime_limited"):
            print("   !! evidence is REGIME-LIMITED (%s only, %.0f%% of days)"
                  % (cov.get("dominant") or "UNKNOWN", cov.get("dominant_pct") or 0))
    if out["frozen"]:
        print(" !! ROTATION FROZEN -- research integrity failed")
    print("=" * 78)
    hdr = ("%-34s %-13s %-13s %-11s %5s %8s %-8s"
           % ("STRATEGY", "CURRENT", "RECOMMENDED", "TIER", "N", "NET", "CONF"))
    print(hdr)
    print("-" * 78)
    for r in out["recommendations"]:
        print("%-34s %-13s %-13s %-11s %5d %8.0f %-8s"
              % (r["strategy"][:34], r["current_status"],
                 r["recommended_status"], r["evidence_tier"],
                 r["sample_size"], r["net_pnl"], r["confidence"]))
    print("-" * 78)
    for r in out["recommendations"]:
        print(" %s" % r["strategy"])
        print("   Recommendation: %s" % r["recommended_status"]
              + ("" if r["changed"] else "  (no change)"))
        print("   Why:")
        for c in r.get("criteria") or []:
            print("     %s %s" % ("+" if c["met"] else "-", c["label"]))
        print("   Action: NO LIVE CHANGE -- production %s"
              % r.get("production_effect", "NONE"))
    print("-" * 78)
    print(" any change recommended: %s" % out["any_change_recommended"])
    print(" firewall: %s" % out["firewall"])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="recommend-only strategy rotation")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--simulate", action="store_true",
                    help="shadow-compare fixed mix vs rotation on NEW data")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    snap = ra.load_snapshot()
    if a.simulate:
        out = simulate(snap)
        print(json.dumps(out, indent=2) if a.json else "")
        if not a.json:
            print("=" * 70)
            print(" SHADOW ROTATION SIMULATION (new forward data only)")
            print("=" * 70)
            if out.get("error"):
                print(" error: %s" % out["error"])
                return 0
            print(" baseline day : %s" % out["baseline_day"])
            print(" new data     : %d day(s), %d trade(s)"
                  % (out["new_days"], out["new_trades"]))
            print(" fixed mix    : %+.0f" % out["fixed_net"])
            print(" rotation     : %+.0f" % out["rotation_net"])
            print(" delta        : %+.0f  (%s)"
                  % (out["delta"], out["verdict"]))
            print(" status changes: %d" % len(out["status_changes"]))
            print("-" * 70)
            for note in out["assumptions"]:
                print("  assumption: %s" % note)
            print("  %s" % out["note"])
        return 0

    out = RotationCoordinator().run(snap=snap)
    print(json.dumps(out, indent=2) if a.json else "")
    if not a.json:
        print_rotation(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
