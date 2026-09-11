"""multibagger_overlay_experiment.py — READ-ONLY shadow experiment.

Compares four candidate-selection arms prospectively, using the EXISTING
outcome engine (`outcome_store` cohorts + `outcome_report` aggregation):

    A  swing_baseline        current Swing Screener universe, no overlay
    B  + fundamental         A filtered by the multibagger fundamental overlay
    C  + trend template      A filtered by a Minervini-style trend template
    D  + trend + VCP         C additionally requiring a VCP contraction

WHAT THIS MODULE IS NOT
-----------------------
It is **advisory / shadow-only**. It is deliberately NOT imported by any
production path and it cannot change what the live system trades. It does not
touch VIVEK, OUR, Conviction V2, ICS, the entry engine, the live strategy or
any production configuration. Nothing here is a production gate.

THRESHOLDS ARE HYPOTHESES, NOT FACTS
------------------------------------
Every numeric threshold below carries an explicit `source` and `validated=False`.
They originate from a third-party report and from published trading literature;
none has been validated on THIS universe. The entire purpose of the experiment
is to test them. Treating them as truths would risk excluding exactly the
companies the system exists to discover -- which is why arm-by-arm FALSE
NEGATIVE accounting (`false_negatives()`) is a first-class output, not an extra.

MISSING DATA IS NOT A PASS
--------------------------
Checks are three-valued: PASS / FAIL / UNKNOWN. A symbol whose fundamentals
cannot be fetched is excluded as `insufficient_data`, never silently passed and
never counted as a genuine fundamental rejection. This mirrors the research
brain's rule that UNAVAILABLE is not PASS.
"""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import outcome_report as report
import outcome_store as store

# ── governance constants ───────────────────────────────────────────────────
ADVISORY_ONLY = True
PRODUCTION_EFFECT = "NONE"
EXPERIMENT_VERSION = "overlay-shadow-1"

ARM_A = "overlay_a_swing_baseline"
ARM_B = "overlay_b_fundamental"
ARM_C = "overlay_c_trend_template"
ARM_D = "overlay_d_trend_vcp"
ARMS = (ARM_A, ARM_B, ARM_C, ARM_D)

ARM_LABELS = {
    ARM_A: "A. Swing baseline (no overlay)",
    ARM_B: "B. + fundamental multibagger overlay",
    ARM_C: "C. + trend-template overlay",
    ARM_D: "D. + trend-template + VCP overlay",
}

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"

# Outcome thresholds already implemented by the outcome engine.
LADDER = (30, 40, 50, 100, 200, 300)


# ── threshold hypotheses (NOT established facts) ───────────────────────────
@dataclass(frozen=True)
class ThresholdHypothesis:
    """A proposed screening threshold awaiting validation on OUR universe.

    `validated` is hard-wired False. Nothing in this module may promote a
    hypothesis to a fact; only measured outcomes can justify that, and that
    decision belongs to a human.
    """
    key: str
    field: str
    op: str                      # ">=" or "<="
    value: float
    source: str
    rationale: str
    computable: bool             # can it be computed from data we ACTUALLY have?
    unavailable_reason: str = ""

    @property
    def validated(self) -> bool:
        return False

    def check(self, data: Dict[str, Any]) -> Tuple[str, Optional[float]]:
        if not self.computable:
            return UNKNOWN, None
        raw = data.get(self.field)
        if raw is None:
            return UNKNOWN, None
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return UNKNOWN, None
        if val != val:                                   # NaN
            return UNKNOWN, None
        ok = val >= self.value if self.op == ">=" else val <= self.value
        return (PASS if ok else FAIL), val


# Proposed by the third-party quantitative report (2026-09). Recorded verbatim
# so the experiment tests THEIR numbers rather than numbers chosen to flatter
# the result. All five gates became computable on 2026-09-10, when genuine
# 3-year revenue/profit CAGRs were derived from annual income statements.
FUNDAMENTAL_HYPOTHESES: Tuple[ThresholdHypothesis, ...] = (
    ThresholdHypothesis(
        key="revenue_cagr_3y", field="revenue_cagr_3y", op=">=", value=15.0,
        source="gemini_report_2026_09",
        rationale="proposed 15-25% sustained topline compounding",
        computable=True),
    ThresholdHypothesis(
        key="profit_cagr_3y", field="profit_cagr_3y", op=">=", value=15.0,
        source="gemini_report_2026_09",
        rationale="proposed 15-25% sustained bottom-line compounding",
        computable=True),
    ThresholdHypothesis(
        key="roe", field="roe_effective", op=">=", value=15.0,
        source="gemini_report_2026_09",
        rationale="proposed ROE > 15-20% as a quality proxy; reads "
                  "roe_effective so symbols whose yfinance payload omits "
                  "returnOnEquity are evaluated rather than silently dropped",
        computable=True),
    ThresholdHypothesis(
        key="roce", field="roce", op=">=", value=15.0,
        source="gemini_report_2026_09",
        rationale="proposed ROCE > 15-20% as a capital-efficiency proxy",
        computable=True),
    ThresholdHypothesis(
        key="debt_to_equity", field="debt_to_equity_ratio", op="<=", value=0.54,
        source="gemini_report_2026_09",
        rationale="proposed D/E < 0.54 leverage ceiling; reads "
                  "debt_to_equity_ratio because yfinance's raw debtToEquity is "
                  "a percentage (195.0 = 1.95x) and 0.54 is a ratio",
        computable=True),
)

# Minervini trend template. Published literature, still a hypothesis HERE.
TREND_HYPOTHESES: Tuple[ThresholdHypothesis, ...] = (
    ThresholdHypothesis(
        key="price_above_sma150", field="price_over_sma150_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="price above the 150-day SMA", computable=True),
    ThresholdHypothesis(
        key="price_above_sma200", field="price_over_sma200_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="price above the 200-day SMA", computable=True),
    ThresholdHypothesis(
        key="sma150_above_sma200", field="sma150_over_sma200_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="150-day SMA above the 200-day SMA", computable=True),
    ThresholdHypothesis(
        key="sma200_trending_up", field="sma200_slope_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="200-day SMA rising over roughly one month", computable=True),
    ThresholdHypothesis(
        key="sma50_above_others", field="sma50_over_sma150_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="50-day SMA above the 150- and 200-day SMAs", computable=True),
    ThresholdHypothesis(
        key="price_above_sma50", field="price_over_sma50_pct", op=">=", value=0.0,
        source="minervini_trend_template",
        rationale="price above the 50-day SMA", computable=True),
    ThresholdHypothesis(
        key="above_52w_low", field="pct_above_52w_low", op=">=", value=30.0,
        source="minervini_trend_template",
        rationale="at least 30% above the 52-week low", computable=True),
    ThresholdHypothesis(
        key="near_52w_high", field="pct_below_52w_high", op="<=", value=25.0,
        source="minervini_trend_template",
        rationale="within 25% of the 52-week high", computable=True),
    ThresholdHypothesis(
        key="rs_rank", field="rs_percentile", op=">=", value=70.0,
        source="minervini_trend_template",
        rationale="relative-strength rank in the top 30% of the universe",
        computable=True),
)

HYPOTHESIS_SETS = {
    "fundamental": FUNDAMENTAL_HYPOTHESES,
    "trend": TREND_HYPOTHESES,
}

# Only the gates we can actually evaluate today.
#
# As of 2026-09-10 all five proposed fundamental gates are computable:
# `fetch._compute_growth_cagr` derives genuine 3-year revenue and profit CAGRs
# from four audited annual income statements. The subset therefore now equals
# the full proposal, and `computable_subset` mode is identical to `strict`.
#
# The two modes are deliberately KEPT rather than collapsed, because the
# distinction is structural, not cosmetic: if a future gate is added that this
# repo cannot compute, the subset must once again diverge and be reported under
# its own label so a reader never mistakes a degraded proxy for a test of the
# original proposal.
FUNDAMENTAL_COMPUTABLE_SUBSET: Tuple[ThresholdHypothesis, ...] = tuple(
    h for h in FUNDAMENTAL_HYPOTHESES if h.computable)

FUNDAMENTAL_MODES = {
    "strict": FUNDAMENTAL_HYPOTHESES,
    "computable_subset": FUNDAMENTAL_COMPUTABLE_SUBSET,
}


def fundamental_mode_note(mode: str) -> str:
    missing = len(FUNDAMENTAL_HYPOTHESES) - len(FUNDAMENTAL_COMPUTABLE_SUBSET)
    if mode == "strict":
        if missing == 0:
            return ("full proposal (%d gates); all are computable, so this arm "
                    "excludes a symbol only when that symbol's own data is "
                    "missing" % len(FUNDAMENTAL_HYPOTHESES))
        return ("full proposal (%d gates); %d are not computable today, so this "
                "arm currently excludes everything as insufficient_data"
                % (len(FUNDAMENTAL_HYPOTHESES), missing))
    if missing == 0:
        return ("identical to strict -- all %d proposed gates are computable, "
                "so no proxy is in use" % len(FUNDAMENTAL_HYPOTHESES))
    return ("DEGRADED PROXY -- only the %d computable gates (%s). This is NOT "
            "the proposed overlay and must not be reported as validating it."
            % (len(FUNDAMENTAL_COMPUTABLE_SUBSET),
               ", ".join(h.key for h in FUNDAMENTAL_COMPUTABLE_SUBSET)))


def unvalidated_hypotheses() -> List[Dict[str, Any]]:
    """Every threshold this experiment uses, with provenance. All unvalidated."""
    out = []
    for group, hyps in HYPOTHESIS_SETS.items():
        for h in hyps:
            d = asdict(h)
            d.update(group=group, validated=False)
            out.append(d)
    return out


def uncomputable_hypotheses() -> List[Dict[str, Any]]:
    """Thresholds that cannot be evaluated with the data we currently hold."""
    return [h for h in unvalidated_hypotheses() if not h["computable"]]


# ── overlay evaluation ─────────────────────────────────────────────────────
@dataclass(frozen=True)
class CheckResult:
    key: str
    verdict: str
    value: Optional[float]
    threshold: float
    op: str
    source: str


@dataclass
class OverlayVerdict:
    """Outcome of applying one overlay to one symbol."""
    symbol: str
    overlay: str
    included: bool
    checks: List[CheckResult] = field(default_factory=list)
    reason: str = ""

    @property
    def unknown_count(self) -> int:
        return sum(1 for c in self.checks if c.verdict == UNKNOWN)

    @property
    def failed_keys(self) -> List[str]:
        return [c.key for c in self.checks if c.verdict == FAIL]

    @property
    def insufficient_data(self) -> bool:
        """Excluded only because inputs were missing -- NOT a real rejection."""
        return not self.included and self.unknown_count > 0 and not self.failed_keys

    def to_dict(self) -> Dict[str, Any]:
        return {"symbol": self.symbol, "overlay": self.overlay,
                "included": self.included, "reason": self.reason,
                "unknown_count": self.unknown_count,
                "failed": self.failed_keys,
                "insufficient_data": self.insufficient_data,
                "checks": [asdict(c) for c in self.checks]}


def apply_hypotheses(symbol: str, data: Dict[str, Any],
                     hypotheses: Sequence[ThresholdHypothesis],
                     overlay: str) -> OverlayVerdict:
    """Apply a hypothesis set to one symbol.

    UNKNOWN is never a pass. A symbol is included only when every COMPUTABLE
    check passes and nothing is unknown.
    """
    checks: List[CheckResult] = []
    for h in hypotheses:
        verdict, val = h.check(data)
        checks.append(CheckResult(h.key, verdict, val, h.value, h.op, h.source))

    failed = [c.key for c in checks if c.verdict == FAIL]
    unknown = [c.key for c in checks if c.verdict == UNKNOWN]
    included = not failed and not unknown
    if failed:
        reason = "failed: %s" % ", ".join(failed)
    elif unknown:
        reason = "insufficient data: %s" % ", ".join(unknown)
    else:
        reason = "all %d checks passed" % len(checks)
    return OverlayVerdict(symbol, overlay, included, checks, reason)


# ── feature construction (read-only; no production module is mutated) ──────
def trend_features(df, rs_percentile: Optional[float] = None) -> Dict[str, Any]:
    """Derive Minervini trend-template inputs from a daily OHLCV frame.

    Computed locally on a COPY. `technical.py` is not modified -- it has no
    150-day SMA and no MA-alignment helper, and adding one there would be a
    production change this experiment is not permitted to make.
    """
    if df is None or len(df) < 200:
        return {}
    close = df["Close"]
    try:
        sma50 = float(close.rolling(50).mean().iloc[-1])
        sma150_s = close.rolling(150).mean()
        sma150 = float(sma150_s.iloc[-1])
        sma200_s = close.rolling(200).mean()
        sma200 = float(sma200_s.iloc[-1])
        price = float(close.iloc[-1])
        prior = float(sma200_s.iloc[-22]) if len(sma200_s) >= 22 else sma200
        hi52 = float(close.tail(252).max())
        lo52 = float(close.tail(252).min())
    except (IndexError, ValueError, TypeError):
        return {}
    if not all(x == x for x in (sma50, sma150, sma200, price, hi52, lo52)):
        return {}
    if lo52 <= 0 or hi52 <= 0 or sma150 <= 0 or sma200 <= 0 or sma50 <= 0:
        return {}

    return {
        "price": price,
        "price_over_sma50_pct": (price - sma50) / sma50 * 100,
        "price_over_sma150_pct": (price - sma150) / sma150 * 100,
        "price_over_sma200_pct": (price - sma200) / sma200 * 100,
        "sma150_over_sma200_pct": (sma150 - sma200) / sma200 * 100,
        "sma50_over_sma150_pct": (sma50 - sma150) / sma150 * 100,
        "sma200_slope_pct": (sma200 - prior) / prior * 100 if prior else None,
        "pct_above_52w_low": (price - lo52) / lo52 * 100,
        "pct_below_52w_high": (hi52 - price) / hi52 * 100,
        "rs_percentile": rs_percentile,
    }


def rs_percentiles(rs_by_symbol: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    """Rank relative strength across the evaluated universe (0-100).

    Minervini's "RS rating >= 70" is a cross-sectional percentile, so it cannot
    be derived from one symbol alone. Symbols with no RS value stay None and
    will register as UNKNOWN rather than being ranked last (which would be an
    invented pessimistic value).
    """
    vals = sorted(v for v in rs_by_symbol.values() if v is not None)
    n = len(vals)
    if n == 0:
        return {s: None for s in rs_by_symbol}
    out: Dict[str, Optional[float]] = {}
    for sym, v in rs_by_symbol.items():
        if v is None:
            out[sym] = None
            continue
        below = sum(1 for x in vals if x < v)
        out[sym] = round(100.0 * below / n, 2)
    return out


def evaluate_vcp(symbol: str, df_daily, df_weekly) -> OverlayVerdict:
    """Arm D's extra requirement, delegated to the EXISTING pattern engine.

    Reuses `patterns.stage.StageAnalyzer` and `patterns.vcp.VCPPattern` rather
    than reimplementing them -- a genuine VCP detector with stage gating already
    exists in this repo.
    """
    try:
        from patterns.stage import StageAnalyzer
        from patterns.vcp import VCPPattern
    except ImportError as exc:
        v = OverlayVerdict(symbol, "vcp", False,
                           [CheckResult("vcp", UNKNOWN, None, 1.0, ">=",
                                        "patterns.vcp")],
                           reason="pattern engine unavailable: %s" % exc)
        return v

    try:
        stage = StageAnalyzer.analyse(df_weekly).get("stage", 0)
        res = VCPPattern().detect(df_daily, df_weekly, stage)
        detected = bool(getattr(res, "detected", False))
    except Exception as exc:                                  # noqa: BLE001
        return OverlayVerdict(symbol, "vcp", False,
                              [CheckResult("vcp", UNKNOWN, None, 1.0, ">=",
                                           "patterns.vcp")],
                              reason="VCP detection error: %s" % exc)

    verdict = PASS if detected else FAIL
    return OverlayVerdict(
        symbol, "vcp", detected,
        [CheckResult("vcp_stage2_contraction", verdict,
                     float(stage), 2.0, ">=", "patterns.vcp")],
        reason="VCP %s (stage %s)" % ("detected" if detected else "absent", stage))


# ── arm assignment ─────────────────────────────────────────────────────────
def assign_arms(symbol: str, *, fundamentals: Optional[Dict[str, Any]] = None,
                trend: Optional[Dict[str, Any]] = None,
                vcp: Optional[OverlayVerdict] = None,
                fundamental_mode: str = "strict") -> Dict[str, OverlayVerdict]:
    """Classify one baseline symbol into all four arms.

    Arm A always includes the symbol -- it IS the unfiltered baseline. That is
    what makes false-negative accounting possible: A retains everything the
    overlays throw away.

    `fundamental_mode` selects the strict proposal or the clearly-labelled
    computable subset; the choice is recorded on the verdict so a degraded run
    can never be read as a test of the full proposal.
    """
    if fundamental_mode not in FUNDAMENTAL_MODES:
        raise ValueError("unknown fundamental_mode %r (expected one of %s)"
                         % (fundamental_mode, sorted(FUNDAMENTAL_MODES)))

    a = OverlayVerdict(symbol, ARM_A, True, [], "baseline: no overlay applied")
    b = apply_hypotheses(symbol, fundamentals or {},
                         FUNDAMENTAL_MODES[fundamental_mode], ARM_B)
    b.reason = "[%s] %s" % (fundamental_mode, b.reason)
    c = apply_hypotheses(symbol, trend or {}, TREND_HYPOTHESES, ARM_C)

    if not c.included:
        d = OverlayVerdict(symbol, ARM_D, False, list(c.checks),
                           "trend template not met (VCP not evaluated)")
    elif vcp is None:
        d = OverlayVerdict(symbol, ARM_D, False,
                           list(c.checks) + [CheckResult("vcp", UNKNOWN, None,
                                                         1.0, ">=", "patterns.vcp")],
                           "VCP not evaluated")
    else:
        d = OverlayVerdict(symbol, ARM_D, bool(vcp.included),
                           list(c.checks) + list(vcp.checks),
                           "trend template met; %s" % vcp.reason)
    return {ARM_A: a, ARM_B: b, ARM_C: c, ARM_D: d}


def coverage(verdicts_by_symbol: Dict[str, Dict[str, OverlayVerdict]]) -> Dict[str, Any]:
    """Universe coverage per arm, separating real rejections from missing data."""
    total = len(verdicts_by_symbol)
    out: Dict[str, Any] = {"universe": total, "arms": {}}
    for arm in ARMS:
        vs = [v[arm] for v in verdicts_by_symbol.values() if arm in v]
        kept = [v for v in vs if v.included]
        nodata = [v for v in vs if v.insufficient_data]
        out["arms"][arm] = {
            "label": ARM_LABELS[arm],
            "retained": len(kept),
            "excluded": len(vs) - len(kept),
            "excluded_insufficient_data": len(nodata),
            "excluded_genuine": len(vs) - len(kept) - len(nodata),
            "coverage_pct": round(100.0 * len(kept) / total, 2) if total else None,
        }
    return out


# ── recording into the existing outcome engine ─────────────────────────────
def record_arm_snapshots(db_path: str = store.DEFAULT_DB, *,
                         snapshot_date: str,
                         verdicts_by_symbol: Dict[str, Dict[str, OverlayVerdict]],
                         entry_prices: Optional[Dict[str, float]] = None,
                         dry_run: bool = True) -> Dict[str, Any]:
    """Register each arm as its own cohort in the EXISTING outcome store.

    The store's UNIQUE(snapshot_date, symbol, cohort) constraint means one
    symbol can sit in several arms on the same date, which is exactly what an
    overlay comparison needs.

    `dry_run=True` by default: this returns what WOULD be written without
    touching the database, so the experiment cannot accidentally pollute live
    cohorts (`control`, `morning_engine`, `radar_top10`, `radar_selection_v2`).
    """
    entry_prices = entry_prices or {}
    planned: List[Dict[str, Any]] = []
    for symbol, arms in sorted(verdicts_by_symbol.items()):
        for arm, verdict in arms.items():
            if not verdict.included:
                continue
            planned.append({
                "snapshot_date": snapshot_date, "symbol": symbol, "cohort": arm,
                "entry_price": entry_prices.get(symbol),
                "meta_json": {"experiment": EXPERIMENT_VERSION,
                              "advisory_only": ADVISORY_ONLY,
                              "production_effect": PRODUCTION_EFFECT,
                              "overlay": verdict.to_dict()},
            })
    if dry_run:
        return {"dry_run": True, "would_insert": len(planned), "rows": planned}

    ids = []
    for row in planned:
        meta = row.pop("meta_json")
        ids.append(store.insert_snapshot(db_path, meta_json=json.dumps(meta), **row))
    return {"dry_run": False, "inserted": len(ids), "snapshot_ids": ids}


# ── evaluation against the existing outcome engine ─────────────────────────
def arm_stats(db_path: str = store.DEFAULT_DB, *, horizon_days: int,
              arms: Sequence[str] = ARMS) -> Dict[str, Any]:
    """Per-arm outcome statistics, delegated to the existing report layer."""
    return {arm: report.cohort_stats(db_path, cohort=arm,
                                     horizon_days=horizon_days)
            for arm in arms}


def _returns_by_symbol(db_path: str, cohort: str, horizon_days: int
                       ) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for r in store.get_outcome_rows(db_path, cohort=cohort,
                                    horizon_days=horizon_days):
        val, sym = r.get("return_pct"), r.get("symbol")
        if sym and isinstance(val, (int, float)) and val == val:
            out[sym] = float(val)
    return out


def false_negatives(db_path: str = store.DEFAULT_DB, *, horizon_days: int,
                    overlay_arm: str, baseline_arm: str = ARM_A,
                    thresholds: Sequence[int] = LADDER) -> Dict[str, Any]:
    """Winners the overlay THREW AWAY.

    This is the experiment's most important output. An overlay that improves
    hit rate while discarding most of the winners has not made the system
    better -- it has made it smaller. Reported per threshold so a filter that
    only sacrifices marginal +30% names is distinguishable from one that
    discards the +100% names the platform exists to find.
    """
    base = _returns_by_symbol(db_path, baseline_arm, horizon_days)
    kept = set(_returns_by_symbol(db_path, overlay_arm, horizon_days))
    dropped = {s: v for s, v in base.items() if s not in kept}

    per_threshold = {}
    for t in thresholds:
        base_win = {s for s, v in base.items() if v >= t}
        missed = sorted(base_win & set(dropped))
        per_threshold[t] = {
            "baseline_winners": len(base_win),
            "missed_by_overlay": len(missed),
            "retained": len(base_win) - len(missed),
            "miss_rate_pct": (round(100.0 * len(missed) / len(base_win), 2)
                              if base_win else None),
            "missed_symbols": missed[:25],
        }

    dropped_rets = list(dropped.values())
    kept_rets = [v for s, v in base.items() if s in kept]
    return {
        "baseline_arm": baseline_arm, "overlay_arm": overlay_arm,
        "horizon_days": horizon_days,
        "baseline_n": len(base), "overlay_n": len(kept),
        "dropped_n": len(dropped),
        "dropped_median_return": (round(statistics.median(dropped_rets), 2)
                                  if dropped_rets else None),
        "kept_median_return": (round(statistics.median(kept_rets), 2)
                               if kept_rets else None),
        "per_threshold": per_threshold,
    }


def time_to_outcome(db_path: str = store.DEFAULT_DB, *, cohort: str,
                    thresholds: Sequence[int] = LADDER) -> Dict[str, Any]:
    """How LONG each threshold took to hit, per arm.

    The outcome engine stores one row per (snapshot, horizon), so the earliest
    horizon whose return clears a threshold is a genuine time-to-outcome
    measurement rather than a restatement of the horizon grid.

    A name that never clears a threshold contributes to `never_hit`, not to the
    median -- otherwise an overlay that hits slowly would look identical to one
    that never hits at all.
    """
    rows = store.get_outcome_rows(db_path, cohort=cohort)
    by_symbol: Dict[str, List[Tuple[int, float]]] = {}
    for r in rows:
        sym, hz, ret = r.get("symbol"), r.get("horizon_days"), r.get("return_pct")
        if not sym or hz is None:
            continue
        if isinstance(ret, (int, float)) and ret == ret:
            by_symbol.setdefault(sym, []).append((int(hz), float(ret)))

    out: Dict[int, Dict[str, Any]] = {}
    for t in thresholds:
        first_days: List[int] = []
        never = 0
        for sym, points in by_symbol.items():
            hit = [hz for hz, ret in sorted(points) if ret >= t]
            if hit:
                first_days.append(hit[0])
            else:
                never += 1
        out[t] = {
            "n_hit": len(first_days),
            "never_hit": never,
            "median_days_to_hit": (round(statistics.median(first_days), 1)
                                   if first_days else None),
            "fastest_days": min(first_days) if first_days else None,
            "slowest_days": max(first_days) if first_days else None,
        }
    return {"cohort": cohort, "symbols": len(by_symbol), "per_threshold": out}


def db_coverage(db_path: str = store.DEFAULT_DB, *, horizon_days: int,
                arms: Sequence[str] = ARMS,
                baseline_arm: str = ARM_A) -> Dict[str, Any]:
    """Universe coverage measured from what was actually RECORDED.

    `coverage()` reports the intended filter effect at classification time;
    this reports the realised effect in the store, which is what the outcome
    comparison is actually computed over.
    """
    base = set(_returns_by_symbol(db_path, baseline_arm, horizon_days))
    out: Dict[str, Any] = {"baseline_arm": baseline_arm,
                           "baseline_n": len(base), "arms": {}}
    for arm in arms:
        kept = set(_returns_by_symbol(db_path, arm, horizon_days))
        out["arms"][arm] = {
            "label": ARM_LABELS[arm],
            "retained": len(kept),
            "dropped_vs_baseline": len(base - kept),
            "coverage_pct": (round(100.0 * len(kept) / len(base), 2)
                             if base else None),
        }
    return out


def compare_arms(db_path: str = store.DEFAULT_DB, *, horizon_days: int,
                 arms: Sequence[str] = ARMS) -> Dict[str, Any]:
    """Full read-only comparison: stats + coverage cost + false negatives."""
    stats = arm_stats(db_path, horizon_days=horizon_days, arms=arms)
    fns = {arm: false_negatives(db_path, horizon_days=horizon_days,
                                overlay_arm=arm)
           for arm in arms if arm != ARM_A}
    return {
        "experiment": EXPERIMENT_VERSION,
        "advisory_only": ADVISORY_ONLY,
        "production_effect": PRODUCTION_EFFECT,
        "horizon_days": horizon_days,
        "arms": stats,
        "coverage": db_coverage(db_path, horizon_days=horizon_days, arms=arms),
        "time_to_outcome": {arm: time_to_outcome(db_path, cohort=arm)
                            for arm in arms},
        "false_negatives": fns,
        "thresholds_unvalidated": len(unvalidated_hypotheses()),
        "thresholds_uncomputable": [h["key"] for h in uncomputable_hypotheses()],
        "verdict": "SHADOW_ONLY -- no production effect",
    }


# ── presentation ───────────────────────────────────────────────────────────
def _pct(v: Optional[float]) -> str:
    """Format a value that is ALREADY a percentage (e.g. return_pct)."""
    return "n/a" if v is None else "%.1f%%" % v


def _rate(v: Optional[float]) -> str:
    """Format a rate that is a FRACTION in 0..1 (what `outcome_report._rate`
    returns) -- these must be scaled, unlike return_pct which is already a
    percentage. Mixing the two silently under-reports hit rates by 100x."""
    return "n/a" if v is None else "%.1f%%" % (v * 100.0)


def format_comparison(cmp: Dict[str, Any]) -> str:
    L: List[str] = []
    L.append("=" * 78)
    L.append(" MULTIBAGGER OVERLAY — SHADOW EXPERIMENT (advisory only)")
    L.append("=" * 78)
    L.append(" horizon: %s days" % cmp["horizon_days"])
    L.append(" EVIDENCE   : SHADOW / PROSPECTIVE")
    L.append(" ACTION     : NONE (comparison only)")
    L.append(" PRODUCTION : %s" % cmp["production_effect"])

    L.append("")
    L.append(" OUTCOME LADDER")
    L.append(" " + "-" * 75)
    L.append(" %-24s %4s %6s %6s %6s %6s %6s %6s" %
             ("ARM", "N", ">=30", ">=40", ">=50", ">=100", ">=200", ">=300"))
    for arm in ARMS:
        s = cmp["arms"].get(arm)
        if not s:
            continue
        L.append(" %-24s %4d %6s %6s %6s %6s %6s %6s"
                 % (ARM_LABELS[arm][:24], s["measured"], _rate(s["rate_30"]),
                    _rate(s["rate_40"]), _rate(s["rate_50"]),
                    _rate(s["rate_100"]), _rate(s["rate_200"]),
                    _rate(s["rate_300"])))

    L.append("")
    L.append(" RETURN & DRAWDOWN")
    L.append(" " + "-" * 75)
    L.append(" %-26s %10s %12s %12s" %
             ("ARM", "median", "avg max DD", "worst DD"))
    for arm in ARMS:
        s = cmp["arms"].get(arm)
        if not s:
            continue
        L.append(" %-26s %10s %12s %12s"
                 % (ARM_LABELS[arm][:26], _pct(s["median_return"]),
                    _pct(s["avg_max_drawdown"]), _pct(s["worst_max_drawdown"])))

    cov = cmp.get("coverage", {})
    L.append("")
    L.append(" UNIVERSE COVERAGE (vs baseline n=%s)" % cov.get("baseline_n"))
    L.append(" " + "-" * 75)
    for arm in ARMS:
        c = cov.get("arms", {}).get(arm)
        if not c:
            continue
        L.append(" %-26s retained %4d   dropped %4d   coverage %s"
                 % (ARM_LABELS[arm][:26], c["retained"],
                    c["dropped_vs_baseline"], _pct(c["coverage_pct"])))

    L.append("")
    L.append(" TIME TO OUTCOME (median days to first hit)")
    L.append(" " + "-" * 75)
    L.append(" %-26s %10s %10s %10s" % ("ARM", ">=30%", ">=100%", "never>=30"))
    for arm in ARMS:
        t = cmp.get("time_to_outcome", {}).get(arm, {}).get("per_threshold", {})
        if not t:
            continue
        d30, d100 = t.get(30, {}), t.get(100, {})
        L.append(" %-26s %10s %10s %10s"
                 % (ARM_LABELS[arm][:26],
                    d30.get("median_days_to_hit") or "n/a",
                    d100.get("median_days_to_hit") or "n/a",
                    d30.get("never_hit", "n/a")))

    L.append("")
    L.append(" FALSE NEGATIVES (winners discarded by each overlay)")
    L.append(" " + "-" * 75)
    for arm, fn in cmp["false_negatives"].items():
        L.append(" %s" % ARM_LABELS[arm])
        L.append("   kept %d of %d baseline names   |   dropped median %s vs kept %s"
                 % (fn["overlay_n"], fn["baseline_n"],
                    _pct(fn["dropped_median_return"]),
                    _pct(fn["kept_median_return"])))
        for t in (30, 50, 100, 200):
            d = fn["per_threshold"].get(t, {})
            L.append("   >=%3d%%: missed %s of %s winners (%s)"
                     % (t, d.get("missed_by_overlay"), d.get("baseline_winners"),
                        _pct(d.get("miss_rate_pct"))))

    L.append("")
    L.append(" THRESHOLD STATUS")
    L.append(" " + "-" * 75)
    L.append("   %d thresholds in use, ALL unvalidated on this universe"
             % cmp["thresholds_unvalidated"])
    if cmp["thresholds_uncomputable"]:
        L.append("   NOT COMPUTABLE with current data: %s"
                 % ", ".join(cmp["thresholds_uncomputable"]))
    L.append("")
    L.append(" These thresholds are HYPOTHESES. They are being tested, not applied.")
    L.append("=" * 78)
    return "\n".join(L)


if __name__ == "__main__":                                   # pragma: no cover
    import sys
    horizon = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    print(format_comparison(compare_arms(horizon_days=horizon)))
