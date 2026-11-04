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
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import evidence_quality as eq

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
    confidence: str      # LOW / MEDIUM / HIGH  (sample-size bucket only)
    sample_size: int
    severity: str        # INFO / WARN / CRIT
    source: str = "intraday_paper"
    evidence_tier: str = "OBSERVED"   # OBSERVED/SUGGESTIVE/REPEATED/ROBUST
    # why the tier was held down, if it was (see evidence_quality.py)
    quality_caveats: List[str] = field(default_factory=list)


def _confidence(n: int) -> str:
    if n >= 20:
        return "HIGH"
    if n >= MIN_ACTIONABLE_N:
        return "MEDIUM"
    return "LOW"


# --------------------------------------------------------------------------
# proposal lifecycle (the human decision lane) + evidence tier (auto)
# --------------------------------------------------------------------------
# A proposal advances along this ladder only as a *human* promotes it -- the
# automation only ever writes PROPOSED and refreshes evidence. Every promotion
# or rejection below is an explicit, out-of-band human decision (the firewall).
STATUS_PROPOSED         = "PROPOSED"          # observed; not yet acted on
STATUS_FORWARD_TEST     = "FORWARD_TEST"      # human queued it for paper forward-test
STATUS_REPEATED_SIGNAL  = "REPEATED_SIGNAL"   # holds across out-of-sample splits
STATUS_ROBUST_CANDIDATE = "ROBUST_CANDIDATE"  # survives variation + CI; may consider
STATUS_REJECTED         = "REJECTED"          # ruled out
_LEGACY_STATUSES = {"ACCEPTED", "APPLIED"}    # kept for backward compatibility
VALID_STATUSES = {STATUS_PROPOSED, STATUS_FORWARD_TEST, STATUS_REPEATED_SIGNAL,
                  STATUS_ROBUST_CANDIDATE, STATUS_REJECTED} | _LEGACY_STATUSES

# The evidence tier is DELIBERATELY separate from `status`. It answers "how
# strong is the evidence right now" so a dashboard never renders a 9-day,
# single-window pattern as if it were proven. In-sample analysis can only ever
# reach SUGGESTIVE; REPEATED/ROBUST are earned out-of-sample by forward_test.py.
TIER_OBSERVED   = "OBSERVED"     # seen in one in-sample window
TIER_SUGGESTIVE = "SUGGESTIVE"   # enough n and a direction, but CI still spans 0
TIER_REPEATED   = "REPEATED"     # sign persists across out-of-sample halves
TIER_ROBUST     = "ROBUST"       # sign persists AND bootstrap CI excludes 0
TIER_ORDER = {TIER_OBSERVED: 0, TIER_SUGGESTIVE: 1,
              TIER_REPEATED: 2, TIER_ROBUST: 3}


def _insample_tier(n: int) -> str:
    """Honest tier for a single in-sample window: never above SUGGESTIVE.
    Repeatability/robustness must be earned out-of-sample (forward_test.py)."""
    return TIER_SUGGESTIVE if n >= MIN_ACTIONABLE_N else TIER_OBSERVED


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
    """Read closed intraday paper trades (read-only). Returns [] if absent.

    NOTE on risk fields: `stop_loss` is MUTATED by the trailing ratchet, so it is
    the final stop, not the entry-time risk. Any analyzer computing risk or R
    must use `initial_stop_loss`; using `stop_loss` is circular because winners
    trail into profit and therefore appear to have had a tiny or negative stop.
    """
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        # `initial_stop_loss` was added later, and this reader opens the DB
        # read-only so it cannot run the migration itself. Select it only when
        # it exists: naming it unconditionally would raise OperationalError,
        # which the handler below would turn into "no trades" -- silently
        # blinding the learning engine instead of degrading one field.
        have = {r["name"] for r in conn.execute("PRAGMA table_info(id_positions)")}
        optional = [c for c in ("initial_stop_loss",) if c in have]
        cols = ["symbol", "sector", "setup_type", "ics", "entry_time", "exit_time",
                "exit_reason", "net_pnl", "gross_pnl", "charges_total", "status",
                "entry_price", "target", "stop_loss", "shares"] + optional
        rows = [dict(r) for r in conn.execute(
            "SELECT %s FROM id_positions "
            "WHERE status = 'CLOSED' AND net_pnl IS NOT NULL" % ", ".join(cols))]
        for r in rows:
            r.setdefault("initial_stop_loss", None)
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
# hypothesis predicate registry -- the SINGLE definition of each testable
# counterfactual, shared by the in-sample analyzers here AND the out-of-sample
# accumulator in forward_test.py (which imports these). A predicate maps the
# full closed-trade list to the subset that WOULD have been taken under the
# hypothesis. Keeping them here (Data tier) lets forward_test.py (Analysis
# tier) import downward without duplicating logic that could drift.
# --------------------------------------------------------------------------
MOMENTUM_SWING = "Momentum Swing"
BREAKOUT_WATCH = "Breakout Watch (near resistance)"
INTRADAY_ALERT = "INTRADAY_ALERT"
MIN_REWARD_PCT = float(os.environ.get("LEARN_MIN_REWARD_PCT", "1.5"))
DAILY_CAP = int(os.environ.get("LEARN_DAILY_CAP", "3"))
RAISE_ICS_TO = int(os.environ.get("LEARN_RAISE_ICS_TO", "75"))


def _net(rows: List[Dict]) -> float:
    return sum((r.get("net_pnl") or 0) for r in rows)


def _reward_pct(r: Dict) -> Optional[float]:
    """Target distance as a % of entry, or None if not derivable."""
    try:
        e = float(r.get("entry_price"))
        t = float(r.get("target"))
        if e > 0 and t:
            return abs(t - e) / e * 100.0
    except (TypeError, ValueError):
        pass
    return None


def _keep_not_setup(rows: List[Dict], setup: str) -> List[Dict]:
    return [r for r in rows if (r.get("setup_type") or "") != setup]


def _keep_only_setup(rows: List[Dict], setup: str) -> List[Dict]:
    return [r for r in rows if (r.get("setup_type") or "") == setup]


def _keep_min_reward(rows: List[Dict], thr: float = MIN_REWARD_PCT) -> List[Dict]:
    # trades whose reward is unknown cannot demonstrably qualify -> excluded
    return [r for r in rows if (_reward_pct(r) or 0.0) >= thr]


def _keep_daily_cap(rows: List[Dict], cap: int = DAILY_CAP) -> List[Dict]:
    """Take the first `cap` chronological entries each day (a realistic live
    rule -- you cannot know a day's later trades in advance)."""
    seen: Dict[str, int] = defaultdict(int)
    out: List[Dict] = []
    for r in sorted(rows, key=lambda x: x.get("entry_time") or ""):
        day = (r.get("entry_time") or "")[:10]
        if seen[day] < cap:
            out.append(r)
            seen[day] += 1
    return out


def _keep_ics_ge(rows: List[Dict], thr: int = RAISE_ICS_TO) -> List[Dict]:
    return [r for r in rows if (r.get("ics") or 0) >= thr]


@dataclass
class Hypothesis:
    key: str            # matches the recommendation key it forward-tests
    title: str
    simulable: bool     # can it be evaluated from stored fields?
    favorable_if_positive: bool  # does net-delta>0 SUPPORT the change?
    keep: Optional[object] = None  # callable(rows)->kept subset (or None)
    note: str = ""


def hypotheses() -> List["Hypothesis"]:
    """The canonical set of forward-testable hypotheses (Request B split)."""
    return [
        Hypothesis("intraday.setup.disable.momentum_swing",
                   "H1: remove 'Momentum Swing' entries", True, True,
                   lambda rows: _keep_not_setup(rows, MOMENTUM_SWING)),
        Hypothesis("intraday.setup.disable.breakout_watch_near_resistance",
                   "H2: remove 'Breakout Watch (near resistance)' entries",
                   True, True,
                   lambda rows: _keep_not_setup(rows, BREAKOUT_WATCH)),
        Hypothesis("intraday.hypo.min_reward_1_5",
                   f"H3: require reward >= {MIN_REWARD_PCT:g}%", True, True,
                   lambda rows: _keep_min_reward(rows, MIN_REWARD_PCT)),
        Hypothesis("intraday.hypo.daily_cap",
                   f"H4: cap entries at {DAILY_CAP}/day", True, True,
                   lambda rows: _keep_daily_cap(rows, DAILY_CAP),
                   note="audit: unstable -- flips sign out-of-sample"),
        Hypothesis("intraday.hypo.wider_target",
                   "H5: widen the profit target", False, True, None,
                   note="not simulable from stored fields -- needs price path"),
        Hypothesis("intraday.setup.prioritize.intraday_alert",
                   "prioritise 'INTRADAY_ALERT' only", True, True,
                   lambda rows: _keep_only_setup(rows, INTRADAY_ALERT)),
        Hypothesis("intraday.ics_bucket.75_84",
                   f"guardrail: raising ICS to {RAISE_ICS_TO} (expect worse)",
                   True, False,
                   lambda rows: _keep_ics_ge(rows, RAISE_ICS_TO),
                   note="baseline check -- delta<0 SUPPORTS keeping ICS 70"),
    ]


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
    """Emit a non-actionable CONTEXT note about cost drag. The actual levers
    are the split hypotheses H3/H4/H5 (see analyze_cost_levers) -- we no longer
    emit one giant 'trade less' blob, because the audit showed the levers behave
    very differently (min-move holds out-of-sample; daily-cap flips)."""
    gross = sum((r.get("gross_pnl") or 0) for r in rows)
    charges = sum((r.get("charges_total") or 0) for r in rows)
    n = len(rows)
    if n < MIN_ACTIONABLE_N or charges <= 0:
        return []
    denom = abs(gross) if gross else charges
    frac = charges / denom if denom else 0
    if frac < COST_DRAG_FRACTION:
        return []
    gross_sign = "positive" if gross > 0 else "negative"
    net_driver = "cost-driven" if gross > 0 else "edge-driven"
    return [Recommendation(
        key="intraday.cost_context",
        title="Context: charges are large relative to gross P&L",
        param="(observation only -- not a single actionable change)",
        current=f"charges {charges:,.0f} vs gross {gross:+,.0f} "
                f"({frac*100:.0f}% of gross)",
        suggested="do NOT act on this as one lever; evaluate the split "
                  "hypotheses H3/H4/H5 separately (forward-test them)",
        evidence=f"{n} trades: charges {charges:,.0f}, gross {gross:+,.0f} "
                 f"({gross_sign}) -> net is {net_driver}",
        expected_impact="frames the cost problem; the real levers are H3/H4/H5",
        confidence=_confidence(n), severity="INFO", sample_size=n)]


def analyze_cost_levers(rows: List[Dict], gates: Dict) -> List[Recommendation]:
    """Split the old 'trade less / bigger moves' blob into distinct, separately
    testable hypotheses (H3 min-move, H4 daily-cap, H5 wider-target). Each is
    emitted with honest in-sample-only evidence; robustness is earned later,
    out-of-sample, by forward_test.py -- not asserted here."""
    n = len(rows)
    if n < MIN_ACTIONABLE_N:
        return []
    actual = _net(rows)
    recs: List[Recommendation] = []

    # H3 -- require a minimum reward distance (the audit's only lever that held
    # out-of-sample; still only suggestive).
    kept = _keep_min_reward(rows, MIN_REWARD_PCT)
    d = _net(kept) - actual
    recs.append(Recommendation(
        key="intraday.hypo.min_reward_1_5",
        title=f"H3: require reward target >= {MIN_REWARD_PCT:g}%",
        param="intraday minimum reward-distance filter",
        current="no explicit minimum-reward filter",
        suggested=f"only take entries whose target is >= {MIN_REWARD_PCT:g}% away",
        evidence=f"in-sample keeps {len(kept)}/{n}, net delta {d:+,.0f}",
        expected_impact=f"{d:+,.0f} on this sample -- forward-test before acting",
        confidence=_confidence(len(kept)), severity="INFO", sample_size=len(kept)))

    # H4 -- hard daily trade cap. FLAGGED: the audit showed this flips sign
    # out-of-sample, so it is emitted as a hypothesis to test, not a fix.
    kept = _keep_daily_cap(rows, DAILY_CAP)
    d = _net(kept) - actual
    recs.append(Recommendation(
        key="intraday.hypo.daily_cap",
        title=f"H4: cap entries at {DAILY_CAP}/day",
        param="intraday daily trade cap",
        current=f"up to {gates['MAX_TRADES_PER_DAY']}/day (not enforced in sample)",
        suggested=f"hard-cap new entries at {DAILY_CAP}/day",
        evidence=f"in-sample keeps {len(kept)}/{n}, net delta {d:+,.0f} "
                 f"(UNSTABLE: flips sign out-of-sample)",
        expected_impact=f"{d:+,.0f} in-sample but NOT robust -- forward-test only",
        confidence=_confidence(len(kept)), severity="INFO", sample_size=len(kept)))

    # H5 -- wider target. NOT simulable from stored fields (needs the intraday
    # price path); can only ever be evaluated prospectively.
    recs.append(Recommendation(
        key="intraday.hypo.wider_target",
        title="H5: widen the profit target",
        param=f"intraday target multiple (currently RR={gates['TARGET_RR']})",
        current=f"RR={gates['TARGET_RR']}",
        suggested="test a wider target on new trades only",
        evidence="NOT simulable from stored fields -- needs intraday price "
                 "paths; evaluable only by running it forward",
        expected_impact="unknown -- requires a prospective forward-test",
        confidence="LOW", severity="INFO", sample_size=0))
    return recs


ANALYZERS = [analyze_overall, analyze_setups, analyze_time_of_day,
             analyze_ics_buckets, analyze_costs, analyze_cost_levers]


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
            evidence_tier TEXT DEFAULT 'OBSERVED',
            created_at TEXT, updated_at TEXT)""")
    # migrate older ledgers that predate the evidence_tier column
    cols = {r[1] for r in conn.execute("PRAGMA table_info(recommendations)")}
    if "evidence_tier" not in cols:
        conn.execute("ALTER TABLE recommendations "
                     "ADD COLUMN evidence_tier TEXT DEFAULT 'OBSERVED'")
    conn.commit()
    return conn


def store_recommendations(recs: List[Recommendation],
                          path: str = SHADOW_DB) -> int:
    """Upsert proposals. New keys -> PROPOSED. Existing keys keep their human
    status AND their (possibly forward-test-upgraded) evidence_tier, but get
    refreshed evidence/metrics. Returns rows written.

    The stored tier is deliberately NOT replaced by the in-sample tier, because
    forward_test.py legitimately earns REPEATED/ROBUST out-of-sample and a fresh
    in-sample pass (which caps at SUGGESTIVE) must not undo that. It IS however
    lowered to any ceiling the evidence-quality caveats impose: a ceiling has to
    apply retroactively, otherwise a tier awarded before a flaw was detected
    would outlive the detection of that flaw."""
    conn = _store_connect(path)
    now = _now_iso()
    try:
        for r in recs:
            row = conn.execute(
                "SELECT evidence_tier FROM recommendations WHERE key=?",
                (r.key,)).fetchone()
            existing = row[0] if row and row[0] else None
            tier = (eq.apply_cap(existing, r.quality_caveats)
                    if existing else r.evidence_tier)
            conn.execute("""
                INSERT INTO recommendations
                    (key, title, param, current, suggested, evidence,
                     expected_impact, confidence, sample_size, severity,
                     status, source, evidence_tier, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?, 'PROPOSED', ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    title=excluded.title, param=excluded.param,
                    current=excluded.current, suggested=excluded.suggested,
                    evidence=excluded.evidence,
                    expected_impact=excluded.expected_impact,
                    confidence=excluded.confidence,
                    sample_size=excluded.sample_size,
                    severity=excluded.severity, source=excluded.source,
                    evidence_tier=excluded.evidence_tier,
                    updated_at=excluded.updated_at
            """, (r.key, r.title, r.param, r.current, r.suggested, r.evidence,
                  r.expected_impact, r.confidence, r.sample_size, r.severity,
                  r.source, tier, now, now))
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
    """Human decision hook: record a promotion/rejection along the lifecycle
    (PROPOSED -> FORWARD_TEST -> REPEATED_SIGNAL -> ROBUST_CANDIDATE, or
    REJECTED). Not called by any automation -- this is the explicit, out-of-band
    human/Claude decision lane that the firewall requires."""
    if status not in VALID_STATUSES:
        raise ValueError(
            f"invalid status {status!r}; expected one of "
            f"{sorted(VALID_STATUSES)}")
    conn = _store_connect(path)
    try:
        cur = conn.execute(
            "UPDATE recommendations SET status=?, updated_at=? WHERE key=?",
            (status, _now_iso(), key))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# convenient, self-documenting aliases for the human decision lane
def promote(key: str, status: str, path: str = SHADOW_DB) -> bool:
    return set_status(key, status, path)


def reject(key: str, path: str = SHADOW_DB) -> bool:
    return set_status(key, STATUS_REJECTED, path)


def set_evidence_tier(key: str, tier: str, path: str = SHADOW_DB) -> bool:
    """Auto lane: forward_test.py upgrades a proposal's evidence tier as data
    accumulates out-of-sample. Separate from `status` (the human lane) so a
    dashboard never shows a small-sample pattern as stronger than it is."""
    if tier not in TIER_ORDER:
        raise ValueError(
            f"invalid tier {tier!r}; expected one of {sorted(TIER_ORDER)}")
    conn = _store_connect(path)
    try:
        cur = conn.execute(
            "UPDATE recommendations SET evidence_tier=?, updated_at=? "
            "WHERE key=?", (tier, _now_iso(), key))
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
    caveats: List[str] = []
    quality: Dict[str, object] = {}
    ep = eq.assess_epochs(rows)
    quality["epochs"] = ep["counts"]

    # If the book straddles a production-config change, decide per hypothesis
    # whether the effect REPRODUCED across epochs or CONTRADICTED itself. Pooling
    # blindly is confounded and discarding the older epoch throws away real data;
    # checking each epoch separately is the honest third option.
    epoch_caveat_by_key: Dict[str, List[str]] = {}
    if ep["spans_break"]:
        buckets = eq.split_by_epoch(rows)
        for h in hypotheses():
            if not h.simulable or h.keep is None:
                continue
            by_epoch = {}
            for name, rs in buckets.items():
                d = _net(h.keep(rs)) - _net(rs)
                by_epoch[name] = d if h.favorable_if_positive else -d
            cons = eq.epoch_consistency(by_epoch)
            if cons["inconsistent"]:
                epoch_caveat_by_key[h.key] = [eq.CAVEAT_EPOCH_INCONSISTENT]
            elif cons["replicated"]:
                epoch_caveat_by_key[h.key] = []      # replicated -> no cap
            else:
                epoch_caveat_by_key[h.key] = [eq.CAVEAT_EPOCH_BREAK]
            # the freed-slot objection, bounded rather than assumed fatal
            cf = eq.assess_counterfactual(rows, h.keep(rows),
                                          epochs=eq.KNOWN_EPOCHS)
            epoch_caveat_by_key[h.key].extend(
                c for c in cf["caveats"] if c == eq.CAVEAT_CAPACITY_BOUND)
        # anything without a registered hypothesis was pooled unchecked
        caveats.append(eq.CAVEAT_EPOCH_BREAK)

    # the ICS sweep is only meaningful if ICS actually varies
    ics = eq.assess_threshold_sweep(rows, "ics", [70, 75, 80, 85])
    if ics["caveats"]:
        quality["ics_variation"] = ics["variation"]
        quality["ics_partitions"] = ics["partitions"]

    for analyze in ANALYZERS:
        for rec in analyze(rows, gates):
            if rec.key in seen:
                continue
            seen.add(rec.key)
            # honest in-sample tier: never above SUGGESTIVE (repeatability and
            # robustness are earned out-of-sample by forward_test.py)
            tier = _insample_tier(rec.sample_size)
            # a hypothesis-backed key uses its own cross-epoch verdict; anything
            # else falls back to the unchecked-pooling caveat
            rec_caveats = list(epoch_caveat_by_key.get(rec.key, caveats))
            # a sweep over a variable that barely moves cannot support even a
            # SUGGESTIVE claim, so ICS proposals carry that caveat too
            if "ics" in rec.key.lower():
                rec_caveats.extend(ics["caveats"])
            rec.evidence_tier = eq.apply_cap(tier, rec_caveats)
            rec.quality_caveats = sorted(set(rec_caveats))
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
              f"({r.confidence}, n={r.sample_size}, tier={r.evidence_tier})")
        print(f"    change   : {r.param}")
        print(f"    current  : {r.current}")
        print(f"    suggested: {r.suggested}")
        print(f"    evidence : {r.evidence}")
        print(f"    impact   : {r.expected_impact}")
        for note in eq.explain(getattr(r, "quality_caveats", []) or []):
            print(f"    CAVEAT   : {note}")
        print()
    print("Evidence tier is auto (OBSERVED<SUGGESTIVE<REPEATED<ROBUST); "
          "in-sample maxes out at SUGGESTIVE.")
    print("To promote/reject, a human/Claude decides explicitly, e.g. "
          "learning_engine.py --promote <key> FORWARD_TEST  |  --reject <key>")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Shadow-mode self-learning engine")
    ap.add_argument("--list", action="store_true",
                    help="show open (PROPOSED) proposals from the ledger")
    ap.add_argument("--all", action="store_true",
                    help="with --list, show every proposal regardless of status")
    ap.add_argument("--no-store", action="store_true",
                    help="analyse and print but write nothing")
    ap.add_argument("--json", action="store_true",
                    help="machine-readable JSON output")
    ap.add_argument("--promote", nargs=2, metavar=("KEY", "STATUS"),
                    help="record a human promotion along the lifecycle "
                         "(PROPOSED/FORWARD_TEST/REPEATED_SIGNAL/"
                         "ROBUST_CANDIDATE/REJECTED)")
    ap.add_argument("--reject", metavar="KEY",
                    help="shortcut to mark a proposal REJECTED")
    args = ap.parse_args(argv)

    if args.promote:
        key, status = args.promote
        try:
            ok = set_status(key, status)
        except ValueError as e:
            print(f"error: {e}")
            return 2
        print(f"{'updated' if ok else 'no such key'}: {key} -> {status}")
        return 0 if ok else 1

    if args.reject:
        ok = set_status(args.reject, STATUS_REJECTED)
        print(f"{'updated' if ok else 'no such key'}: {args.reject} -> "
              f"{STATUS_REJECTED}")
        return 0 if ok else 1

    if args.list:
        open_recs = list_recommendations(None if args.all else "PROPOSED")
        if args.json:
            print(json.dumps(open_recs, indent=2))
        elif not open_recs:
            print("No matching proposals in the ledger.")
        else:
            label = "proposal(s)" if args.all else "open proposal(s)"
            print(f"{len(open_recs)} {label}:")
            for r in open_recs:
                print(f"  [{r['severity']}] {r['title']}  "
                      f"({r['confidence']}, n={r['sample_size']}, "
                      f"tier={r.get('evidence_tier', 'OBSERVED')}, "
                      f"status={r.get('status', 'PROPOSED')})  key={r['key']}")
        return 0

    recs = generate(persist=not args.no_store)
    if args.json:
        print(json.dumps([asdict(r) for r in recs], indent=2))
    else:
        _print(recs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
