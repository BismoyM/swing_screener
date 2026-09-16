"""Evidence-quality gates for the self-learning engine (research only).

The learning engine already refuses to call an in-sample pattern proven: tiers
run OBSERVED -> SUGGESTIVE -> REPEATED -> ROBUST and in-sample analysis caps at
SUGGESTIVE. That guards against *small* samples. It does not guard against
*malformed* ones, and three malformed-sample failure modes were each observed on
this project's real data:

1. DEGENERATE_SWEEP -- sweeping a threshold over a variable that barely varies.
   The ICS sweep compares 70/75/80/85, but ICS takes exactly three distinct
   values in the paper book (70 x60, 75 x9, 85 x2). Thresholds 80 and 85 select
   the *identical* two trades, so they are one comparison reported as two, and
   85% of the mass sits on a single value. A threshold sweep cannot measure the
   effect of a variable that does not move. The same failure appeared in
   options_backtest's wall_ratio sweep, where four swept values returned four
   identical rows because the threshold never bound.

2. EPOCH_BREAK -- pooling trades across a production-config change. The daily
   cap (MAX_TRADES_PER_DAY=4) and the ICS gate landed on 2026-08-27/28, midway
   through the sample. 55 trades preceded it and 16 followed. Pooled, they look
   like one strategy observed for 10 days; they are two strategies observed for
   6 and 4. Any hypothesis measured across the break confounds its own effect
   with the config change, and "trade less" is partly a proposal to do something
   production has already done.

3. CAPACITY_BOUND -- subtracting trades from a book that was capacity-limited.
   The engine builds counterfactuals by filtering: keep the trades the
   hypothesis would have taken, net them, compare. That is only valid when the
   book had spare capacity. Every day after the cap landed sits at exactly 4
   trades, so the cap binds on 100% of them, and dropping a trade there would in
   reality have freed a slot that the next candidate filled. Subtraction credits
   the hypothesis with the full loss it avoided and nothing for the replacement
   -- it cannot lose. This is the same error that made an options backtest report
   Rs 27 crore of profit by running 201 symbols against one capital base with no
   shared position gate.

None of these are fixed by collecting more data; more data makes a confounded
comparison tighter, not truer. They are fixed by refusing to promote evidence
that carries them, which is what this module is for.

FIREWALL: this module is pure measurement. It reads trade rows, returns caveats
and a tier ceiling, and writes nothing. It cannot change a gate, a score, or a
live trading decision -- it can only lower the confidence attached to a claim.
Promotion to production remains an explicit human decision.

stdlib-only, Python 3.9 compatible.
"""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------
# tiers (mirrors learning_engine; duplicated so this module stays importable
# on its own and cannot create an import cycle)
# --------------------------------------------------------------------------
TIER_OBSERVED = "OBSERVED"
TIER_SUGGESTIVE = "SUGGESTIVE"
TIER_REPEATED = "REPEATED"
TIER_ROBUST = "ROBUST"
TIER_ORDER = {TIER_OBSERVED: 0, TIER_SUGGESTIVE: 1,
              TIER_REPEATED: 2, TIER_ROBUST: 3}

# caveat identifiers
CAVEAT_DEGENERATE_SWEEP = "DEGENERATE_SWEEP"
CAVEAT_IDENTICAL_THRESHOLDS = "IDENTICAL_THRESHOLDS"
CAVEAT_EPOCH_BREAK = "EPOCH_BREAK"
CAVEAT_EPOCH_INCONSISTENT = "EPOCH_INCONSISTENT"
CAVEAT_CAPACITY_BOUND = "CAPACITY_BOUND"
CAVEAT_INERT_COUNTERFACTUAL = "INERT_COUNTERFACTUAL"
CAVEAT_CI_CROSSES_ZERO = "CI_CROSSES_ZERO"
CAVEAT_NOT_FAMILY_SIGNIFICANT = "NOT_FAMILY_SIGNIFICANT"

# An informational marker, NOT a caveat: the effect reproduced in every epoch.
# It carries no tier cap because replication across independently-configured
# regimes is evidence *for* an effect, not against it.
NOTE_EPOCH_REPLICATED = "EPOCH_REPLICATED"
NOTE_CAPACITY_TESTED = "CAPACITY_TESTED"

# A caveat maps to the highest tier evidence carrying it may still reach.
# DEGENERATE_SWEEP caps at OBSERVED because the comparison is not merely noisy,
# it is measuring something other than what it claims.
# EPOCH_BREAK caps at OBSERVED only when the pooled sample was never checked for
# consistency; if the effect holds in every epoch it is downgraded to
# NOTE_EPOCH_REPLICATED and stops capping, and if the sign flips between epochs
# it escalates to EPOCH_INCONSISTENT.
# CAPACITY_BOUND caps at SUGGESTIVE: the comparison is biased but the direction
# of the bias is known, so the observation is still worth carrying forward.
CAVEAT_TIER_CAP = {
    CAVEAT_DEGENERATE_SWEEP: TIER_OBSERVED,
    CAVEAT_IDENTICAL_THRESHOLDS: TIER_OBSERVED,
    CAVEAT_EPOCH_BREAK: TIER_OBSERVED,
    CAVEAT_EPOCH_INCONSISTENT: TIER_OBSERVED,
    CAVEAT_CAPACITY_BOUND: TIER_SUGGESTIVE,
    CAVEAT_CI_CROSSES_ZERO: TIER_SUGGESTIVE,
    CAVEAT_NOT_FAMILY_SIGNIFICANT: TIER_SUGGESTIVE,
    CAVEAT_INERT_COUNTERFACTUAL: TIER_OBSERVED,
}

# a threshold sweep needs at least this many distinct values to be informative
MIN_DISTINCT_VALUES = 4
# ...and no single value may hold more than this share of the sample
MAX_MASS_SHARE = 0.80


def _day_of(row: Dict) -> str:
    return (row.get("entry_time") or "")[:10]


def _net_of(row: Dict) -> Optional[float]:
    """Net P&L after charges, or None if the row does not carry one."""
    for key in ("net_pnl", "net", "pnl_net"):
        if row.get(key) is not None:
            try:
                return float(row[key])
            except (TypeError, ValueError):
                return None
    return None


# --------------------------------------------------------------------------
# 1. degenerate sweeps
# --------------------------------------------------------------------------
def variation_profile(values: Sequence) -> Dict:
    """Describe how much a swept variable actually varies.

    A threshold hypothesis is only measurable to the extent the underlying
    variable moves. Returns distinct-value count, the share held by the most
    common value, and a boolean verdict."""
    vals = [v for v in values if v is not None]
    n = len(vals)
    if n == 0:
        return {"n": 0, "distinct": 0, "top_value": None, "top_share": None,
                "counts": {}, "degenerate": True,
                "reason": "no values"}
    counts = Counter(vals)
    top_value, top_n = counts.most_common(1)[0]
    top_share = top_n / float(n)
    reasons = []
    if len(counts) < MIN_DISTINCT_VALUES:
        reasons.append("only %d distinct value(s); need >=%d"
                       % (len(counts), MIN_DISTINCT_VALUES))
    if top_share > MAX_MASS_SHARE:
        reasons.append("%.0f%% of the sample sits on a single value (%s)"
                       % (top_share * 100, top_value))
    return {
        "n": n,
        "distinct": len(counts),
        "top_value": top_value,
        "top_share": round(top_share, 4),
        "counts": dict(sorted(counts.items())),
        "degenerate": bool(reasons),
        "reason": "; ".join(reasons) if reasons else "",
    }


def threshold_partitions(values: Sequence,
                         thresholds: Sequence) -> Dict:
    """Find swept thresholds that select the identical subset.

    Two thresholds that keep exactly the same trades are one comparison, not
    two. Reporting them separately makes a sweep look better resolved than it
    is. Returns the kept-count per threshold and the groups that collide."""
    vals = list(values)
    idx_by_threshold = {}
    for t in thresholds:
        kept = frozenset(i for i, v in enumerate(vals)
                         if v is not None and v >= t)
        idx_by_threshold[t] = kept

    groups = defaultdict(list)
    for t, kept in idx_by_threshold.items():
        groups[kept].append(t)
    collisions = [sorted(ts) for ts in groups.values() if len(ts) > 1]

    return {
        "kept_counts": {t: len(idx_by_threshold[t]) for t in thresholds},
        "identical_groups": sorted(collisions),
        "distinct_partitions": len(groups),
        "swept": len(list(thresholds)),
        "has_collisions": bool(collisions),
    }


def assess_threshold_sweep(rows: Sequence[Dict], field: str,
                           thresholds: Sequence) -> Dict:
    """Combined degenerate-sweep check for one field over one set of thresholds."""
    values = [r.get(field) for r in rows]
    prof = variation_profile(values)
    parts = threshold_partitions(values, thresholds)
    caveats = []
    if prof["degenerate"]:
        caveats.append(CAVEAT_DEGENERATE_SWEEP)
    if parts["has_collisions"]:
        caveats.append(CAVEAT_IDENTICAL_THRESHOLDS)
    return {"field": field, "variation": prof, "partitions": parts,
            "caveats": caveats}


# --------------------------------------------------------------------------
# 2. strategy-configuration epochs
# --------------------------------------------------------------------------
class Epoch(object):
    """A span over which production config was unchanged.

    `start` is inclusive, `end` is exclusive; either may be None for open-ended.
    Dates are ISO 'YYYY-MM-DD' strings so they compare lexicographically."""

    __slots__ = ("name", "start", "end", "note", "cap")

    def __init__(self, name: str, start: Optional[str],
                 end: Optional[str] = None, note: str = "",
                 cap: Optional[int] = None):
        self.name = name
        self.start = start
        self.end = end
        self.note = note
        # daily trade cap ENFORCED during this epoch; None means no cap existed,
        # which is not the same as a cap that was never reached.
        self.cap = cap

    def contains(self, day: str) -> bool:
        if not day:
            return False
        if self.start is not None and day < self.start:
            return False
        if self.end is not None and day >= self.end:
            return False
        return True

    def as_dict(self) -> Dict:
        return {"name": self.name, "start": self.start, "end": self.end,
                "note": self.note, "cap": self.cap}

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Epoch(%s, %s..%s)" % (self.name, self.start, self.end)


# Known production-config changes to the intraday paper strategy. Derived from
# git history of intraday_paper_runner.py; each boundary is a commit that
# changed a live gate, so trades either side were produced by different rules.
KNOWN_EPOCHS = [
    Epoch("uncapped", None, "2026-08-28",
          "no daily trade cap enforced; 5-15 entries/day", cap=None),
    Epoch("capped_ics72", "2026-08-28", None,
          "MAX_TRADES_PER_DAY=4, ICS gate 78->72, continuous entry window "
          "(commits 413a146, 484e5d1)", cap=4),
]


def epoch_for(day: str, epochs: Optional[Sequence[Epoch]] = None
              ) -> Optional[Epoch]:
    for ep in (epochs if epochs is not None else KNOWN_EPOCHS):
        if ep.contains(day):
            return ep
    return None


def cap_for_day(day: str, epochs: Optional[Sequence[Epoch]] = None
                ) -> Optional[int]:
    """The daily cap actually ENFORCED on `day`, or None if there was none.

    Distinguishing "no cap existed" from "cap existed and was not reached" is
    the whole point: a day with 15 trades and no cap is not a day at capacity,
    and counting it as one inverts the diagnosis."""
    ep = epoch_for(day, epochs)
    return ep.cap if ep is not None else None


def epoch_of(day: str, epochs: Optional[Sequence[Epoch]] = None) -> Optional[str]:
    for ep in (epochs if epochs is not None else KNOWN_EPOCHS):
        if ep.contains(day):
            return ep.name
    return None


def split_by_epoch(rows: Sequence[Dict],
                   epochs: Optional[Sequence[Epoch]] = None
                   ) -> Dict[str, List[Dict]]:
    out = defaultdict(list)
    for r in rows:
        name = epoch_of(_day_of(r), epochs)
        out[name if name is not None else "unknown"].append(r)
    return dict(out)


def assess_epochs(rows: Sequence[Dict],
                  epochs: Optional[Sequence[Epoch]] = None) -> Dict:
    """Flag evidence that pools trades across a production-config change."""
    buckets = split_by_epoch(rows, epochs)
    populated = {k: v for k, v in buckets.items() if v}
    caveats = []
    if len(populated) > 1:
        caveats.append(CAVEAT_EPOCH_BREAK)
    return {
        "epochs": sorted(populated.keys()),
        "counts": {k: len(v) for k, v in sorted(populated.items())},
        "spans_break": len(populated) > 1,
        "caveats": caveats,
    }


# --------------------------------------------------------------------------
# 3. capacity-bound counterfactuals
# --------------------------------------------------------------------------
def capacity_profile(rows: Sequence[Dict], cap: Optional[int] = None,
                     epochs: Optional[Sequence[Epoch]] = None) -> Dict:
    """How often the book was full.

    When the daily cap binds, a subtraction counterfactual is biased: the freed
    slot would have been refilled in reality, and the hypothesis is credited
    with the avoided loss but charged nothing for the replacement.

    The cap is resolved PER DAY. Pass a scalar `cap` to apply one cap to every
    day, or `epochs` to use the cap that was genuinely in force on each day. A
    day in an epoch with no cap can never be at capacity no matter how many
    trades it holds -- exceeding a cap that did not exist is not evidence of
    being constrained by it."""
    per_day = Counter(_day_of(r) for r in rows if _day_of(r))
    days = sorted(per_day)

    def _cap(day: str) -> Optional[int]:
        if epochs is not None:
            return cap_for_day(day, epochs)
        if cap is not None:
            return cap
        return None

    caps = {d: _cap(d) for d in days}
    capped_days = [d for d in days if caps[d] and per_day[d] >= caps[d]]
    # only days where a cap was in force can be judged either way
    measurable = [d for d in days if caps[d]]
    trades_capped = sum(per_day[d] for d in capped_days)
    total = sum(per_day.values())

    return {
        "cap": cap,
        "days": len(days),
        "days_with_cap": len(measurable),
        "days_at_cap": len(capped_days),
        # share is of days where a cap actually applied, not of all days
        "share_at_cap": (round(len(capped_days) / float(len(measurable)), 4)
                         if measurable else 0.0),
        "binding": bool(capped_days),
        "capped_days": capped_days,
        "trades_on_capped_days": trades_capped,
        "share_trades_capped": (round(trades_capped / float(total), 4)
                                if total else 0.0),
        "per_day": dict(per_day),
        "cap_per_day": caps,
    }


def refill_adjustment(rows: Sequence[Dict], kept: Sequence[Dict],
                      removed_on_capped: int) -> Dict:
    """Bound what the freed slots would have done to the hypothesis's result.

    A subtraction counterfactual assumes a dropped trade leaves the slot empty.
    On a capped day that is false: the next-ranked candidate takes it. That
    candidate's outcome is genuinely unknown -- it was never traded -- so the
    honest treatment is a RANGE, not a point estimate.

    The refill is drawn from the trades the hypothesis PERMITS, not from the
    ones it removes: a rule that bans a setup does not un-ban it to fill a gap.
    So the slot is modelled as a random draw from the kept distribution, and the
    interval is a normal bound on the sum of `k` such draws:

        k * mean(kept)  +/-  1.96 * sd(kept) * sqrt(k)

    Valuing the refill at the mean of the REMOVED trades instead would look more
    conservative but is degenerate -- when every removed trade sits on a capped
    day it cancels the raw delta to exactly zero by construction, so no result
    could ever survive and the bound would measure nothing.

    A finding survives capacity bias only if its sign holds across the whole
    range. If the range straddles zero, the refill could have undone it."""
    actual_nets = [n for n in (_net_of(r) for r in rows) if n is not None]
    kept_nets = [n for n in (_net_of(r) for r in kept) if n is not None]

    if not actual_nets or len(actual_nets) != len(rows):
        return {"available": False,
                "reason": "rows do not all carry a net P&L",
                "raw_delta": None, "slots_refilled": removed_on_capped,
                "sign_survives": None}

    raw_delta = sum(kept_nets) - sum(actual_nets)

    if removed_on_capped <= 0:
        return {"available": True,
                "reason": "no slots were freed on a capped day",
                "raw_delta": round(raw_delta, 2),
                "delta_low": round(raw_delta, 2),
                "delta_high": round(raw_delta, 2),
                "slots_refilled": 0, "sign_survives": True}

    if not kept_nets:
        return {"available": False,
                "reason": "hypothesis keeps no trades to draw a refill from",
                "raw_delta": round(raw_delta, 2),
                "slots_refilled": removed_on_capped, "sign_survives": None}

    k = float(removed_on_capped)
    mean = sum(kept_nets) / float(len(kept_nets))
    if len(kept_nets) > 1:
        var = sum((x - mean) ** 2 for x in kept_nets) / float(len(kept_nets) - 1)
    else:
        var = 0.0
    spread = 1.96 * math.sqrt(var * k)
    centre = raw_delta + k * mean
    low, high = centre - spread, centre + spread
    return {
        "available": True,
        "reason": "refill modelled as a draw from the trades the hypothesis permits",
        "raw_delta": round(raw_delta, 2),
        "delta_low": round(low, 2),
        "delta_high": round(high, 2),
        "refill_mean": round(mean, 2),
        "refill_spread": round(spread, 2),
        "slots_refilled": removed_on_capped,
        # the finding survives only if the whole range keeps one sign
        "sign_survives": (low > 0 and high > 0) or (low < 0 and high < 0),
    }


def assess_counterfactual(rows: Sequence[Dict], kept: Sequence[Dict],
                          cap: Optional[int] = None,
                          epochs: Optional[Sequence[Epoch]] = None) -> Dict:
    """Judge whether a subtraction counterfactual is trustworthy for this book.

    `kept` is what the hypothesis would have traded. Two problems are detected:
    the counterfactual removing nothing at all (inert -- it measures nothing),
    and the counterfactual removing trades on days the cap was binding (biased
    in the hypothesis's favour)."""
    prof = capacity_profile(rows, cap, epochs)
    removed = len(rows) - len(kept)
    caveats = []

    if removed == 0:
        caveats.append(CAVEAT_INERT_COUNTERFACTUAL)

    removed_on_capped = 0
    if prof.get("binding") and removed:
        # Count by day rather than by object identity: `keep` predicates are
        # free to return copies, and an identity match would silently report
        # zero removals if they ever did.
        capped_days = set(prof.get("capped_days") or [])
        kept_by_day = Counter(_day_of(r) for r in kept)
        rows_by_day = Counter(_day_of(r) for r in rows)
        for day in capped_days:
            removed_on_capped += max(0, rows_by_day[day] - kept_by_day[day])

    # The bias is real, but real is not the same as decisive. Bound it: if the
    # sign holds across the whole plausible refill range the objection has been
    # answered and must not keep capping the tier forever.
    refill = refill_adjustment(rows, kept, removed_on_capped)
    notes = []
    if removed_on_capped:
        if refill.get("sign_survives"):
            notes.append(NOTE_CAPACITY_TESTED)
        else:
            caveats.append(CAVEAT_CAPACITY_BOUND)

    return {
        "capacity": prof,
        "notes": notes,
        "refill": refill,
        "n_actual": len(rows),
        "n_hypo": len(kept),
        "removed": removed,
        "removed_on_capped_days": removed_on_capped,
        "bias_direction": ("favours_hypothesis" if removed_on_capped else "none"),
        "caveats": caveats,
    }


def epoch_consistency(by_epoch: Dict[str, float]) -> Dict:
    """Does the effect point the same way in every epoch?

    Values must already be sign-normalised so positive == supports the
    hypothesis. Epochs with a delta of exactly zero carry no direction and are
    ignored rather than counted as disagreement.

    Pooling across a config change is confounded, but *discarding* the earlier
    epoch throws away real information. Checking each epoch separately is the
    honest third option: an effect that reproduces in two independently
    configured regimes has replicated, which is stronger than the pooled number,
    while one that flips sign was never a single effect to begin with."""
    signed = {k: v for k, v in by_epoch.items() if v}
    directions = set(v > 0 for v in signed.values())
    return {
        "by_epoch": dict(by_epoch),
        "epochs": sorted(by_epoch),
        "evaluated": sorted(signed),
        "consistent": len(directions) <= 1,
        "inconsistent": len(directions) > 1,
        # replication needs at least two epochs that actually had a direction
        "replicated": len(signed) >= 2 and len(directions) == 1,
    }


def assess_observations(obs: Sequence[Dict],
                        epochs: Optional[Sequence[Epoch]] = None,
                        favorable_if_positive: bool = True,
                        capacity_sign_survives: Optional[bool] = None) -> Dict:
    """Assess stored forward-test observations, one row per day.

    Each row needs `day`, `n_actual` and `n_hypo`; `delta` is used when present
    to check cross-epoch consistency. This is the interface forward_test.py
    uses: the accumulated store keeps daily counts rather than raw trades, which
    is enough to detect an epoch break and a capacity-bound counterfactual
    without re-reading the paper book."""
    days = [o.get("day") for o in obs if o.get("day")]
    caveats = []
    notes = []

    epoch_names = set()
    deltas_by_epoch = defaultdict(float)
    have_deltas = False
    for o in obs:
        day = o.get("day")
        if not day:
            continue
        ep = epoch_for(day, epochs)
        name = ep.name if ep is not None else "unknown"
        epoch_names.add(name)
        if o.get("delta") is not None:
            have_deltas = True
            d = o["delta"] if favorable_if_positive else -o["delta"]
            deltas_by_epoch[name] += d

    consistency = None
    if len(epoch_names) > 1:
        if have_deltas:
            consistency = epoch_consistency(dict(deltas_by_epoch))
            if consistency["inconsistent"]:
                caveats.append(CAVEAT_EPOCH_INCONSISTENT)
            elif consistency["replicated"]:
                notes.append(NOTE_EPOCH_REPLICATED)
            else:
                # only one epoch had any direction -- not replication, and not
                # a contradiction either; the pooled view is still confounded
                caveats.append(CAVEAT_EPOCH_BREAK)
        else:
            caveats.append(CAVEAT_EPOCH_BREAK)

    removed_total = 0
    removed_on_capped = 0
    capped_days = []
    for o in obs:
        day = o.get("day")
        n_actual = o.get("n_actual") or 0
        n_hypo = o.get("n_hypo")
        if n_hypo is None:
            continue
        removed = max(0, n_actual - n_hypo)
        removed_total += removed
        cap = cap_for_day(day, epochs) if day else None
        if cap and n_actual >= cap:
            capped_days.append(day)
            removed_on_capped += removed

    if removed_total == 0:
        caveats.append(CAVEAT_INERT_COUNTERFACTUAL)
    if removed_on_capped:
        # The daily store keeps counts, not P&L, so it cannot bound the refill
        # itself. When the caller has run that bound on the raw book and the
        # sign held, the objection is answered; otherwise assume the worst.
        if capacity_sign_survives:
            notes.append(NOTE_CAPACITY_TESTED)
        else:
            caveats.append(CAVEAT_CAPACITY_BOUND)

    return {
        "days": len(days),
        "epochs": sorted(epoch_names),
        "spans_break": len(epoch_names) > 1,
        "consistency": consistency,
        "notes": notes,
        "capped_days": sorted(set(capped_days)),
        "removed_total": removed_total,
        "removed_on_capped_days": removed_on_capped,
        "caveats": caveats,
        "tier_cap": tier_cap(caveats),
    }


# --------------------------------------------------------------------------
# resampling
# --------------------------------------------------------------------------
def stationary_bootstrap_ci(values: Sequence[float], iters: int = 2000,
                            alpha: float = 0.05, seed: int = 12345,
                            block: Optional[float] = None
                            ) -> Tuple[float, float]:
    """Politis-Romano stationary bootstrap CI on the SUM of a daily series.

    An i.i.d. bootstrap assumes every day is exchangeable with every other. A
    daily trading P&L series is not: volatility clusters, regimes persist, and
    a good run is partly a run. Resampling days independently destroys that
    autocorrelation, which shrinks the spread of the resampled sums and yields
    an interval that is too NARROW -- i.e. it promotes hypotheses on evidence
    that has not earned it.

    The stationary bootstrap resamples geometrically-distributed BLOCKS of
    consecutive days instead, so the within-block dependence survives into the
    resample. Expected block length defaults to n**(1/3), the standard
    rule-of-thumb; at block==1 this degenerates exactly to the i.i.d. bootstrap.

    Widening the interval can only ever make a promotion harder, never easier,
    so this is a strictly conservative change to the tier ladder.
    """
    vals = [float(v) for v in values if v is not None]
    n = len(vals)
    if n < 2:
        return (0.0, 0.0)
    if block is None:
        block = max(1.0, n ** (1.0 / 3.0))
    # restart probability; p == 1 reproduces the i.i.d. bootstrap
    p = 1.0 / max(float(block), 1.0)

    rng = random.Random(seed)
    sums = []
    for _ in range(iters):
        idx = rng.randrange(n)
        total = 0.0
        for _ in range(n):
            total += vals[idx]
            if rng.random() < p:
                idx = rng.randrange(n)          # start a new block
            else:
                idx = (idx + 1) % n             # continue this block (wrapping)
        sums.append(total)
    sums.sort()
    # A family correction can demand a percentile finer than `iters` resolves;
    # clamp rather than index off the end of the array.
    half = max(alpha, 1.0 / iters) / 2.0
    lo = sums[int(half * (iters - 1))]
    hi = sums[int((1.0 - half) * (iters - 1))]
    return (float(lo), float(hi))


def min_track_record_days(n_hypotheses: int = 1, base: int = 4) -> int:
    """Minimum forward days before a ROBUST claim is even arithmetically honest.

    A Minimum-Track-Record-Length argument in the spirit of Bailey & Lopez de
    Prado: the more hypotheses are scanned against the same book, the longer the
    record has to be before the best of them can be separated from the luckiest
    of them. Grows with log2 of the family so a register of 8 needs ~3 extra
    days rather than an unreachable number.
    """
    fam = max(1, int(n_hypotheses))
    return int(base + math.floor(math.log2(fam)))


# --------------------------------------------------------------------------
# tier ceiling
# --------------------------------------------------------------------------
def tier_cap(caveats: Iterable[str]) -> Optional[str]:
    """Lowest ceiling implied by the caveats, or None if unconstrained."""
    caps = [CAVEAT_TIER_CAP[c] for c in caveats if c in CAVEAT_TIER_CAP]
    if not caps:
        return None
    return min(caps, key=lambda t: TIER_ORDER[t])


def apply_cap(tier: str, caveats: Iterable[str]) -> str:
    """Lower `tier` to the ceiling the caveats allow. Never raises a tier."""
    cap = tier_cap(caveats)
    if cap is None:
        return tier
    if TIER_ORDER.get(tier, 0) <= TIER_ORDER[cap]:
        return tier
    return cap


def explain(caveats: Iterable[str]) -> List[str]:
    """Plain-language reason per caveat, for the report and the dashboard."""
    text = {
        CAVEAT_CI_CROSSES_ZERO:
            "the confidence interval includes zero, so the effect is not "
            "distinguishable from no effect at all",
        CAVEAT_NOT_FAMILY_SIGNIFICANT:
            "several hypotheses were scanned at once; this one does not survive "
            "the correction for that, so it may be the best of a noisy set",
        CAVEAT_DEGENERATE_SWEEP:
            "the swept variable barely varies, so the sweep cannot measure it",
        CAVEAT_IDENTICAL_THRESHOLDS:
            "two or more swept thresholds select the identical trades, so the "
            "sweep reports fewer real comparisons than it appears to",
        CAVEAT_EPOCH_BREAK:
            "the sample spans a production-config change, so this compares two "
            "different strategies as if they were one",
        CAVEAT_EPOCH_INCONSISTENT:
            "the effect points one way before the production-config change and "
            "the other way after it, so the pooled result is an average of two "
            "contradictory findings",
        CAVEAT_CAPACITY_BOUND:
            "trades were removed from days the daily cap was binding; in "
            "reality the freed slot would have been refilled, so the "
            "counterfactual flatters the hypothesis",
        CAVEAT_INERT_COUNTERFACTUAL:
            "the counterfactual removes no trades, so it measures nothing",
    }
    return [text[c] for c in caveats if c in text]
