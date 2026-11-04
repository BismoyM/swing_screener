#!/usr/bin/env python3
"""apply_engine.py -- loop 5 of the self-improving engine: the ACT lane.

WHY THIS EXISTS
---------------
The self-learning stack was already complete except for one step:

    loop 1  backup_engine     durable self-backup
    loop 2  self_healing      keep the servers alive
    loop 3  learning_engine   learn from realised outcomes  -> PROPOSES
            forward_test      accumulate out-of-sample evidence -> TIERS it
    loop 4  self_engine       coordinate + report
    loop 5  apply_engine      ACT on what the evidence supports   <-- this file

Loop 3 has been emitting correct, evidence-backed proposals for weeks -- "stop
taking Breakout Watch", "the ICS 75-84 band is negative", "avoid the 11:00 hour"
-- and every one sat unread in ~/learning_shadow.db, because acting required a
human to notice, decide, and hand-edit a constant. That is the reason the same
findings kept being re-derived by hand.

THE EVIDENCE BAR IS DELIBERATELY ASYMMETRIC
-------------------------------------------
The naive design gates every automated change on the top evidence tier (ROBUST:
out-of-sample sign persistence AND a bootstrap CI excluding zero). With roughly a
month of trades nothing is ROBUST yet, so such a system would apply nothing,
forever, and the human would still be hand-editing constants.

The resolution is that the COST of being wrong is not symmetric:

    DE-RISKING  (drop a losing setup, block an hour, narrow a gate, cut the cap)
        A false positive costs a small amount of FORGONE OPPORTUNITY.
    EXPANSIONARY (widen a gate, raise the cap, increase size, loosen a stop)
        A false positive costs REAL MONEY, and compounds.

So the bar is set accordingly: de-risking may act on SUGGESTIVE evidence provided
it also survives an explicit both-halves consistency check; expansion requires the
full ROBUST tier. This lets the system act usefully now without ever letting weak
evidence increase risk.

FIREWALL / SAFETY PROPERTIES
----------------------------
* Never edits source. All changes are keys in ~/intraday_overrides.json, each
  hard-bounded by intraday_overrides.NUMERIC_BOUNDS. Deleting that file restores
  the human-authored baseline exactly.
* Never overrides a human. A proposal a human marked REJECTED is never applied.
  The `status` column remains the human lane; this module never writes it.
* Intraday paper book ONLY. It cannot touch the swing/production strategy
  (VIVEK, OUR, ICS scoring, Conviction V2) -- those parameters are not in the
  override whitelist, so they are unreachable by construction.
* Fail closed. A proposal key it does not explicitly recognise is reported, not
  guessed at.
* One change per run, plus a per-parameter cooldown, so cause and effect stay
  attributable and the system cannot thrash.
* Auto-rollback. Every change is measured against its own pre-change baseline
  and reverted if the book gets worse.
* Kill switch: BRAIN_AUTOPILOT=0 makes the whole module report-only.

Usage
-----
    python3 apply_engine.py                 # plan + apply (respects guardrails)
    python3 apply_engine.py --dry-run       # plan only, change nothing
    python3 apply_engine.py --status        # what is active and why
    python3 apply_engine.py --revert PARAM  # manual revert
    python3 apply_engine.py --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import intraday_overrides as overrides

STATE_PATH = os.path.expanduser("~/apply_engine_state.json")
SHADOW_DB = os.path.expanduser("~/learning_shadow.db")

# ── Guardrails ──────────────────────────────────────────────────────────────
TIER_ORDER = {"OBSERVED": 0, "SUGGESTIVE": 1, "REPEATED": 2, "ROBUST": 3}

MIN_TIER_DERISK = "SUGGESTIVE"   # de-risking may act on suggestive evidence...
MIN_N_DERISK = 30                # ...if the sample is at least this large...
                                 # ...and it loses in BOTH halves (checked below).
MIN_TIER_EXPAND = "ROBUST"       # expansion demands out-of-sample + CI
MIN_N_EXPAND = 50

# RESTORE is a third, deliberately distinct lane.
#
# Undoing an exclusion that loop 5 itself created is NOT the same risk as
# expanding beyond what a human configured. Its ceiling is the human-authored
# source default: a restore can only ever walk back an automated change, never
# go past it. Requiring ROBUST here would be incoherent, because an excluded
# setup takes no trades and therefore can never earn a live-evidence tier --
# that is precisely the ratchet this lane exists to break. Restores are judged
# on SHADOW evidence (shadow_book.py): the same both-halves stability bar as
# de-risking, applied symmetrically, on deliberately pessimistic fills.
MIN_N_RESTORE = 20
TIER_SHADOW = "SHADOW"

MAX_CHANGES_PER_RUN = 1          # keep cause and effect attributable
COOLDOWN_DAYS = 7                # per-parameter, so it cannot thrash

ROLLBACK_MIN_TRADES = 20         # don't judge a change on noise
ROLLBACK_MARGIN = 50.0           # revert if avg net/trade is worse by > this (₹)

NEVER_AUTO_APPLY = {
    # Pausing or rescoping the entire book is a strategy decision, not a tunable.
    "intraday.overall_ev",
    # Pure observations with no single actionable parameter.
    "intraday.cost_context",
    "intraday.cost_drag",
}

HUMAN_FINAL_STATUSES = {"REJECTED"}   # a human said no -> automation obeys

ACTION_DERISK = "DERISK"
ACTION_EXPAND = "EXPAND"
ACTION_RESTORE = "RESTORE"


@dataclass
class Action:
    key: str
    kind: str
    param: str
    new_value: Any
    reason: str
    tier: str
    sample_size: int
    checks: Dict[str, Any] = field(default_factory=dict)
    blocked_by: List[str] = field(default_factory=list)

    @property
    def eligible(self) -> bool:
        return not self.blocked_by

    def to_dict(self) -> Dict[str, Any]:
        value = sorted(self.new_value) if isinstance(self.new_value, (set, frozenset)) \
            else self.new_value
        return {"key": self.key, "kind": self.kind, "param": self.param,
                "new_value": value, "reason": self.reason, "tier": self.tier,
                "sample_size": self.sample_size, "checks": self.checks,
                "blocked_by": self.blocked_by, "eligible": self.eligible}


# ── State ───────────────────────────────────────────────────────────────────

def _load_state(path: Optional[str] = None) -> Dict[str, Any]:
    path = path or STATE_PATH
    if not os.path.exists(path):
        return {"changes": {}, "history": []}
    try:
        with open(path, "r") as fh:
            blob = json.load(fh)
        if isinstance(blob, dict):
            blob.setdefault("changes", {})
            blob.setdefault("history", [])
            return blob
    except (ValueError, OSError):
        pass
    return {"changes": {}, "history": []}


def _save_state(state: Dict[str, Any], path: Optional[str] = None) -> None:
    path = path or STATE_PATH
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as fh:
            json.dump(state, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except OSError:
        pass


# ── Data ────────────────────────────────────────────────────────────────────

def load_trades() -> List[Dict[str, Any]]:
    """Closed intraday trades, read-only, via loop 3's reader (single source)."""
    try:
        import learning_engine
        return learning_engine.load_closed_trades()
    except Exception:
        return []


def load_proposals(path: Optional[str] = None) -> List[Dict[str, Any]]:
    path = path or SHADOW_DB
    rows: List[Dict[str, Any]] = []
    if os.path.exists(path):
        try:
            conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM recommendations")]
            conn.close()
        except sqlite3.Error:
            rows = []
    # Restore proposals come from the counterfactual book, not the live one:
    # an excluded setup takes no trades, so the live ledger structurally cannot
    # produce evidence to reverse its own exclusion.
    try:
        import shadow_book
        rows.extend(shadow_book.propose(min_n=MIN_N_RESTORE))
    except Exception:
        pass
    return rows


def _entry_dt(row: Dict[str, Any]) -> Optional[datetime]:
    raw = row.get("entry_time")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None


def _sorted_trades(trades: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    dated = [(d, t) for t in trades for d in [_entry_dt(t)] if d is not None]
    return [t for _, t in sorted(dated, key=lambda p: p[0])]


def split_halves(trades: Sequence[Dict[str, Any]]) -> Tuple[List[Dict], List[Dict]]:
    """Chronological halves. The stability check that makes SUGGESTIVE actionable."""
    ordered = _sorted_trades(trades)
    mid = len(ordered) // 2
    return ordered[:mid], ordered[mid:]


def _net(rows: Sequence[Dict[str, Any]]) -> float:
    return round(sum(float(r.get("net_pnl") or 0.0) for r in rows), 2)


def _sessions(rows: Sequence[Dict[str, Any]]) -> int:
    """Distinct trading days represented in `rows`."""
    days = set()
    for r in rows:
        d = _entry_dt(r)
        if d is not None:
            days.add(d.date())
    return len(days)


def _net_per_session(rows: Sequence[Dict[str, Any]]) -> float:
    """Net P&L per trading day.

    The rollback check MUST use this rather than net-per-trade. Several
    whitelisted params (MAX_TRADES_PER_DAY, MAX_CONCURRENT, DEPRIORITISED_SETUPS,
    REGIME_BLOCKED) change how many trades the book takes, and a per-trade
    average silently conflates "each trade got worse" with "we take fewer
    trades". Net per session is invariant to trade count, so it compares the
    book's actual earning rate before and after the change.
    """
    n = _sessions(rows)
    if not n:
        return 0.0
    return round(_net(rows) / n, 2)


def _measurement_epoch() -> Optional[datetime]:
    """When the intraday book last changed how it measures P&L, if ever.

    Trades either side of this boundary were scored under different exit rules
    and differ by roughly Rs.71/trade for reasons that have nothing to do with
    strategy quality. Imported defensively: this lane must keep working if the
    runner is unavailable or the constant is removed.
    """
    try:
        import intraday_paper_runner as _r
        raw = getattr(_r, "MEASUREMENT_EPOCH", None)
        return datetime.fromisoformat(raw) if raw else None
    except Exception:
        return None


# ── Selectors: which trades a proposal is about ─────────────────────────────

def _sel_setup(name: str):
    return lambda rows: [r for r in rows if (r.get("setup_type") or "") == name]


def _sel_hour(hour: int):
    def pick(rows):
        out = []
        for r in rows:
            dt = _entry_dt(r)
            if dt is not None and dt.hour == hour:
                out.append(r)
        return out
    return pick


def _sel_ics_band(lo: int, hi: int):
    def pick(rows):
        out = []
        for r in rows:
            ics = r.get("ics")
            if ics is None:
                continue
            if lo <= int(ics) <= hi:
                out.append(r)
        return out
    return pick


def _sel_beyond_daily_cap(cap: int):
    """Trades that were the (cap+1)-th or later entry of their own session."""
    def pick(rows):
        by_day: Dict[str, List[Tuple[datetime, Dict]]] = defaultdict(list)
        for r in rows:
            dt = _entry_dt(r)
            if dt is None:
                continue
            by_day[dt.date().isoformat()].append((dt, r))
        out = []
        for _day, items in by_day.items():
            items.sort(key=lambda p: p[0])
            out.extend(r for _dt, r in items[cap:])
        return out
    return pick


# ── Translation: proposal -> concrete, bounded parameter change ─────────────

_SETUP_IN_PARAM = re.compile(r"'([^']+)'")


def translate(rec: Dict[str, Any]) -> Optional[Tuple[Action, Any]]:
    """Map a proposal to (Action, selector). Returns None if unrecognised.

    Fail-closed by design: an unknown key is reported, never guessed at.
    """
    key = str(rec.get("key") or "")
    tier = str(rec.get("evidence_tier") or "OBSERVED")
    n = int(rec.get("sample_size") or 0)

    def mk(kind, param, value, reason, selector):
        return (Action(key=key, kind=kind, param=param, new_value=value,
                       reason=reason, tier=tier, sample_size=n), selector)

    if key.startswith("intraday.setup.restore."):
        m = re.search(r"'([^']+)'", str(rec.get("param") or ""))
        if not m:
            return None
        setup = m.group(1)
        # Ceiling: only what loop 5 added may be removed. A setup a human put in
        # the source default is untouchable, so a restore can walk an automated
        # change back but can never go beyond the human baseline.
        auto_added = set(overrides.load().get("DEPRIORITISED_SETUPS") or [])
        if setup not in auto_added:
            return None
        remaining = sorted(auto_added - {setup})
        return mk(ACTION_RESTORE, "DEPRIORITISED_SETUPS", remaining,
                  "shadow trades for '%s' profitable in both halves (n=%d)"
                  % (setup, n), _sel_setup(setup))

    if key.startswith("intraday.setup.disable."):
        m = _SETUP_IN_PARAM.search(str(rec.get("param") or ""))
        if not m:
            return None
        setup = m.group(1)
        current = _baseline_set("DEPRIORITISED_SETUPS")
        return mk(ACTION_DERISK, "DEPRIORITISED_SETUPS", sorted(current | {setup}),
                  "setup '%s' loses in both halves (n=%d, tier=%s)" % (setup, n, tier),
                  _sel_setup(setup))

    if key.startswith("intraday.block_hour."):
        try:
            hour = int(key.rsplit(".", 1)[1])
        except (IndexError, ValueError):
            return None
        current = _baseline_set("BLOCKED_HOURS")
        return mk(ACTION_DERISK, "BLOCKED_HOURS", sorted(current | {hour}),
                  "the %02d:00 hour loses in both halves (n=%d, tier=%s)" % (hour, n, tier),
                  _sel_hour(hour))

    if key.startswith("intraday.ics_bucket."):
        m = re.match(r"intraday\.ics_bucket\.(\d+)_(\d+)$", key)
        if not m:
            return None
        lo, hi = int(m.group(1)), int(m.group(2))
        return mk(ACTION_DERISK, "ICS_ENTRY_MAX", lo - 1,
                  "ICS %d-%d band loses in both halves (n=%d, tier=%s)" % (lo, hi, n, tier),
                  _sel_ics_band(lo, hi))

    if key == "intraday.hypo.daily_cap":
        cap = _suggested_cap(rec)
        if cap is None:
            return None
        return mk(ACTION_DERISK, "MAX_TRADES_PER_DAY", cap,
                  "entries beyond %d/session lose in both halves (n=%d, tier=%s)"
                  % (cap, n, tier),
                  _sel_beyond_daily_cap(cap))

    return None


def _suggested_cap(rec: Dict[str, Any]) -> Optional[int]:
    """Extract the proposed cap, e.g. 'cap entries at 3/day' -> 3."""
    for field_name in ("suggested", "title", "param"):
        m = re.search(r"(\d+)\s*/\s*day", str(rec.get(field_name) or ""))
        if m:
            return int(m.group(1))
        m = re.search(r"cap entries at (\d+)", str(rec.get(field_name) or ""))
        if m:
            return int(m.group(1))
    return None


def _baseline_set(param: str) -> set:
    """Effective value of a set-valued tunable: source UNION active override.

    Union, not replace. These sets are de-risk lists ("don't trade this setup",
    "don't trade this hour"), so an override must only ever be able to ADD to
    them. Returning the override alone would let an auto-applied value silently
    drop a human-authored entry from the source default -- which is how
    `Breakout Watch` briefly disappeared from DEPRIORITISED_SETUPS.
    """
    out: set = set()
    try:
        import intraday_paper_runner as runner
        out |= set(getattr(runner, param, set()) or set())
    except Exception:
        pass
    active = overrides.load().get(param)
    if active is not None:
        out |= set(active)
    return out


# ── Guardrails ──────────────────────────────────────────────────────────────

def _tier_ok(tier: str, minimum: str) -> bool:
    return TIER_ORDER.get(tier, 0) >= TIER_ORDER.get(minimum, 99)


def both_halves_consistent(selector, trades: Sequence[Dict[str, Any]],
                           want_negative: bool = True) -> Dict[str, Any]:
    """The check that justifies acting below ROBUST tier.

    For a de-risking change, the thing being removed must lose money in BOTH
    chronological halves. A pattern that only loses in one half is a story about
    one period, not an edge -- exactly the kind of finding that gets re-derived
    and then fails forward.
    """
    first, second = split_halves(trades)
    a, b = selector(first), selector(second)
    net_a, net_b = _net(a), _net(b)
    if want_negative:
        ok = bool(a) and bool(b) and net_a < 0 and net_b < 0
    else:
        ok = bool(a) and bool(b) and net_a > 0 and net_b > 0
    return {"passed": ok, "first_half_net": net_a, "second_half_net": net_b,
            "first_half_n": len(a), "second_half_n": len(b)}


def _cooldown_remaining(param: str, state: Dict[str, Any]) -> int:
    rec = state.get("changes", {}).get(param)
    if not rec:
        return 0
    try:
        applied = datetime.fromisoformat(rec["applied_at"])
    except (KeyError, ValueError):
        return 0
    elapsed = (datetime.now() - applied).days
    return max(0, COOLDOWN_DAYS - elapsed)


def autopilot_enabled() -> bool:
    return os.environ.get("BRAIN_AUTOPILOT", "1").strip().lower() not in ("0", "false", "no")


# ── Planning ────────────────────────────────────────────────────────────────

def plan(trades: Optional[List[Dict]] = None,
         proposals: Optional[List[Dict]] = None,
         state: Optional[Dict] = None) -> List[Action]:
    """Evaluate every proposal against the guardrails. Pure: changes nothing."""
    trades = load_trades() if trades is None else trades
    proposals = load_proposals() if proposals is None else proposals
    state = _load_state() if state is None else state

    actions: List[Action] = []
    for rec in proposals:
        key = str(rec.get("key") or "")
        status = str(rec.get("status") or "")
        translated = translate(rec)
        if translated is None:
            continue
        action, selector = translated

        if key in NEVER_AUTO_APPLY:
            action.blocked_by.append("on the never-auto-apply list (needs a human)")
        if status in HUMAN_FINAL_STATUSES:
            action.blocked_by.append("a human set status=%s" % status)

        if action.kind == ACTION_DERISK:
            min_tier, min_n = MIN_TIER_DERISK, MIN_N_DERISK
        elif action.kind == ACTION_RESTORE:
            min_tier, min_n = None, MIN_N_RESTORE
        else:
            min_tier, min_n = MIN_TIER_EXPAND, MIN_N_EXPAND
        if min_tier is not None and not _tier_ok(action.tier, min_tier):
            action.blocked_by.append("tier %s < %s required for %s"
                                     % (action.tier, min_tier, action.kind))
        if action.sample_size < min_n:
            action.blocked_by.append("n=%d < %d required for %s"
                                     % (action.sample_size, min_n, action.kind))

        if action.kind == ACTION_RESTORE:
            # An excluded setup takes no live trades, so its stability evidence
            # must come from the shadow book rather than the live book. Same bar
            # as de-risking, mirrored: profitable in BOTH halves.
            detail = rec.get("detail") or {}
            stability = {
                "passed": bool(detail.get("both_halves_positive")),
                "first_half_net": float(detail.get("first_half_net") or 0.0),
                "second_half_net": float(detail.get("second_half_net") or 0.0),
                "source": "shadow_book",
            }
            action.checks["both_halves"] = stability
            if not stability["passed"]:
                action.blocked_by.append(
                    "shadow trades not profitable in both halves (1st %.0f, 2nd %.0f)"
                    % (stability["first_half_net"], stability["second_half_net"]))
        else:
            stability = both_halves_consistent(selector, trades, want_negative=True)
            action.checks["both_halves"] = stability
            if not stability["passed"]:
                action.blocked_by.append(
                    "not consistent in both halves (1st %.0f, 2nd %.0f)"
                    % (stability["first_half_net"], stability["second_half_net"]))

        cooling = _cooldown_remaining(action.param, state)
        if cooling:
            action.blocked_by.append("%s in cooldown for %d more day(s)"
                                     % (action.param, cooling))

        effective = overrides.load().get(action.param)
        target = sorted(action.new_value) if isinstance(action.new_value, (set, list)) \
            else action.new_value
        if effective is not None and effective == target:
            action.blocked_by.append("already active")
        elif effective is None:
            try:
                import intraday_paper_runner as runner
                baseline = getattr(runner, action.param, None)
                if isinstance(baseline, (set, frozenset)):
                    if set(target) == set(baseline):
                        action.blocked_by.append("already the baseline")
                elif baseline == target:
                    action.blocked_by.append("already the baseline")
            except Exception:
                pass

        actions.append(action)

    actions.sort(key=lambda a: (not a.eligible, -a.sample_size))
    return actions


# ── Rollback ────────────────────────────────────────────────────────────────

def check_rollbacks(trades: Optional[List[Dict]] = None,
                    state: Optional[Dict] = None,
                    dry_run: bool = False) -> List[Dict[str, Any]]:
    """Revert any applied change the book got measurably worse under."""
    trades = load_trades() if trades is None else trades
    state = _load_state() if state is None else state
    ordered = _sorted_trades(trades)
    results: List[Dict[str, Any]] = []

    for param, rec in list(state.get("changes", {}).items()):
        applied_at = rec.get("applied_at")
        if not applied_at:
            continue
        try:
            cutoff = datetime.fromisoformat(applied_at)
        except ValueError:
            continue
        after = [t for t in ordered
                 if (_entry_dt(t) or datetime.min) >= cutoff]

        # A baseline taken before the measurement rule changed cannot be
        # compared against trades taken after it: the accounting change alone
        # moves net/session, and this lane would read that as the change having
        # failed. Refuse the comparison loudly instead of reverting on it.
        epoch = _measurement_epoch()
        if epoch is not None and cutoff < epoch:
            post = [t for t in after if (_entry_dt(t) or datetime.min) >= epoch]
            if post:
                results.append({"param": param, "verdict": "baseline_stale",
                                "reason": "baseline predates measurement epoch %s"
                                          % epoch.isoformat(timespec="seconds"),
                                "trades_since": len(after)})
                continue

        if len(after) < ROLLBACK_MIN_TRADES:
            results.append({"param": param, "verdict": "watching",
                            "trades_since": len(after),
                            "need": ROLLBACK_MIN_TRADES})
            continue
        baseline_avg = float(rec.get("baseline_avg_net") or 0.0)
        after_avg = round(_net(after) / len(after), 2)
        # Per-session is the decisive metric (see _net_per_session). Older state
        # records predate it; fall back to per-trade so they still resolve.
        baseline_sess = rec.get("baseline_net_per_session")
        if baseline_sess is None:
            worse_by = baseline_avg - after_avg
            basis = "avg net/trade %.0f vs baseline %.0f" % (after_avg, baseline_avg)
        else:
            after_sess = _net_per_session(after)
            worse_by = float(baseline_sess) - after_sess
            basis = "net/session %.0f vs baseline %.0f" % (after_sess, float(baseline_sess))
        if worse_by > ROLLBACK_MARGIN:
            verdict = "reverted"
            if not dry_run:
                overrides.clear_override(
                    param,
                    reason="auto-rollback: %s over %d trades" % (basis, len(after)))
                state["changes"].pop(param, None)
                state.setdefault("history", []).append({
                    "action": "rollback", "param": param,
                    "baseline_avg_net": baseline_avg, "after_avg_net": after_avg,
                    "trades": len(after),
                    "at": datetime.now().isoformat(timespec="seconds")})
                _save_state(state)
        else:
            verdict = "holding"
        results.append({"param": param, "verdict": verdict,
                        "baseline_avg_net": baseline_avg,
                        "after_avg_net": after_avg,
                        "trades_since": len(after)})
    return results


# ── Apply ───────────────────────────────────────────────────────────────────

def apply_actions(actions: Sequence[Action], trades: Sequence[Dict],
                  state: Dict[str, Any], dry_run: bool = False) -> List[Dict[str, Any]]:
    applied: List[Dict[str, Any]] = []
    eligible = [a for a in actions if a.eligible]
    ordered = _sorted_trades(trades)
    recent = ordered[-30:] if ordered else []
    baseline_avg = round(_net(recent) / len(recent), 2) if recent else 0.0

    for action in eligible[:MAX_CHANGES_PER_RUN]:
        if dry_run:
            applied.append({**action.to_dict(), "applied": False,
                            "note": "dry-run"})
            continue
        stored = overrides.set_override(action.param, action.new_value,
                                       reason=action.reason,
                                       source_key=action.key)
        if stored is None:
            applied.append({**action.to_dict(), "applied": False,
                            "note": "refused by override layer"})
            continue
        state.setdefault("changes", {})[action.param] = {
            "applied_at": datetime.now().isoformat(timespec="seconds"),
            "source_key": action.key,
            "value": stored,
            "reason": action.reason,
            "baseline_avg_net": baseline_avg,
            "baseline_net_per_session": _net_per_session(recent),
            "baseline_trades": len(recent),
        }
        state.setdefault("history", []).append({
            "action": "apply", "param": action.param, "value": stored,
            "source_key": action.key, "reason": action.reason,
            "at": datetime.now().isoformat(timespec="seconds")})
        _save_state(state)
        applied.append({**action.to_dict(), "applied": True, "stored": stored})
    return applied


# ── Orchestration ───────────────────────────────────────────────────────────

def run(dry_run: bool = False) -> Dict[str, Any]:
    enabled = autopilot_enabled()
    trades = load_trades()
    proposals = load_proposals()
    state = _load_state()

    rollbacks = check_rollbacks(trades, state, dry_run=dry_run or not enabled)
    state = _load_state()
    actions = plan(trades, proposals, state)

    if enabled:
        applied = apply_actions(actions, trades, state, dry_run=dry_run)
    else:
        applied = []

    return {
        "at": datetime.now().isoformat(timespec="seconds"),
        "autopilot_enabled": enabled,
        "dry_run": dry_run,
        "trades_analysed": len(trades),
        "proposals_seen": len(proposals),
        "actionable": [a.to_dict() for a in actions if a.eligible],
        "blocked": [a.to_dict() for a in actions if not a.eligible],
        "applied": applied,
        "rollbacks": rollbacks,
        "active_overrides": overrides.load(),
    }


def status(since_hours: int = 24) -> Dict[str, Any]:
    """Compact digest for loop 4 (self_engine) to fold into its report."""
    state = _load_state()
    active = overrides.load()
    actions = plan()
    history = state.get("history") or []
    cutoff = datetime.now() - timedelta(hours=since_hours)
    recent = []
    for h in history:
        try:
            if datetime.fromisoformat(h.get("at", "")) >= cutoff:
                recent.append(h)
        except (TypeError, ValueError):
            continue
    return {
        "autopilot_enabled": autopilot_enabled(),
        "active_overrides": active,
        "active_count": len(active),
        "actionable_now": len([a for a in actions if a.eligible]),
        "blocked_count": len([a for a in actions if not a.eligible]),
        "changes_tracked": len(state.get("changes", {})),
        "recent_changes": recent,
        "shadow": _shadow_summary(),
        "last_change": history[-1] if history else None,
    }


def _shadow_summary() -> Dict[str, Any]:
    """Counterfactual coverage: how falsifiable our exclusions currently are."""
    try:
        import shadow_book
        rows = shadow_book._rows()
        return {"recorded": len(rows),
                "scored": len([r for r in rows if r.get("scored")]),
                "restore_proposals": len(shadow_book.propose(min_n=MIN_N_RESTORE))}
    except Exception:
        return {}


def _print_report(result: Dict[str, Any]) -> None:
    print("=" * 74)
    print("LOOP 5 -- APPLY ENGINE  %s%s" % (
        result["at"], "  [DRY RUN]" if result["dry_run"] else ""))
    print("=" * 74)
    if not result["autopilot_enabled"]:
        print("autopilot DISABLED (BRAIN_AUTOPILOT=0) -- reporting only\n")
    print("trades analysed : %d" % result["trades_analysed"])
    print("proposals seen  : %d" % result["proposals_seen"])

    act = result["actionable"]
    print("\nACTIONABLE (%d)" % len(act))
    if not act:
        print("  none -- evidence does not yet clear the bar")
    for a in act:
        print("  [%s] %s -> %s" % (a["kind"], a["param"], a["new_value"]))
        print("        %s" % a["reason"])
        bh = a["checks"].get("both_halves", {})
        print("        halves: 1st %.0f (n=%d) | 2nd %.0f (n=%d)"
              % (bh.get("first_half_net", 0), bh.get("first_half_n", 0),
                 bh.get("second_half_net", 0), bh.get("second_half_n", 0)))

    if result["applied"]:
        print("\nAPPLIED (%d)" % len(result["applied"]))
        for a in result["applied"]:
            mark = "OK" if a.get("applied") else "--"
            print("  [%s] %s = %s  %s" % (mark, a["param"], a.get("stored", a["new_value"]),
                                          a.get("note", "")))

    print("\nBLOCKED (%d)" % len(result["blocked"]))
    for a in result["blocked"]:
        print("  %-34s %s" % (a["param"], "; ".join(a["blocked_by"])))

    if result["rollbacks"]:
        print("\nROLLBACK WATCH")
        for r in result["rollbacks"]:
            if r["verdict"] == "watching":
                print("  %-22s watching (%d/%d trades)"
                      % (r["param"], r["trades_since"], r["need"]))
            else:
                print("  %-22s %s (avg %.0f vs baseline %.0f over %d trades)"
                      % (r["param"], r["verdict"].upper(), r["after_avg_net"],
                         r["baseline_avg_net"], r["trades_since"]))

    active = result["active_overrides"]
    print("\nACTIVE OVERRIDES (%d)" % len(active))
    if not active:
        print("  none -- running on the human-authored baseline")
    for k, v in sorted(active.items()):
        print("  %-22s = %s" % (k, v))
    print()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Loop 5: act on learned evidence")
    ap.add_argument("--dry-run", action="store_true", help="plan only, change nothing")
    ap.add_argument("--status", action="store_true", help="show active overrides and why")
    ap.add_argument("--revert", metavar="PARAM", help="manually revert one override")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    if args.revert:
        ok = overrides.clear_override(args.revert, reason="manual revert")
        state = _load_state()
        state.get("changes", {}).pop(args.revert, None)
        _save_state(state)
        print("%s: %s" % ("reverted" if ok else "no such override", args.revert))
        return 0 if ok else 1

    if args.status:
        out = status()
        print(json.dumps(out, indent=2, sort_keys=True, default=str) if args.json
              else "\n".join("%-20s %s" % (k, v) for k, v in sorted(out.items())))
        return 0

    result = run(dry_run=args.dry_run)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True, default=str))
    else:
        _print_report(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
