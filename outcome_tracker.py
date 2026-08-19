"""outcome_tracker.py — the forward-validation (outcome) engine.

TELEMETRY ONLY. This module:
  1. Takes an immutable *snapshot* of the current recommendations (Radar Top-10 /
     Conviction V2 / ResearchProfile) at time T, plus a market-cap-matched control.
  2. Later computes *forward outcomes* (returns / threshold hits / drawdown) for each
     snapshot across fixed horizons as future prices arrive.
  3. Caches benchmark index closes (Nifty / Midcap) for later comparison.

Hard guarantees (do not weaken):
  * It READS the existing scores (multibagger_radar_score, ResearchProfile TS answers)
    and stores them verbatim. It NEVER computes or modifies any trading score.
  * Snapshots are recorded strictly AFTER scoring has happened, so nothing here can
    feed back into Discovery / Conviction / TS / VIVEK / portfolio sizing.
  * Kronos state is recorded as METADATA ONLY. It never alters conviction.
  * No stored outcome is ever used to auto-optimise any model. This is measurement,
    kept structurally separate from the strategy.

All network / scoring access goes through *injectable providers* so the engine is
unit-testable with zero network. Defaults lazily import the real services.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import outcome_store as store

# ── configuration ───────────────────────────────────────────────────────────
HORIZONS: Sequence[int] = (30, 90, 180, 365, 730)          # forward windows (days)
# Cumulative return-% hit thresholds (>= t). The system's success bar is NOT 2x:
# a +30–50% forward return is already a meaningful win, so +40 is tracked as a
# first-class threshold alongside the 2x+/3x+ (multibagger) buckets.
THRESHOLDS: Sequence[int] = (30, 40, 50, 100, 200, 300)     # return % hit thresholds (>=)

# ── Forward-return outcome ladder (mutually-exclusive distribution bands) ─────
# A recommendation is judged by WHERE its forward return lands, not only on the
# 2x (+100%) bucket. Bands are [low, high): low inclusive, high exclusive, so a
# +40.0% return is a "strong_win" (40–50) and a +30.0% is a "good_win" (30–40).
# `low=None` = open below (losses); `high=None` = open above (300%+). Ordered
# worst→best. The 2x+/3x+ bands are PRESERVED as the "multibagger" outcomes —
# they are the exceptional result, not the minimum bar for a successful pick.
DISTRIBUTION_BANDS: Sequence[Tuple[str, Optional[float], Optional[float], str]] = (
    ("loss",         None,    0.0,  "❌ Loss"),
    ("flat",          0.0,   20.0,  "⚪ Weak / no meaningful win"),
    ("positive",     20.0,   30.0,  "🟡 Positive"),
    ("good_win",     30.0,   40.0,  "🟢 Good win"),
    ("strong_win",   40.0,   50.0,  "🟢 Strong win"),
    ("major_winner", 50.0,  100.0,  "🔥 Major winner"),
    ("multibagger", 100.0,  200.0,  "💎 Multibagger / 2×+"),
    ("three_x",     200.0,  300.0,  "🚀 3×+"),
    ("exceptional", 300.0,   None,  "🚀🚀 Exceptional"),
)
DISTRIBUTION_BAND_KEYS: Sequence[str] = tuple(b[0] for b in DISTRIBUTION_BANDS)
DISTRIBUTION_BAND_LABELS: Dict[str, str] = {b[0]: b[3] for b in DISTRIBUTION_BANDS}
DISTRIBUTION_BAND_RANGES: Dict[str, Tuple[Optional[float], Optional[float]]] = {
    b[0]: (b[1], b[2]) for b in DISTRIBUTION_BANDS
}

# A "meaningful win" is +30% or better — the primary success measure. The 2x+
# (multibagger) bar is preserved as the exceptional, not the minimum, outcome.
MEANINGFUL_WIN_MIN_PCT = 30
MULTIBAGGER_MIN_PCT = 100

LARGE_CAP_MIN_CR = 20000.0     # ₹cr — large-cap floor
MID_CAP_MIN_CR = 5000.0        # ₹cr — mid-cap floor (below → small)

# Benchmark index symbols (yfinance-style; market_data handles the '^' path).
BENCHMARKS: Dict[str, str] = {"NIFTY": "^NSEI", "MIDCAP": "^NSEMDCP50"}

# How close (calendar days) a candle must sit to the target date to count as a
# fully-realised ("complete") window vs a data-truncated ("partial") one.
COMPLETE_TOLERANCE_DAYS = 7


# ── pure helpers (no network — fully unit-testable) ─────────────────────────
def classify_bucket(market_cap_cr: Optional[float]) -> str:
    """Market-cap bucket used for the size-matched control."""
    if market_cap_cr is None:
        return "unknown"
    if market_cap_cr >= LARGE_CAP_MIN_CR:
        return "large"
    if market_cap_cr >= MID_CAP_MIN_CR:
        return "mid"
    return "small"


def pct_return(entry: Optional[float], future: Optional[float]) -> Optional[float]:
    if entry is None or future is None:
        return None
    try:
        import math
        if not math.isfinite(entry) or not math.isfinite(future) or entry <= 0:
            return None
    except Exception:
        return None
    return round((future / entry - 1.0) * 100.0, 2)


def classify_thresholds(return_pct: Optional[float]) -> Dict[str, Optional[bool]]:
    """Map a return to boolean cumulative threshold hits (>= t). None return → all
    None (unknown)."""
    if return_pct is None:
        return {f"hit_{t}": None for t in THRESHOLDS}
    return {f"hit_{t}": bool(return_pct >= t) for t in THRESHOLDS}


def classify_distribution_bucket(return_pct: Optional[float]) -> Optional[str]:
    """Map a forward return to exactly ONE mutually-exclusive ladder band key.

    Bands are [low, high) (low inclusive, high exclusive) — see DISTRIBUTION_BANDS.
    Returns the band key (e.g. "good_win"); None return / non-finite → None
    (unknown / not measurable)."""
    if return_pct is None:
        return None
    try:
        import math
        if not math.isfinite(return_pct):
            return None
    except Exception:
        return None
    for key, low, high, _label in DISTRIBUTION_BANDS:
        if (low is None or return_pct >= low) and (high is None or return_pct < high):
            return key
    return None


def distribution_label(return_pct: Optional[float]) -> Optional[str]:
    """Human ladder label (e.g. "🟢 Good win") for a forward return, or None."""
    key = classify_distribution_bucket(return_pct)
    return DISTRIBUTION_BAND_LABELS.get(key) if key else None


def is_meaningful_win(return_pct: Optional[float]) -> Optional[bool]:
    """+30% or better = a meaningful win (the primary success bar). None → None."""
    if return_pct is None:
        return None
    try:
        import math
        if not math.isfinite(return_pct):
            return None
    except Exception:
        return None
    return bool(return_pct >= MEANINGFUL_WIN_MIN_PCT)


def _to_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    s = str(value)[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def price_on_or_before(df, target: date) -> Tuple[Optional[float], Optional[date]]:
    """Return (close, actual_date) for the last trading day on/before `target`.
    Returns (None, None) when the frame is empty or has no row on/before target."""
    if df is None or getattr(df, "empty", True):
        return None, None
    try:
        import pandas as pd
        df = df.sort_index()  # ensure ascending date order before positional selection
        idx = pd.to_datetime(df.index)
        d = idx.date  # numpy array of datetime.date
        mask = d <= target
        if not mask.any():
            return None, None
        sub = df[mask]
        # use the last VALID (non-NaN) close on/before target — a NaN close means
        # the session was halted/suspended and is treated as no price (so the caller
        # can classify it partial/missing_data rather than fabricating a NaN return).
        closes = pd.to_numeric(sub["Close"], errors="coerce").dropna()
        if closes.empty:
            return None, None
        actual = pd.to_datetime(closes.index[-1]).date()
        return float(closes.iloc[-1]), actual
    except Exception:
        return None, None


def max_drawdown_pct(df, start: date, end: date) -> Optional[float]:
    """Worst peak-to-trough close decline (%) within [start, end]. Negative or 0."""
    if df is None or getattr(df, "empty", True):
        return None
    try:
        import pandas as pd
        df = df.sort_index()  # cummax is only correct on an ascending index
        idx = pd.to_datetime(df.index)
        d = idx.date
        mask = (d >= start) & (d <= end)
        window = df[mask]
        closes = pd.to_numeric(window["Close"], errors="coerce").dropna()
        if len(closes) < 2:
            return 0.0
        running_peak = closes.cummax()
        dd = (closes / running_peak - 1.0) * 100.0
        return round(float(dd.min()), 2)
    except Exception:
        return None


def window_status(snapshot_date: date, target: date, as_of: date,
                  price: Optional[float], actual_date: Optional[date]) -> str:
    """Classify a horizon window:
      pending      — target date is in the future relative to as_of (not measurable).
      missing_data — window elapsed but no usable price on/before target.
      partial      — window elapsed, priced, but nearest candle is materially
                     (> COMPLETE_TOLERANCE_DAYS) before target (e.g. delisting/gap).
      complete     — window elapsed and priced within tolerance of target.
    """
    if target > as_of:
        return "pending"
    if price is None or actual_date is None:
        return "missing_data"
    if (target - actual_date).days > COMPLETE_TOLERANCE_DAYS:
        return "partial"
    return "complete"


# ── ResearchProfile → telemetry extraction (reads, never scores) ────────────
def _get(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _ts_telemetry(profile: Any) -> Tuple[Optional[float], Optional[int]]:
    """Derive (ts_score, ts_unknown_count) from a ResearchProfile.

    NOTE: the research agent deliberately produces NO numeric TS score — only
    YES/NO/UNKNOWN per question. `ts_score` here is a pure telemetry derivation
    (count of YES answers, 0-5); it is NOT a strategy score and is never fed back."""
    if profile is None:
        return None, None
    answers = _get(profile, "ts_answers") or []
    yes = unknown = 0
    for a in answers:
        ans = str(_get(a, "answer", "")).upper()
        if ans == "YES":
            yes += 1
        elif ans == "UNKNOWN":
            unknown += 1
    return float(yes), unknown


# ── default providers (lazy real-service imports) ───────────────────────────
def _default_radar(top_n: int) -> List[Any]:
    from services.multibagger_service import get_radar_candidates
    return get_radar_candidates(n=top_n)


def _default_prices(symbol: str, days: int) -> Tuple[Any, str]:
    from market_data import get_candles_with_source
    return get_candles_with_source(symbol, days=days)


def _default_fundamentals(symbol: str) -> Dict[str, Any]:
    from fetch import get_fundamentals
    return get_fundamentals(symbol)


def _default_kronos(symbol: str, df: Any) -> Dict[str, Any]:
    """Kronos is display-only and its weights are not wired here — record it as
    metadata ONLY so a later analysis can ask 'did Kronos-confirmed names
    outperform?' without ever contaminating the live recommendation."""
    return {"state": "unavailable", "score": None}


Provider = Callable[..., Any]


# ── snapshotting (immutable, post-scoring) ──────────────────────────────────
def snapshot_today(db_path: str = store.DEFAULT_DB, *, as_of: Optional[date] = None,
                   top_n: int = 10, cohort: str = "radar_top10",
                   radar_provider: Optional[Provider] = None,
                   price_provider: Optional[Provider] = None,
                   research_provider: Optional[Provider] = None,
                   kronos_provider: Optional[Provider] = None,
                   entry_lookback_days: int = 10) -> List[int]:
    """Record an immutable snapshot of the current top-N recommendations.

    Called AFTER scoring: it reads `get_radar_candidates` output (already scored)
    and stores it verbatim. Returns the list of snapshot_ids."""
    as_of = as_of or date.today()
    radar_provider = radar_provider or _default_radar
    price_provider = price_provider or _default_prices
    kronos_provider = kronos_provider or _default_kronos

    profiles = list(radar_provider(top_n))[:top_n]
    snapshot_ids: List[int] = []
    for rank, p in enumerate(profiles, start=1):
        symbol = _get(p, "symbol")
        if not symbol:
            continue
        mcap_cr = _get(p, "market_cap_cr")
        df, source = _safe_prices(price_provider, symbol, entry_lookback_days)
        entry_price, _ = price_on_or_before(df, as_of)
        research = research_provider(symbol) if research_provider else None
        ts_score, ts_unknown = _ts_telemetry(research)
        kron = kronos_provider(symbol, df) or {}
        sid = store.insert_snapshot(
            db_path,
            snapshot_date=as_of.isoformat(),
            symbol=symbol,
            cohort=cohort,
            rank=rank,
            conviction_score=_get(p, "multibagger_radar_score"),
            ts_score=ts_score,
            ts_unknown_count=ts_unknown,
            discovery_status=_get(p, "radar_classification"),
            research_profile_json=research if research is not None else None,
            kronos_state=kron.get("state", "unavailable"),
            kronos_score=kron.get("score"),
            market_cap_cr=mcap_cr,
            market_cap_bucket=classify_bucket(mcap_cr),
            sector=_get(p, "sector"),
            entry_price=entry_price,
            entry_price_source=source,
            meta_json={"our_score": _get(p, "our_score"),
                       "primary_theme": _get(p, "primary_theme"),
                       "scale_asymmetry": _get(p, "scale_asymmetry"),
                       "cyclicality": _get(p, "cyclicality"),
                       "multibagger_tier": _get(p, "multibagger_tier"),
                       "multibagger_section": _get(p, "multibagger_section"),
                       "transformation_count": _get(p, "transformation_count")},
        )
        snapshot_ids.append(sid)
    return snapshot_ids


def snapshot_control(db_path: str = store.DEFAULT_DB, *,
                     basket: Sequence[Dict[str, Any]], as_of: Optional[date] = None,
                     cohort: str = "control",
                     price_provider: Optional[Provider] = None,
                     entry_lookback_days: int = 10) -> List[int]:
    """Record a market-cap-matched control basket as immutable snapshots.

    `basket` items: {symbol, market_cap_cr, sector}. The engine only provides the
    *mechanism*; populating a genuinely size-matched basket is a data-availability
    task for the caller (documented in the implementation report)."""
    as_of = as_of or date.today()
    price_provider = price_provider or _default_prices
    ids: List[int] = []
    for item in basket:
        symbol = item.get("symbol")
        if not symbol:
            continue
        mcap_cr = item.get("market_cap_cr")
        df, source = _safe_prices(price_provider, symbol, entry_lookback_days)
        entry_price, _ = price_on_or_before(df, as_of)
        sid = store.insert_snapshot(
            db_path,
            snapshot_date=as_of.isoformat(),
            symbol=symbol,
            cohort=cohort,
            rank=None,
            market_cap_cr=mcap_cr,
            market_cap_bucket=classify_bucket(mcap_cr),
            sector=item.get("sector"),
            entry_price=entry_price,
            entry_price_source=source,
            meta_json={"control": True},
        )
        ids.append(sid)
    return ids


# ── research enrichment (fill-once; PIT-correct to the recommendation date) ──
def _default_research(symbol: str, max_publication_date: str) -> Any:
    """Run the LangGraph multibagger research agent with the disclosure evidence
    layer, point-in-time-capped to the recommendation date so only disclosures
    published on/before it are ever read."""
    from multibagger_research_agent import research_one
    return research_one(symbol, use_disclosures=True,
                        max_publication_date=max_publication_date,
                        use_cache=True, persist=True)


def attach_research(db_path: str = store.DEFAULT_DB, *, cohort: str = "radar_top10",
                    snapshot_date: Optional[str] = None,
                    research_provider: Optional[Provider] = None,
                    overwrite: bool = False) -> Dict[str, Any]:
    """Attach the ResearchProfile / TS1-TS5 telemetry to already-frozen snapshots.

    This is FILL-ONCE (see outcome_store.attach_research): it never mutates the
    frozen recommendation, only populates the research columns when empty. The
    research is point-in-time-capped to each snapshot's own recommendation date,
    so it reflects the qualitative state that produced the score even if attached
    slightly later. Returns a summary tally.

    Kept strictly telemetry: the ResearchProfile is stored for later explanation
    ('which TS patterns preceded the winners?') and never feeds back into scoring."""
    research_provider = research_provider or _default_research
    snaps = store.get_snapshots(db_path, cohort=cohort, snapshot_date=snapshot_date)
    summary = {"attached": 0, "skipped": 0, "failed": 0, "yes_total": 0,
               "unknown_total": 0, "per_symbol": {}}
    for snap in snaps:
        if snap.get("research_profile_json") is not None and not overwrite:
            summary["skipped"] += 1
            continue
        symbol = snap["symbol"]
        try:
            profile = research_provider(symbol, snap["snapshot_date"])
        except Exception as exc:  # never let one bad name abort the batch
            summary["failed"] += 1
            summary["per_symbol"][symbol] = f"error: {exc}"
            continue
        ts_score, ts_unknown = _ts_telemetry(profile)
        wrote = store.attach_research(
            db_path, snapshot_id=snap["snapshot_id"], research_profile=profile,
            ts_score=ts_score, ts_unknown_count=ts_unknown, overwrite=overwrite)
        if wrote:
            summary["attached"] += 1
            summary["yes_total"] += int(ts_score or 0)
            summary["unknown_total"] += int(ts_unknown or 0)
            summary["per_symbol"][symbol] = {"ts_yes": ts_score, "ts_unknown": ts_unknown}
        else:
            summary["skipped"] += 1
    return summary


# ── forward outcome computation ─────────────────────────────────────────────
def update_outcomes(db_path: str = store.DEFAULT_DB, *, as_of: Optional[date] = None,
                    price_provider: Optional[Provider] = None,
                    tolerance_days: int = COMPLETE_TOLERANCE_DAYS) -> Dict[str, int]:
    """(Re)compute forward outcomes for every stored snapshot across all horizons.

    Idempotent and safe to run repeatedly as prices accrue. Returns a status
    tally {complete, partial, pending, missing_data}."""
    as_of = as_of or date.today()
    price_provider = price_provider or _default_prices
    tally = {"complete": 0, "partial": 0, "pending": 0, "missing_data": 0}

    for snap in store.get_snapshots(db_path):
        sdate = _to_date(snap["snapshot_date"])
        entry = snap["entry_price"]
        if sdate is None:
            continue
        need_days = (as_of - sdate).days + 5
        df, source = _safe_prices(price_provider, snap["symbol"], max(need_days, 10))

        for horizon in HORIZONS:
            target = sdate + timedelta(days=horizon)
            if target > as_of:
                # window not yet elapsed: record an interim (informational) return
                interim_price, _ = price_on_or_before(df, as_of)
                store.upsert_outcome(
                    db_path, snapshot_id=snap["snapshot_id"], horizon_days=horizon,
                    status="pending", target_date=target.isoformat(),
                    as_of_date=as_of.isoformat(),
                    return_pct=pct_return(entry, interim_price),
                    future_price_source=source,
                    **classify_thresholds(None))
                tally["pending"] += 1
                continue

            price, actual = price_on_or_before(df, target)
            status = window_status(sdate, target, as_of, price, actual)
            ret = pct_return(entry, price) if status in ("complete", "partial") else None
            mdd = (max_drawdown_pct(df, sdate, target)
                   if status in ("complete", "partial") else None)
            store.upsert_outcome(
                db_path, snapshot_id=snap["snapshot_id"], horizon_days=horizon,
                status=status, target_date=target.isoformat(),
                as_of_date=as_of.isoformat(), future_price=price,
                future_price_source=source, return_pct=ret, max_drawdown_pct=mdd,
                **classify_thresholds(ret))
            tally[status] = tally.get(status, 0) + 1
    return tally


# ── benchmark cache ─────────────────────────────────────────────────────────
def update_benchmarks(db_path: str = store.DEFAULT_DB, *, as_of: Optional[date] = None,
                      indices: Optional[Dict[str, str]] = None,
                      price_provider: Optional[Provider] = None) -> Dict[str, int]:
    """Fetch & cache index closes spanning [earliest snapshot, as_of] for later
    benchmark comparison. Returns {index_name: rows_stored}."""
    as_of = as_of or date.today()
    indices = indices or BENCHMARKS
    price_provider = price_provider or _default_prices

    snaps = store.get_snapshots(db_path)
    earliest = min((_to_date(s["snapshot_date"]) for s in snaps
                    if _to_date(s["snapshot_date"])), default=as_of)
    need_days = (as_of - earliest).days + 5
    stored: Dict[str, int] = {}
    for name, sym in indices.items():
        df, _ = _safe_prices(price_provider, sym, max(need_days, 10))
        stored[name] = _store_benchmark_frame(db_path, name, df)
    return stored


def _store_benchmark_frame(db_path: str, name: str, df) -> int:
    if df is None or getattr(df, "empty", True):
        return 0
    try:
        import pandas as pd
        idx = pd.to_datetime(df.index)
        n = 0
        for ts, close in zip(idx, df["Close"].astype(float)):
            store.record_benchmark(db_path, index_name=name,
                                   price_date=ts.date().isoformat(), close=float(close))
            n += 1
        return n
    except Exception:
        return 0


# ── internal ────────────────────────────────────────────────────────────────
def _safe_prices(price_provider: Provider, symbol: str, days: int) -> Tuple[Any, str]:
    """Call a price provider tolerantly: accept either (df, source) or df, and
    never raise into the snapshot/outcome loop."""
    try:
        res = price_provider(symbol, days)
    except Exception:
        return None, "none"
    if isinstance(res, tuple) and len(res) == 2:
        return res[0], (res[1] or "none")
    return res, "unknown"
