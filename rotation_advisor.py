#!/usr/bin/env python3
"""
rotation_advisor.py — Portfolio Rotation Advisor (Phase R1)

Advisory only — no automatic exits or entries.
Analyses open positions against incoming opportunities and produces
scored rotation recommendations with plain-language explanations.

Design philosophy:
  "Weakest" is not simply the lowest score.
  A position held 1 day showing +8% toward T1 should NOT be rotated out
  for a marginally better new setup. Context matters.

Rotation gates (all 4 must trigger for a 'Strong Rotate'):
  1. Quality Gate  — new score ≥ existing score + SCORE_GAP_MIN
  2. Confidence    — new confidence > existing confidence + CONF_GAP_MIN
  3. Weakness      — existing position has weakened (low rem R:R, near stop,
                     score decline, negative P&L past the grace period)
  4. Time          — position held ≥ TIME_GATE_DAYS (avoid churning new entries)

Rotation Score bands:
  92–100 → Strong Rotate
  75–91  → Consider Rotate
  50–74  → Monitor
  <50    → Keep Existing

Usage:
  python3 rotation_advisor.py             # check all open paper positions
  python3 rotation_advisor.py --symbol GANESHBE   # check specific position

Imported by: dashboard.py (Paper Trading tab)
"""

import sys
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

# ── Configuration ──────────────────────────────────────────────
SCORE_GAP_MIN    = 10    # new score must exceed existing by at least this
CONF_GAP_MIN     = 5     # new confidence must exceed by at least this (pct pts)
TIME_GATE_DAYS   = 2     # don't rotate positions younger than this
SCORE_DROP_ALERT = 8     # existing position score drop that signals weakness
REM_RR_WEAK      = 0.8   # remaining R:R below this = position running out of room
NEAR_STOP_PCT    = 3.0   # % from stop = "near stop" weakness signal


# ── Rotation Score label ──────────────────────────────────────

def rotation_label(rotation_score: int) -> str:
    if rotation_score >= 92:
        return "Strong Rotate"
    if rotation_score >= 75:
        return "Consider Rotate"
    if rotation_score >= 50:
        return "Monitor"
    return "Keep Existing"


def rotation_color(rotation_score: int) -> str:
    """CSS variable name for the rotation score band."""
    if rotation_score >= 92:
        return "var(--red)"
    if rotation_score >= 75:
        return "var(--amber)"
    if rotation_score >= 50:
        return "var(--blue, #3B82F6)"
    return "var(--green)"


# ── Position weakness analysis ────────────────────────────────

def _days_held(entry_date_str: str) -> int:
    """Return calendar days since entry."""
    try:
        ed = datetime.strptime(entry_date_str, "%Y-%m-%d").date()
        return (date.today() - ed).days
    except (ValueError, TypeError):
        return 0


def _remaining_rr(pos: Dict) -> Optional[float]:
    """
    How much R:R is left between current price and T1?
    Returns None if data is missing.
    """
    try:
        price  = float(pos.get("last_price") or pos["entry_price"])
        stop   = float(pos["stop_loss"])
        t1     = float(pos["target_1"])
        risk   = price - stop
        reward = t1 - price
        if risk <= 0:
            return None
        return round(reward / risk, 2)
    except (KeyError, TypeError, ZeroDivisionError):
        return None


def _pct_from_stop(pos: Dict) -> Optional[float]:
    """% distance between current price and stop loss."""
    try:
        price = float(pos.get("last_price") or pos["entry_price"])
        stop  = float(pos["stop_loss"])
        return round((price - stop) / price * 100, 2)
    except (KeyError, TypeError):
        return None


def _current_score(symbol: str) -> Optional[int]:
    """
    Fetch current screener score from snapshot (no download).
    Returns None if snapshot is stale or missing.
    """
    try:
        import snapshot as _snap
        snap = _snap.get_latest(symbol)
        if not snap:
            return None
        _, is_stale = _snap.snapshot_freshness(snap.get("scan_time", ""))
        if is_stale:
            return None
        return snap.get("score")
    except Exception:
        return None


def _analyse_weakness(pos: Dict) -> Tuple[int, List[str]]:
    """
    Score how weak the existing position is (0–40).
    Returns (weakness_score, reasons_list).

    High weakness score → rotation is more justified.
    """
    score = 0
    reasons = []

    days = _days_held(pos.get("entry_date", ""))
    pnl_pct = float(pos.get("unrealised_pct") or 0)
    rem_rr  = _remaining_rr(pos)
    stop_pct = _pct_from_stop(pos)
    entry_score = int(pos.get("score") or 0)
    current_sc  = _current_score(pos["symbol"])

    # Time gate — very young positions get a protection bonus
    if days < TIME_GATE_DAYS:
        reasons.append(f"⏱ Only {days}d old — time gate protects this position")
        return 0, reasons   # short-circuit: no rotation regardless of other signals

    # P&L weakness
    if pnl_pct < -2.0:
        score += 15
        reasons.append(f"📉 Down {pnl_pct:.1f}% — negative P&L")
    elif pnl_pct < 0:
        score += 8
        reasons.append(f"📉 Slightly negative ({pnl_pct:.1f}%)")
    elif pnl_pct > 8:
        score -= 10   # strong gain = don't touch
        reasons.append(f"📈 Up {pnl_pct:.1f}% — running well, leave it")

    # Remaining R:R
    if rem_rr is not None:
        if rem_rr < REM_RR_WEAK:
            score += 15
            reasons.append(f"🎯 Remaining R:R {rem_rr:.1f} — most reward already captured")
        elif rem_rr < 1.2:
            score += 8
            reasons.append(f"🎯 Remaining R:R {rem_rr:.1f} — limited upside left")
        elif rem_rr > 2.5:
            score -= 8
            reasons.append(f"🎯 Remaining R:R {rem_rr:.1f} — strong upside still available")

    # Near stop
    if stop_pct is not None and stop_pct < NEAR_STOP_PCT:
        score += 12
        reasons.append(f"🛑 Only {stop_pct:.1f}% above stop — at risk")

    # Score deterioration (snapshot vs entry score)
    if current_sc is not None and entry_score > 0:
        drop = entry_score - current_sc
        if drop >= SCORE_DROP_ALERT:
            score += 12
            reasons.append(f"📊 Score dropped {drop}pts since entry ({entry_score} → {current_sc})")
        elif drop > 0:
            score += 4
            reasons.append(f"📊 Score slipped {drop}pts ({entry_score} → {current_sc})")
        elif current_sc > entry_score:
            score -= 5
            reasons.append(f"📊 Score improved since entry ({entry_score} → {current_sc})")

    # T1 already hit — position running on house money
    if pos.get("t1_hit"):
        score -= 10
        reasons.append("✅ T1 already hit — trailing on house money, let it run")

    return max(0, min(score, 40)), reasons


# ── Core comparison ────────────────────────────────────────────

def compare_position_vs_opportunity(
    pos: Dict,
    opp: Dict,
) -> Dict:
    """
    Compare a single open position against a single incoming opportunity.

    Returns:
        rotation_score   : int 0–100
        label            : 'Strong Rotate' | 'Consider Rotate' | 'Monitor' | 'Keep Existing'
        gates            : dict of gate results (quality, confidence, weakness, time)
        reasons_for      : list[str] — reasons to rotate
        reasons_against  : list[str] — reasons to keep
        summary          : one-line plain-English verdict
    """
    reasons_for:     List[str] = []
    reasons_against: List[str] = []
    gate_results:    Dict      = {}

    pos_sym   = pos["symbol"]
    opp_sym   = opp.get("symbol", "?")
    pos_score = int(pos.get("score") or 0)
    opp_score = int(opp.get("score") or 0)
    pos_conf  = int(pos.get("confidence") or 0)
    opp_conf  = int(opp.get("confidence_pct") or opp.get("confidence") or 0)
    days      = _days_held(pos.get("entry_date", ""))

    # ── Gate 1: Time ────────────────────────────────────────────
    if days < TIME_GATE_DAYS:
        gate_results["time"] = False
        reasons_against.append(f"⏱ {pos_sym} only {days}d old — never rotate inside {TIME_GATE_DAYS}d")
        return {
            "rotation_score":  0,
            "label":           "Keep Existing",
            "gates":           gate_results,
            "reasons_for":     [],
            "reasons_against": reasons_against,
            "summary":         f"Keep {pos_sym} — too new to evaluate ({days}d old, gate: {TIME_GATE_DAYS}d min)",
        }
    gate_results["time"] = True

    # ── Gate 2: Quality ─────────────────────────────────────────
    score_gap = opp_score - pos_score
    if score_gap >= SCORE_GAP_MIN:
        gate_results["quality"] = True
        reasons_for.append(f"📈 {opp_sym} score {opp_score} vs {pos_sym} {pos_score} (+{score_gap}pts)")
    else:
        gate_results["quality"] = False
        if score_gap > 0:
            reasons_against.append(f"📊 Score gap only {score_gap}pts — not meaningfully better")
        else:
            reasons_against.append(f"📊 {opp_sym} ({opp_score}) not better than {pos_sym} ({pos_score})")

    # ── Gate 3: Confidence ──────────────────────────────────────
    conf_gap = opp_conf - pos_conf
    if conf_gap >= CONF_GAP_MIN:
        gate_results["confidence"] = True
        reasons_for.append(f"💪 Confidence {opp_conf}% vs {pos_conf}% (+{conf_gap}pts)")
    else:
        gate_results["confidence"] = False
        if conf_gap > 0:
            reasons_against.append(f"💪 Confidence only {conf_gap}pts higher — marginal edge")
        else:
            reasons_against.append(f"💪 Confidence not higher ({opp_conf}% vs {pos_conf}%)")

    # ── Gate 4: Weakness ────────────────────────────────────────
    weakness_score, weakness_reasons = _analyse_weakness(pos)
    if weakness_score >= 10:
        gate_results["weakness"] = True
        reasons_for.extend(weakness_reasons)
    else:
        gate_results["weakness"] = False
        reasons_against.extend(weakness_reasons)

    # ── Compute rotation score ───────────────────────────────────
    # Base: quality gap × 3 (capped at 30), conf gap × 2 (capped at 20),
    #       weakness component (0–40), gates bonus (+10 if all 4 pass)
    quality_pts   = min(score_gap * 3, 30) if score_gap > 0 else 0
    conf_pts      = min(conf_gap * 2, 20)  if conf_gap  > 0 else 0
    gates_all     = all(gate_results.values())
    bonus         = 10 if gates_all else 0

    rotation_score = int(quality_pts + conf_pts + weakness_score + bonus)
    rotation_score = max(0, min(rotation_score, 100))

    label = rotation_label(rotation_score)

    # R:R comparison
    opp_rr   = float(opp.get("rr_ratio") or 0)
    pos_rr   = _remaining_rr(pos) or 0.0
    if opp_rr > pos_rr + 0.5:
        reasons_for.append(f"📐 New R:R {opp_rr:.1f}:1 vs remaining {pos_rr:.1f}:1 in {pos_sym}")
    elif pos_rr > opp_rr:
        reasons_against.append(f"📐 {pos_sym} still has better remaining R:R ({pos_rr:.1f}:1 vs {opp_rr:.1f}:1)")

    # ── Summary line ─────────────────────────────────────────────
    gates_passed = sum(gate_results.values())
    if label == "Strong Rotate":
        summary = (f"All {gates_passed}/4 gates pass — consider exiting {pos_sym} "
                   f"to enter {opp_sym} (score {rotation_score}/100)")
    elif label == "Consider Rotate":
        summary = (f"{gates_passed}/4 gates pass — {opp_sym} is meaningfully better "
                   f"but review {pos_sym} carefully before deciding")
    elif label == "Monitor":
        summary = (f"{gates_passed}/4 gates pass — watch {opp_sym}; don't rotate yet "
                   f"unless {pos_sym} deteriorates further")
    else:
        summary = (f"Keep {pos_sym} — {opp_sym} is not sufficiently better "
                   f"({gates_passed}/4 gates, score {rotation_score}/100)")

    return {
        "existing_symbol":  pos_sym,
        "new_symbol":       opp_sym,
        "rotation_score":   rotation_score,
        "label":            label,
        "gates":            gate_results,
        "reasons_for":      reasons_for,
        "reasons_against":  reasons_against,
        "summary":          summary,
        "pos_score":        pos_score,
        "opp_score":        opp_score,
        "pos_conf":         pos_conf,
        "opp_conf":         opp_conf,
        "days_held":        days,
        "weakness_score":   weakness_score,
        "opp_rr":           opp_rr,
        "rem_rr":           _remaining_rr(pos),
    }


# ── Full portfolio ranking ─────────────────────────────────────

def rank_portfolio(positions: List[Dict]) -> List[Dict]:
    """
    Rank all open positions by rotation priority (most rotatable first).

    Returns list of dicts with weakness_score, days_held, remaining_rr,
    pct_from_stop, current_score, and a plain-language status line.
    """
    ranked = []
    for pos in positions:
        days         = _days_held(pos.get("entry_date", ""))
        weakness, _  = _analyse_weakness(pos)
        rem_rr       = _remaining_rr(pos)
        stop_pct     = _pct_from_stop(pos)
        curr_sc      = _current_score(pos["symbol"])
        pnl_pct      = float(pos.get("unrealised_pct") or 0)

        # Status summary
        parts = []
        if days < TIME_GATE_DAYS:
            parts.append(f"⏱ New ({days}d) — protected")
        elif weakness >= 25:
            parts.append("🔴 Weak")
        elif weakness >= 12:
            parts.append("🟡 Softening")
        else:
            parts.append("🟢 Healthy")

        if pnl_pct >= 0:
            parts.append(f"+{pnl_pct:.1f}%")
        else:
            parts.append(f"{pnl_pct:.1f}%")

        if rem_rr is not None:
            parts.append(f"Rem R:R {rem_rr:.1f}:1")

        if curr_sc and curr_sc != pos.get("score"):
            arrow = "↑" if curr_sc > (pos.get("score") or 0) else "↓"
            parts.append(f"Score {pos.get('score')}→{curr_sc}{arrow}")

        ranked.append({
            "symbol":        pos["symbol"],
            "entry_score":   pos.get("score"),
            "current_score": curr_sc,
            "entry_conf":    pos.get("confidence"),
            "days_held":     days,
            "pnl_pct":       round(pnl_pct, 2),
            "weakness_score": weakness,
            "remaining_rr":  rem_rr,
            "pct_from_stop": stop_pct,
            "t1_hit":        bool(pos.get("t1_hit")),
            "status":        "  ·  ".join(parts),
        })

    ranked.sort(key=lambda x: x["weakness_score"], reverse=True)
    return ranked


def get_rotation_recommendations(
    positions: List[Dict],
    opportunities: List[Dict],
    top_n: int = 5,
) -> List[Dict]:
    """
    Main entry point.

    For each incoming opportunity, find the best rotation candidate
    (most-justified existing position to exit). Returns top N recommendations
    sorted by rotation_score descending.

    Args:
        positions:     open paper positions (from paper_engine.get_open_positions)
        opportunities: scored opportunities (from get_top_opportunities_from_snapshot)
        top_n:         max recommendations to return

    Returns:
        list of comparison dicts (from compare_position_vs_opportunity),
        filtered to rotation_score ≥ 50, sorted descending.
    """
    if not positions or not opportunities:
        return []

    # Symbols already held — don't recommend entering duplicates
    held_symbols = {p["symbol"].upper() for p in positions}

    all_comparisons = []
    for opp in opportunities:
        opp_sym = (opp.get("symbol") or "").upper()
        if opp_sym in held_symbols:
            continue                   # already holding this
        opp_score = int(opp.get("score") or 0)
        opp_conf  = int(opp.get("confidence_pct") or opp.get("confidence") or 0)

        # For each opportunity, find the weakest existing position it could replace
        best_match: Optional[Dict] = None
        best_rot_score = -1

        for pos in positions:
            result = compare_position_vs_opportunity(pos, opp)
            if result["rotation_score"] > best_rot_score:
                best_rot_score = result["rotation_score"]
                best_match     = result

        if best_match and best_match["rotation_score"] >= 50:
            all_comparisons.append(best_match)

    all_comparisons.sort(key=lambda x: x["rotation_score"], reverse=True)
    return all_comparisons[:top_n]


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def _print_report(recommendations: List[Dict], ranked: List[Dict]) -> None:
    W = 68
    print(f"\n{'═' * W}")
    print(f"  ROTATION ADVISOR  —  Portfolio Ranking + Recommendations")
    print(f"{'═' * W}\n")

    print("  Portfolio Ranking (most rotatable first)\n")
    for i, r in enumerate(ranked, 1):
        t1_str = " ✅T1" if r["t1_hit"] else ""
        print(f"  {i}. {r['symbol']:<12}  {r['status']}{t1_str}")
    print()

    if not recommendations:
        print("  No rotation candidates today — all incoming opportunities")
        print("  are not sufficiently better than existing positions.\n")
        print(f"{'═' * W}\n")
        return

    print(f"  {'─' * (W - 2)}")
    print(f"  Rotation Recommendations\n")

    for rec in recommendations:
        label = rec["label"]
        score = rec["rotation_score"]
        icon  = "🔴" if label == "Strong Rotate" else ("🟡" if label == "Consider Rotate" else "🔵")

        print(f"  {icon}  [{score}/100]  {label}")
        print(f"     Exit: {rec['existing_symbol']} (score {rec['pos_score']}, "
              f"conf {rec['pos_conf']}%, {rec['days_held']}d held)")
        print(f"     Enter: {rec['new_symbol']} (score {rec['opp_score']}, "
              f"conf {rec['opp_conf']}%, R:R {rec['opp_rr']:.1f}:1)")
        print(f"     Summary: {rec['summary']}")
        if rec["reasons_for"]:
            print(f"     For:   " + " | ".join(rec["reasons_for"][:2]))
        if rec["reasons_against"]:
            print(f"     Against: " + " | ".join(rec["reasons_against"][:2]))
        print()

    print(f"{'═' * W}")
    print("  ⚠️  Advisory only — no trades have been placed.\n")


def main():
    import argparse
    p = argparse.ArgumentParser(
        description="Portfolio Rotation Advisor — advisory only, no execution"
    )
    p.add_argument("--symbol", type=str, default=None,
                   help="Check rotation for a specific open position")
    p.add_argument("--top", type=int, default=5,
                   help="Max recommendations to show (default: 5)")
    args = p.parse_args()

    from paper_engine import get_open_positions
    from opportunity_finder import get_top_opportunities_from_snapshot

    positions = get_open_positions()
    if not positions:
        print("No open paper positions.")
        return

    if args.symbol:
        positions = [p for p in positions if p["symbol"].upper() == args.symbol.upper()]
        if not positions:
            print(f"No open position for {args.symbol.upper()}")
            return

    print("Loading opportunities from snapshot...", end=" ", flush=True)
    opportunities = get_top_opportunities_from_snapshot()
    print(f"{len(opportunities)} loaded")

    ranked = rank_portfolio(positions)
    recs   = get_rotation_recommendations(positions, opportunities, top_n=args.top)
    _print_report(recs, ranked)


if __name__ == "__main__":
    main()
