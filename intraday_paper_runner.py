"""
intraday_paper_runner.py — INTRADAY paper-trading runner (separate ₹2L pool).

A standalone intraday sibling of vivek_paper_runner.py. It drives the *existing*
intraday signal engine (intraday_entry.get_intraday_signals) — it does NOT invent
any new trading logic. Entries fire only when a candidate clears the engine's
own "BUY NOW" decision AND the runner's ICS band (ICS_ENTRY ≤ ICS ≤
ICS_ENTRY_MAX, i.e. 70-74), whether the
candidate comes from today's top-N swing
snapshot OR from the intraday volume-spike alert scanner (intraday_alert.py):
alert symbols are re-analysed through the SAME ICS engine and are bought only if
they independently clear BUY NOW. All book-keeping lives in the isolated
intraday_paper_engine (~/intraday_paper_trading.db), so the swing paper
portfolio is never touched.

Intraday mandate: positions never carry overnight. Every open position is
squared off at / after SQUAREOFF_TIME (15:15 IST). Any stale position left from
a previous day is force-closed at the next run.

CLI
    python3 intraday_paper_runner.py scan       # manage + look for BUY NOW entries
    python3 intraday_paper_runner.py monitor    # manage stops/targets only
    python3 intraday_paper_runner.py squareoff  # close everything (EOD)
    python3 intraday_paper_runner.py status     # print portfolio + open positions
    python3 intraday_paper_runner.py reset       # wipe + restore ₹2L pool
    (append --dry to scan/monitor/squareoff for a no-write dry run)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

# Force UTF-8 stdout/stderr on Windows so the ₹/arrow characters this runner
# prints never crash under a cp1252 console or redirected/scheduled-task log.
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import intraday_paper_engine as engine
from market_data import get_ltp, get_candles
from ist import IST

_DIR = os.path.dirname(os.path.abspath(__file__))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [INTRADAY_PAPER] %(levelname)s %(message)s",
)
logger = logging.getLogger("intraday_paper_runner")

# ── Tunables ────────────────────────────────────────────────────────────────
TOP_N            = 20          # how many top candidates to score for intraday
ICS_ENTRY        = 70          # "BUY NOW" gate. Evidence-based: ICS is quantized
                               # to multiples of 5, and ICS=70 was the ONLY
                               # net-profitable bucket in the trade history
                               # (ICS=75 actually lost money). A gate of 70
                               # captures it; a 72-75 gate would exclude it.
                               # Frequency/charge drag is controlled by
                               # MAX_TRADES_PER_DAY, not by a high ICS bar.
                              # entries (gross edge was only +₹6/trade vs ₹27 charges)
ICS_ENTRY_MAX    = 74          # UPPER bound on the same gate. ICS_ENTRY alone is a
                               # floor, so the ICS 75/85 buckets it was meant to
                               # exclude still entered — and because candidates are
                               # ranked by ICS DESC they got FIRST claim on the
                               # MAX_TRADES_PER_DAY slots. Measured over 114 closed
                               # trades (2026-08-17..09-22), net by bucket:
                               #   ICS 70 -> +7,540 (93 trades, profitable in BOTH halves)
                               #   ICS 75 -> -5,848 (17 trades, NEGATIVE GROSS in both halves)
                               #   ICS 85 -> -1,569 ( 4 trades, negative in both halves)
                               # Set to 100 to restore the old floor-only behaviour.
MAX_CONCURRENT   = 3           # max simultaneous intraday positions
MAX_TRADES_PER_DAY = 4         # hard cap on NEW entries per day — kills the overtrading
# 2026-10-29: the ICS/VIVEK intraday strategy was DISCARDED (PF 0.62, -Rs31k over 208 paper trades)
# and entries were switched off; 2026-11-03 they are back on, for SIGNAL_SOURCE = "v2" only. This is a separate switch, NOT
# MAX_TRADES_PER_DAY = 0, on purpose: MAX_TRADES_PER_DAY is on the loop-5 override whitelist
# (intraday_overrides.NUMERIC_BOUNDS, floor 1), and ~/intraday_overrides.json was silently
# restoring a cap of 3. ENTRIES_ENABLED is deliberately absent from that whitelist, so no
# automation can switch entries back on.
ENTRIES_ENABLED = False         # 2026-11-04: OFF (owner-approved). v2 "selective strength" failed the 4-year test
                                # (research_lab/intraday_3y: 661 trades, 45.7% win, +Rs30.5k in 4 years, -Rs65.6k in
                                # Nov-24..Oct-25) and no other intraday family survived out of sample. Exits still run.
# Which strategy produces entries: "v2" = intraday_v2.get_signals() (replaces the ICS /
# VIVEK-family intraday_entry signals, removed 2026-11-03); "ics" = the legacy path.
# Like ENTRIES_ENABLED this is deliberately NOT on the loop-5 override whitelist.
SIGNAL_SOURCE = "v2"
                              # that turned +₹405 gross into −₹1,360 net via charges
RISK_PCT         = 0.01        # 1% of the intraday pool risked per trade
MAX_POSITION_PCT = 0.33        # max fraction of the pool in a single position
STOP_PCT         = 0.013       # base intraday hard-stop distance 1.3% (was 1.0% →
                              # whipsawed: 42% of trades hit stop for −₹10,290)
MIN_STOP_PCT     = 0.010       # 0.6%→1.0%: stops tighter than 1.0% sit inside intraday
                               # noise and were net-negative in BOTH halves of the
                               # 114-trade sample (<1.0%: 34.7% win, net -4,311 vs
                               # >=1.0%: 43.1% win, net +4,433). Measured against the
                               # entry-time stop (initial_stop_loss), not the trailed one.
MAX_STOP_PCT     = 0.018       # never risk more than 1.8% on a structure stop
TARGET_RR        = 2.2         # 1.5→2.2: a 32% win rate needs ≥2.1 RR to break even gross
DAILY_LOSS_LIMIT_PCT = 0.02   # halt new entries if TODAY's realized P&L < -2% of capital

# ── Volume-alert entry path (secondary candidate source) ────────────────────
# intraday_alert.py scans ~3-5K NSE+BSE stocks for volume-spike/price-surge and
# writes today's hits to intraday_log_<date>.json. We treat those alerts ONLY as
# extra candidates: each is re-analysed through the EXISTING intraday ICS engine
# and is bought only if it independently clears the SAME "BUY NOW"
# (ICS >= ICS_ENTRY) gate. No new scoring is invented — alerts merely widen the
# hunting ground beyond the top-N swing snapshot.
USE_VOLUME_ALERTS = True
ALERT_TIERS       = ("CRITICAL", "HIGH", "MEDIUM")  # alert severities to analyse
ALERT_MAX_AGE_MIN = 40         # ignore alerts older than this (stale for intraday)
MAX_ALERT_SCAN    = 30         # cap alert symbols ICS-scored per run (API budget)
ALERT_ICS_ENTRY   = ICS_ENTRY  # alerts must clear the identical BUY NOW threshold

# Setup types blocked from NEW entries. "Momentum Swing" is opportunity_finder's
# catch-all bucket (whatever doesn't match the three more specific patterns) and
# is the one setup with REPEATED-tier evidence of a real, persistent loss
# (strategy_rotation.py: 32 trades, net -3929, effect holds across both halves
# of history — the only DEPRIORITISE recommendation currently issued). Existing
# open positions are unaffected; this only stops NEW entries of this setup type.
# "Breakout Watch (near resistance)" shows the same repeated-tier evidence over
# the 114-trade history: 15 trades, net -2,790, and NEGATIVE GROSS in both halves
# (1st half -1,719, 2nd half -264) — i.e. it is not a charge-drag artefact, the
# setup simply has no intraday edge. Buying into resistance intraday gives the
# 1.3% stop very little room before the level rejects.
DEPRIORITISED_SETUPS = {"Momentum Swing", "Breakout Watch (near resistance)"}

# ── Market-regime gate (DISABLED — see below) ─────────────────────────────────
# This book is strictly LONG-ONLY and every closed trade so far was opened with
# NIFTY BELOW its 20-day SMA. A BEAR block was briefly enabled here on the
# reading that the book had no gross edge. That reading was wrong, and the gate
# is left off until there is evidence that can actually support it:
#
#   1. The "no gross edge" figure (gross +Rs.734 vs Rs.7,809 charges) was taken
#      over all 140 closed trades. 21 of those were ICS>74 entries that
#      ICS_ENTRY_MAX has already excluded since 2026-09-22, and 47 more were
#      Momentum Swing / Breakout Watch, already in DEPRIORITISED_SETUPS.
#      Restricted to what this config would actually take today (n=80) the same
#      book is gross +Rs.8,669 — the loss belonged to rules already fixed.
#   2. Because 100% of observed trades sit in BEAR, blocking BEAR blocks every
#      trade ever taken. A filter whose blocked set covers the entire sample
#      has not been shown to discriminate; it has only been shown to stop
#      trading. We have no non-BEAR observations to compare against.
#
# The machinery is kept (regime_snapshot now runs on cron, and `_market_regime`
# is look-ahead-safe) so the gate can be switched on from evidence later via the
# override lane, which is why REGIME_BLOCKED stays on the whitelist.
REGIME_FILTER_ENABLED = False
REGIME_BLOCKED: set = set()    # regimes in which NEW entries are not opened

# ── Fill realism ──────────────────────────────────────────────────────────────
# The monitor polls every 15 minutes. Resolving stops against the LTP snapshot
# therefore ignores everything between two polls, letting a position trade clean
# through its stop and recover for free. Replayed against real 15m bars over 77
# trades, that gap flattered the book by +Rs.6,343 and turned 3 real stop-outs
# into booked targets — it was the difference between a book that looked
# profitable (+Rs.4,180) and one that was not (-Rs.2,617).
# Off => legacy snapshot behaviour; on => stops/targets resolved against the
# bar range since entry, stop winning ties.
REALISTIC_FILLS = True

# The moment the strict rule took effect. P&L booked before this point was
# measured with the lenient rule and is inflated by roughly Rs.71/trade, so it
# is NOT comparable with anything booked after it. Any before/after comparison
# that straddles this timestamp will read that accounting change as a real
# deterioration -- which is exactly how an automated rollback lane talks itself
# into reverting a change that did nothing wrong. Consumers must refuse to
# compare across it rather than silently averaging the two regimes together.
MEASUREMENT_EPOCH = "2026-10-06T12:30:00"

# Hours (IST, 0-23) blocked from NEW entries. Empty by default — the human-authored
# baseline does not time-gate. Exists so loop 5 (apply_engine) can act on the
# "avoid the 11:00 hour" class of proposal, which the learning engine has been
# issuing for weeks with no lane able to apply it. Existing positions unaffected.
BLOCKED_HOURS: set = set()

# ── Automated override layer (loop 5) ───────────────────────────────────────
# apply_engine.py may adjust a whitelisted, hard-bounded subset of the tunables
# above by writing ~/intraday_overrides.json. The values defined in THIS file
# always remain the human baseline; deleting that JSON restores them exactly.
# Inspect what is currently active with:  python3 intraday_overrides.py
try:
    import sys as _sys
    import intraday_overrides as _overrides
    _ACTIVE_OVERRIDES = _overrides.apply_to(_sys.modules[__name__])
    # ALERT_ICS_ENTRY mirrors ICS_ENTRY and is bound above, before overrides are
    # read — re-derive it so an overridden gate applies to BOTH candidate sources.
    if "ICS_ENTRY" in _ACTIVE_OVERRIDES:
        ALERT_ICS_ENTRY = ICS_ENTRY
except Exception as _exc:  # never let the override layer break a trading run
    _ACTIVE_OVERRIDES = {}
    print("WARNING: override layer unavailable (%s) — using baseline tunables" % _exc)

# ── Session windows (IST) ───────────────────────────────────────────────────
MARKET_OPEN   = time(9, 15)
ENTRY_CUTOFF  = time(15, 15)   # entries allowed right up to square-off (user pref)
SQUAREOFF_TIME = time(15, 15)  # force-close all open positions at/after this
MARKET_CLOSE  = time(15, 30)

# Continuous entry window (user preference): NEW entries may fire ANY time from
# the open to square-off. Charge drag is now controlled by the daily trade cap
# (MAX_TRADES_PER_DAY), not by time-of-day gating. NOTE: a trade opened moments
# before 15:15 gets squared off almost immediately — tighten ENTRY_CUTOFF if that
# late-session churn is unwanted.
ENTRY_WINDOWS = ((MARKET_OPEN, SQUAREOFF_TIME),)

CRONTAB_BLOCK = (
    "# Intraday paper trading — scan+manage every 5 min, square off at 15:15\n"
    "*/5 9-14 * * 1-5 {py} {script} scan >> {log} 2>&1  # swing-screener-intraday-paper\n"
    "0,5,10 15 * * 1-5 {py} {script} scan >> {log} 2>&1  # swing-screener-intraday-paper\n"
    "15 15 * * 1-5 {py} {script} squareoff >> {log} 2>&1  # swing-screener-intraday-paper\n"
)


def _now() -> datetime:
    return datetime.now()


def _is_market_open(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    if now.weekday() >= 5:
        return False
    return MARKET_OPEN <= now.time() <= MARKET_CLOSE


def _entries_allowed(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    if not _is_market_open(now) or now.time() >= ENTRY_CUTOFF:
        return False
    if now.hour in BLOCKED_HOURS:
        return False
    t = now.time()
    return any(lo <= t <= hi for lo, hi in ENTRY_WINDOWS)


def _is_squareoff_time(now: Optional[datetime] = None) -> bool:
    now = now or _now()
    return now.weekday() < 5 and now.time() >= SQUAREOFF_TIME


def _ltp(symbol: str, fallback: Optional[float] = None) -> Optional[float]:
    try:
        px = get_ltp(symbol)
        if px is not None:
            return float(px)
    except Exception as exc:
        logger.debug("LTP fetch failed for %s: %s", symbol, exc)
    return fallback


# Cache of today's 15m bars, keyed by symbol, cleared each run. The monitor
# polls every position on the same cron tick, so without this we would refetch
# the same series once per position.
_BAR_CACHE: Dict[str, Any] = {}


BAR_MINUTES = 5


def _intrabar_extremes(symbol: str, since: Optional[datetime],
                       include_containing: bool = False) -> Optional[tuple]:
    """(low, high) across today's 5m bars at/after `since`, or None if unknown.

    include_containing=True also counts the bar that contains `since` (used for the
    initial stop, which a resting order covered from the entry minute). A RAISED stop
    must be tested only on bars that start after it moved -- testing it against lows
    printed before the move books false stop-outs (2026-11-03 review: it turned the
    early-strength backtest from +Rs32.9k into -Rs31.1k).

    The monitor runs on a 15-minute cron, so comparing a stop against the LTP
    *snapshot* silently ignores everything that happened between two polls: a
    position could trade clean through its stop and recover before the next
    tick, and the book would record a win that a real resting SL-M order could
    never have produced. Measured on 77 trades, that gap flattered the intraday
    book by +Rs.6,343 -- it turned 3 genuine stop-outs into booked targets.

    Returns None (caller falls back to the LTP check) when bars are missing, so
    a data outage degrades to the old behaviour instead of halting management.
    """
    if since is None:
        return None
    try:
        if symbol not in _BAR_CACHE:
            _BAR_CACHE[symbol] = get_candles(symbol, interval="%dm" % BAR_MINUTES, days=5)
        df = _BAR_CACHE[symbol]
        if df is None or len(df) == 0:
            return None
        lo = hi = None
        for idx, bar in zip(df.index, df.itertuples()):
            ts = _bar_ist(idx)
            if ts is None or ts.date() != since.date():
                continue
            starts_after = ts >= since
            contains = ts < since < ts + timedelta(minutes=BAR_MINUTES)
            if not (starts_after or (include_containing and contains)):
                continue
            lo = float(bar.Low) if lo is None else min(lo, float(bar.Low))
            hi = float(bar.High) if hi is None else max(hi, float(bar.High))
        return None if lo is None else (lo, hi)
    except Exception as exc:
        logger.debug("intrabar fetch failed for %s: %s", symbol, exc)
        return None


def _bar_ist(ts: Any) -> Optional[datetime]:
    """Normalise a candle index entry to naive IST (the feed stamps 15m bars UTC)."""
    try:
        ts = ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
        if ts.tzinfo is not None:
            ts = ts.astimezone(IST)
        return ts.replace(tzinfo=None)
    except Exception:
        return None


def _stop_moved_dt(pos: Dict[str, Any]) -> Optional[datetime]:
    """When the position's current stop took effect (naive IST), or None if unknown."""
    raw = pos.get("stop_updated_at")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
        return dt.replace(tzinfo=None) if dt.tzinfo is None else dt.astimezone(IST).replace(tzinfo=None)
    except Exception:
        return None


def _entry_dt(pos: Dict[str, Any]) -> Optional[datetime]:
    """Entry timestamp of an open position as naive IST, or None if unparseable."""
    raw = pos.get("entry_time")
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
        return dt.replace(tzinfo=None) if dt.tzinfo is None else dt.astimezone(IST).replace(tzinfo=None)
    except Exception:
        return None


def _record_declined(declined: list, dry_run: bool = False) -> None:
    """Write declined candidates to the shadow book with a full, scoreable plan.

    Uses the SAME `_build_plan` the live path uses, so a shadow trade is the
    trade we would actually have taken -- not a flattering approximation.
    Never raises: bookkeeping must not be able to break a trading run.

    A dry run must leave no trace: it would otherwise duplicate the real run's
    rows under a different timestamp and inflate the counterfactual sample.
    """
    if not declined or dry_run:
        return
    try:
        import shadow_book
        rows = []
        now = datetime.now().isoformat(timespec="seconds")
        for sig, reason, detail in declined:
            symbol = sig.get("symbol")
            try:
                px = _ltp(symbol, fallback=sig.get("price"))
                if px is None or px <= 0:
                    continue
                plan = _build_plan(float(px), sig.get("stop"), sig.get("vwap_level"))
                if not plan:
                    continue
                rows.append({
                    "at": now, "symbol": symbol,
                    "setup_type": sig.get("setup_type"), "ics": sig.get("ics"),
                    "reason": reason, "reason_detail": detail,
                    "entry_price": float(px),
                    "stop_loss": plan.get("stop_loss"),
                    "target": plan.get("target"),
                    "shares": plan.get("shares"),
                })
            except Exception:
                continue
        if rows:
            shadow_book.record(rows)
            logger.info("Shadow-book: recorded %d declined candidate(s)", len(rows))
    except Exception as exc:
        logger.debug("shadow_book record skipped: %s", exc)


def _market_regime() -> Optional[str]:
    """Most recent persisted regime from a day STRICTLY BEFORE today.

    Today's own regime row is close-derived and therefore not knowable at an
    intraday decision point, so using it would be look-ahead. Returns None when
    history is unavailable or stale, and the caller fails OPEN (does not block)
    -- a dead collector must not silently halt trading.
    """
    try:
        import regime_snapshot
        hist = regime_snapshot.load_history()
        if not hist:
            return None
        today = _now().date().isoformat()
        past = [d for d in hist if d < today]
        if not past:
            return None
        latest = max(past)
        # Stale history is worse than none: a months-old regime is not evidence.
        age = (_now().date() - datetime.strptime(latest, "%Y-%m-%d").date()).days
        if age > 7:
            logger.warning("Regime history stale (%s, %d days old) -- gate inactive",
                           latest, age)
            return None
        row = hist.get(latest) or {}
        return (row.get("regime") or "").upper() or None
    except Exception as exc:
        logger.debug("regime lookup skipped: %s", exc)
        return None


def _build_plan(entry_price: float, signal_stop: Optional[float],
                vwap_level: Optional[float] = None) -> Optional[Dict[str, float]]:
    """
    Intraday position plan. Prefers a *structure* stop just under VWAP (a valid
    breakout holds above VWAP) over a blind fixed %, clamped to
    [MIN_STOP_PCT, MAX_STOP_PCT] so risk stays bounded. Sizing = 1% risk, capped
    by the per-position value ceiling and available cash.
    """
    if entry_price <= 0:
        return None

    stop_loss = round(entry_price * (1 - STOP_PCT), 2)

    # Structure stop: sit just below VWAP when VWAP is under price, clamped so the
    # risk never tightens past MIN_STOP_PCT nor widens past MAX_STOP_PCT. This cuts
    # the noise stop-outs a fixed 1% suffered (42% of trades were stopped).
    if vwap_level:
        try:
            v = float(vwap_level)
            if 0 < v < entry_price:
                struct   = round(v * 0.999, 2)
                tightest = round(entry_price * (1 - MIN_STOP_PCT), 2)
                widest   = round(entry_price * (1 - MAX_STOP_PCT), 2)
                stop_loss = min(tightest, max(widest, struct))
        except (TypeError, ValueError):
            pass

    # If the signal carries a *tighter* stop that is still within the risk cap, respect it.
    if signal_stop is not None:
        try:
            s = float(signal_stop)
            if entry_price * (1 - MAX_STOP_PCT) <= s < entry_price:
                stop_loss = round(max(stop_loss, s), 2)
        except (TypeError, ValueError):
            pass

    risk_per_share = round(entry_price - stop_loss, 2)
    if risk_per_share <= 0:
        return None

    state = engine.get_portfolio_state()
    cash = state["cash"]
    initial_capital = state["initial_capital"]

    risk_shares  = int((initial_capital * RISK_PCT) / risk_per_share)
    value_shares = int((initial_capital * MAX_POSITION_PCT) / entry_price)
    cash_shares  = int(cash / entry_price)
    shares = max(0, min(risk_shares, value_shares, cash_shares))
    if shares < 1:
        return None

    target = round(entry_price + TARGET_RR * risk_per_share, 2)
    return {
        "stop_loss": stop_loss,
        "risk_per_share": risk_per_share,
        "shares": shares,
        "target": target,
    }


def _force_close_stale(dry_run: bool, summary: Dict[str, Any]) -> None:
    """Close any position accidentally carried over from a previous day."""
    today = date.today().isoformat()
    for pos in engine.get_open_positions():
        if str(pos.get("entry_date") or "") >= today:
            continue
        symbol = pos["symbol"]
        px = _ltp(symbol, fallback=pos.get("entry_price"))
        if not dry_run:
            engine.close_position(pos["id"], float(px), "stale_prev_day_squareoff")
        summary["squared_off"].append({"symbol": symbol, "reason": "stale_prev_day",
                                       "exit_price": round(float(px), 2)})
        logger.info("STALE SQUAREOFF %s @ %.2f (entry_date %s)", symbol, float(px), pos.get("entry_date"))


def _apply_trailing_stop(pos: Dict[str, Any], px: float, dry_run: bool,
                         summary: Dict[str, Any]) -> Optional[float]:
    """
    Two-step profit ratchet (previously the stop was static until target/square-off,
    so winners round-tripped: 22 trades expired flat and 27 gave back a full stop):
      • at +1.0R → move stop to breakeven (trade becomes risk-free)
      • at +1.6R → lock in +0.8R
    R is the entry-time risk, read from the stored `initial_stop_loss`. It must NOT
    be re-derived from the live TARGET_RR global: that constant has been retuned
    (1.5 → 2.2), so positions opened under the old value had R understated by ~32%,
    ratcheting the stop to "breakeven" at only +0.68R of true risk. The
    target-derived form is kept solely as a fallback for legacy rows written before
    `initial_stop_loss` existed. Returns the effective stop for this tick.
    """
    entry  = float(pos.get("entry_price") or 0)
    target = pos.get("target")
    stop   = pos.get("stop_loss")
    stop_f = float(stop) if stop is not None else None
    if entry <= 0:
        return stop_f
    if str(pos.get("setup_type") or "").startswith("V2"):
        try:
            import intraday_v2
            if not getattr(intraday_v2, "USE_RATCHET", False):
                return stop_f           # v2 exits must match the backtest exactly
        except Exception:
            return stop_f

    R = None
    init_stop = pos.get("initial_stop_loss")
    if init_stop is not None:
        try:
            R = entry - float(init_stop)
        except (TypeError, ValueError):
            R = None
    if (R is None or R <= 0) and target is not None:
        try:
            R = (float(target) - entry) / TARGET_RR
        except (TypeError, ValueError, ZeroDivisionError):
            return stop_f
    if R is None or R <= 0:
        return stop_f

    desired = stop_f
    if px >= entry + 1.6 * R:
        cand = round(entry + 0.8 * R, 2)
        desired = cand if desired is None else max(desired, cand)
    elif px >= entry + 1.0 * R:
        desired = round(entry, 2) if desired is None else max(desired, round(entry, 2))

    if desired is not None and (stop_f is None or desired > stop_f + 0.001):
        if not dry_run:
            engine.update_stop(pos["id"], desired)
        summary.setdefault("trailed", []).append(
            {"symbol": pos["symbol"], "new_stop": desired, "px": round(px, 2)})
        logger.info("TRAIL %s stop → %.2f (px %.2f, entry %.2f)",
                    pos["symbol"], desired, px, entry)
        return desired
    return stop_f


def _todays_entry_count() -> int:
    """Count NEW positions opened today (open + already-closed) for the daily cap."""
    today = date.today().isoformat()
    n = 0
    for p in engine.get_open_positions():
        if str(p.get("entry_date") or "") == today:
            n += 1
    for t in engine.get_closed_trades(limit=200):
        if str(t.get("entry_date") or "") == today:
            n += 1
    return n


def _manage_open_positions(dry_run: bool, summary: Dict[str, Any]) -> None:
    """Trailing ratchet + hard-stop / target check on every open intraday position.

    Stops and targets are resolved against the 15m bar range since the last
    poll, not against the LTP snapshot -- see `_intrabar_extremes`. Where both
    the stop and the target fall inside the same bar the stop is taken, because
    the intra-bar sequence is unknowable and assuming the favourable leg is how
    a paper book manufactures an edge that cannot be executed.
    """
    _BAR_CACHE.clear()
    for pos in engine.get_open_positions():
        symbol = pos["symbol"]
        px = _ltp(symbol)
        if px is None:
            summary["skipped"].append({"symbol": symbol, "reason": "manage_ltp_unavailable"})
            logger.info("MANAGE %s: LTP unavailable", symbol)
            continue

        entry_dt = _entry_dt(pos)
        moved_dt = _stop_moved_dt(pos)
        if entry_dt is not None and moved_dt is not None and moved_dt > entry_dt:
            since, containing = moved_dt, False      # raised stop: only prices after the move
        else:
            since, containing = entry_dt, True       # initial stop: covers the entry bar
        extremes = _intrabar_extremes(symbol, since, containing) if REALISTIC_FILLS else None
        low, high = extremes if extremes else (px, px)

        # The pre-ratchet stop is what a resting order would have been sitting
        # at during the bar, so it must be tested BEFORE the ratchet moves it.
        prior_stop = pos.get("stop_loss")
        if prior_stop is not None and low <= float(prior_stop):
            fill = min(float(prior_stop), high) if extremes else px
            if not dry_run:
                engine.close_position(pos["id"], fill, "stop_hit")
            summary["exited"].append({"symbol": symbol, "reason": "stop_hit",
                                      "exit_price": round(fill, 2), "stop": round(float(prior_stop), 2)})
            logger.info("STOP %s @ %.2f (stop %.2f, bar low %.2f)",
                        symbol, fill, float(prior_stop), low)
            continue

        # Ratchet the stop up, then use the (possibly raised) stop for the check.
        stop_loss = _apply_trailing_stop(pos, px, dry_run, summary)
        target = pos.get("target")

        if stop_loss is not None and px <= float(stop_loss):
            if not dry_run:
                engine.close_position(pos["id"], px, "stop_hit")
            summary["exited"].append({"symbol": symbol, "reason": "stop_hit",
                                      "exit_price": round(px, 2), "stop": round(float(stop_loss), 2)})
            logger.info("STOP %s @ %.2f (stop %.2f)", symbol, px, float(stop_loss))
            continue

        if target is not None and high >= float(target):
            fill = float(target) if extremes else px
            if not dry_run:
                engine.close_position(pos["id"], fill, "target_hit")
            summary["exited"].append({"symbol": symbol, "reason": "target_hit",
                                      "exit_price": round(fill, 2), "target": round(float(target), 2)})
            logger.info("TARGET %s @ %.2f (target %.2f)", symbol, fill, float(target))
            continue


def _load_todays_alerts() -> List[Dict[str, Any]]:
    """
    Read today's persisted volume-spike alerts (written by intraday_alert.py to
    intraday_log_<date>.json). Returns fresh NSE alerts of the configured tiers,
    de-staled to ALERT_MAX_AGE_MIN. Never raises — a missing/broken file yields [].
    """
    path = os.path.join(_DIR, "intraday_log_%s.json" % date.today().isoformat())
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as exc:
        logger.debug("Could not read alert log %s: %s", path, exc)
        return []
    if not isinstance(data, list):
        return []

    now = _now()
    fresh: List[Dict[str, Any]] = []
    for a in data:
        try:
            if str(a.get("exchange")) != "NSE":       # _fetch_5m only handles .NS
                continue
            if a.get("tier") not in ALERT_TIERS:
                continue
            logged = a.get("logged_at")
            if logged:
                age_min = (now - datetime.fromisoformat(logged)).total_seconds() / 60.0
                if age_min > ALERT_MAX_AGE_MIN:
                    continue
            fresh.append(a)
        except Exception:
            continue
    return fresh


def _alert_candidates(exclude_symbols: set) -> List[Dict[str, Any]]:
    """
    Analyse today's volume-spike alerts through the EXISTING intraday ICS engine
    and return signal-like dicts for those that independently qualify as BUY NOW.

    This does NOT invent scoring: it reuses intraday_entry._fetch_5m /
    _compute_signals / _ics / _decision — the very same functions the top-N path
    uses — so an alert is bought only if it clears the identical ICS gate.
    """
    if not USE_VOLUME_ALERTS:
        return []
    alerts = _load_todays_alerts()
    if not alerts:
        return []

    # Strongest tier first, then biggest move; de-dup symbols; drop excluded/open.
    tier_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    alerts.sort(key=lambda a: (tier_rank.get(a.get("tier"), 9),
                               -abs(a.get("price_chg", 0) or 0)))
    seen: set = set()
    picked: List[Dict[str, Any]] = []
    for a in alerts:
        sym = str(a.get("symbol") or "").upper()
        if not sym or sym in seen or sym in exclude_symbols:
            continue
        if engine.get_position_by_symbol(sym):
            continue
        seen.add(sym)
        picked.append(a)
        if len(picked) >= MAX_ALERT_SCAN:
            break
    if not picked:
        return []

    try:
        from intraday_entry import (_fetch_5m, _compute_signals, _ics,
                                     _decision, SIGNAL_POINTS)
    except Exception as exc:
        logger.warning("Cannot import intraday_entry internals for alert scoring: %s", exc)
        return []

    symbols = [str(a["symbol"]).upper() for a in picked]
    try:
        bars = _fetch_5m(symbols)
    except Exception as exc:
        logger.warning("Alert 5m fetch failed: %s", exc)
        return []

    out: List[Dict[str, Any]] = []
    for a in picked:
        sym = str(a["symbol"]).upper()
        signals = _compute_signals(bars.get(sym))
        ics = _ics(signals)
        if _decision(ics) != "BUY NOW" or not (ALERT_ICS_ENTRY <= ics <= ICS_ENTRY_MAX):
            continue
        out.append({
            "symbol":     sym,
            "ics":        ics,
            "decision":   "BUY NOW",
            "signals":    {k: signals.get(k) for k in SIGNAL_POINTS},
            "price":      signals.get("_price") or a.get("price"),
            "stop":       None,   # alerts carry no swing stop → use intraday % stop
            "target_1":   None,
            "setup_type": "INTRADAY_ALERT",
            "sector":     None,
            "source":     "alert",
            "alert_tier": a.get("tier"),
            "vol_ratio":  a.get("vol_ratio"),
            "price_chg":  a.get("price_chg"),
        })
    if out:
        logger.info("Volume-alert candidates confirmed BUY NOW: %s",
                    ", ".join("%s(ICS%s,%s)" % (o["symbol"], o["ics"], o["alert_tier"])
                              for o in out))
    return out


V2_NOTIONAL = 198_000.0         # backtested: Rs1.98L split equally over the day's picks (cash permitting)
V2_SLIPPAGE_RT = 0.0006         # 0.03%/side adverse slippage, booked on the entry price


def _build_plan_v2(entry_price: float, stop: Optional[float], target: Optional[float],
                   notional: float = V2_NOTIONAL) -> Optional[Dict[str, float]]:
    """Plan for an intraday_v2 signal: the strategy's OWN stop and target, exactly as
    backtested (no VWAP / fixed-% stop substitution), sized at a fixed notional as in the
    backtest (not the legacy 1%-risk rule). target=None means hold to the stop or the
    15:15 square-off; the engine needs a number, so an unreachable level is stored."""
    try:
        stop = float(stop)
    except (TypeError, ValueError):
        return None
    if entry_price <= 0 or not (0 < stop < entry_price):
        return None
    cash = engine.get_portfolio_state()["cash"]
    shares = int(min(notional, cash) / entry_price)
    if shares < 1:
        return None
    if target is None:
        tgt = round(entry_price * 10, 2)            # unreachable: exit by stop or square-off
    else:
        try:
            tgt = float(target)
        except (TypeError, ValueError):
            return None
        if tgt <= entry_price:
            return None
    return {"stop_loss": round(stop, 2), "risk_per_share": round(entry_price - stop, 2),
            "shares": shares, "target": round(tgt, 2)}


def _v2_entries_today() -> int:
    try:
        today = date.today().isoformat()
        rows = engine.get_open_positions() + engine.get_closed_trades(limit=200)
        return sum(1 for r in rows if str(r.get("setup_type") or "").startswith("V2")
                   and str(r.get("entry_date") or "")[:10] == today)
    except Exception:
        return 0


def _run_v2_entries(dry_run: bool, summary: Dict[str, Any]) -> Dict[str, Any]:
    """Entry path for SIGNAL_SOURCE == "v2": at most intraday_v2.TOP_K entries a day,
    V2_NOTIONAL (or the pool's cash, if less) split equally over the picks, one position
    per symbol. Filters that belonged to the ICS engine do not apply. Declines are not
    written to the shadow book: its scorer rebuilds plans with the legacy _build_plan."""
    try:
        import intraday_v2
        signals = intraday_v2.get_signals(dry_run=dry_run) or []
    except Exception as exc:
        summary["errors"].append({"symbol": "*", "error": "intraday_v2.get_signals: %s" % exc})
        logger.exception("Could not fetch intraday_v2 signals")
        _log_summary("scan(v2)", summary)
        return summary

    summary["signals_seen"] = len(signals)
    buy_now = [s for s in signals if str(s.get("decision")).upper() == "BUY NOW"
               and str(s.get("setup_type") or "").startswith(intraday_v2.SETUP_PREFIX)]
    buy_now.sort(key=lambda s: s.get("rank", 0))
    slots = max(0, int(intraday_v2.TOP_K) - _v2_entries_today())
    logger.info("intraday_v2 signals: %d seen, %d BUY NOW, %d slot(s)", len(signals), len(buy_now), slots)
    n_planned = min(slots, len(buy_now))
    cash = float(engine.get_portfolio_state()["cash"])
    # the backtest split Rs1.98L over the names picked at the decision (1 name -> all of it);
    # a short pool deploys what it has
    notional = min(V2_NOTIONAL, cash) / n_planned if n_planned else V2_NOTIONAL

    entered = 0
    for sig in buy_now:
        symbol = sig.get("symbol")
        try:
            if entered >= slots:
                summary["skipped"].append({"symbol": symbol, "reason": "daily_trade_cap"})
                break
            if engine.get_position_by_symbol(symbol):
                summary["skipped"].append({"symbol": symbol, "reason": "already_open"})
                continue
            ltp = _ltp(symbol, fallback=sig.get("price"))
            if ltp is None or ltp <= 0:
                summary["skipped"].append({"symbol": symbol, "reason": "no_price"})
                continue
            entry_price = round(float(ltp) * (1 + V2_SLIPPAGE_RT), 2)   # pay both sides' slippage now
            plan = _build_plan_v2(entry_price, sig.get("stop"), sig.get("target"), notional)
            if not plan:
                summary["skipped"].append({"symbol": symbol, "reason": "invalid_plan_or_no_cash"})
                continue
            if not dry_run:
                pid = engine.open_position(
                    symbol=symbol, entry_price=entry_price, shares=plan["shares"],
                    stop_loss=plan["stop_loss"], target=plan["target"], ics=None,
                    decision="BUY NOW", setup_type=sig.get("setup_type"),
                    sector=sig.get("sector"),
                    entry_reason="%s | ltp %.2f, decided %s" % (
                        sig.get("entry_reason"), float(ltp), sig.get("decided_at", "?")))
                if pid is None:
                    summary["skipped"].append({"symbol": symbol, "reason": "open_rejected"})
                    continue
            summary["entered"].append({
                "symbol": symbol, "source": "v2", "setup_type": sig.get("setup_type"),
                "entry_price": entry_price, "shares": plan["shares"],
                "stop_loss": plan["stop_loss"], "target": plan["target"], "dry_run": dry_run})
            logger.info("ENTER %s x%d @ %.2f (ltp %.2f +slippage, %s, stop %.2f)%s", symbol,
                        plan["shares"], entry_price, float(ltp), sig.get("setup_type"),
                        plan["stop_loss"], " [DRY]" if dry_run else "")
            entered += 1
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error entering %s", symbol)
    _log_summary("scan(v2)", summary)
    return summary


def run_scan(dry_run: bool = False) -> Dict[str, Any]:
    engine.ensure_db()
    summary: Dict[str, Any] = {"entered": [], "exited": [], "squared_off": [],
                               "skipped": [], "errors": [], "signals_seen": 0}

    # 0) Housekeeping: force-close anything left overnight, then protect open positions.
    _force_close_stale(dry_run, summary)
    _manage_open_positions(dry_run, summary)

    # If it's square-off time, close everything and don't open anything new.
    if _is_squareoff_time():
        run_squareoff(dry_run=dry_run, summary=summary)
        _log_summary("scan(squareoff)", summary)
        return summary

    if SIGNAL_SOURCE == "v2":
        # v2 has its own decision window and capacity. It deliberately bypasses
        # _entries_allowed (BLOCKED_HOURS / ENTRY_WINDOWS) and MAX_TRADES_PER_DAY /
        # MAX_CONCURRENT, which loop 5 can override from the discarded strategy's data.
        if not ENTRIES_ENABLED:
            summary["skipped"].append({"symbol": "*", "reason": "entries_disabled"})
            _log_summary("scan(entries-disabled)", summary)
            return summary
        if not _is_market_open():
            _log_summary("scan(v2-market-closed)", summary)
            return summary
        _st = engine.get_portfolio_state()
        if float(_st.get("today_pnl", 0.0) or 0.0) < -_st["initial_capital"] * DAILY_LOSS_LIMIT_PCT:
            summary["skipped"].append({"symbol": "*", "reason": "daily_loss_limit"})
            _log_summary("scan(v2-loss-limit)", summary)
            return summary
        return _run_v2_entries(dry_run, summary)

    if not _entries_allowed():
        logger.info("Entries not allowed now (market closed or past entry cutoff %s)", ENTRY_CUTOFF)
        _log_summary("scan(no-entry-window)", summary)
        return summary

    if not ENTRIES_ENABLED:
        logger.info("Intraday entries disabled (strategy discarded 2026-10-29) — managing exits only.")
        summary["skipped"].append({"symbol": "*", "reason": "entries_disabled"})
        _log_summary("scan(entries-disabled)", summary)
        return summary

    # Daily loss-limit guard — halt new entries if TODAY's realized P&L hits the floor.
    _state = engine.get_portfolio_state()
    _loss_limit = _state["initial_capital"] * DAILY_LOSS_LIMIT_PCT
    _today_realized = float(_state.get("today_pnl", 0.0) or 0.0)
    if _today_realized < -_loss_limit:
        logger.warning(
            "Daily loss limit hit: today's realized P&L %.2f < -%.2f (%.1f%% of capital). "
            "No new entries today.",
            _today_realized, _loss_limit, DAILY_LOSS_LIMIT_PCT * 100,
        )
        summary["skipped"].append({"symbol": "*", "reason": "daily_loss_limit"})
        _log_summary("scan(loss-limit)", summary)
        return summary

    # Daily trade cap — the single biggest fix for the charge drag (was 13-15/day).
    _slots = MAX_TRADES_PER_DAY - _todays_entry_count()
    if _slots <= 0:
        logger.info("Daily trade cap reached (%d) — no new entries.", MAX_TRADES_PER_DAY)
        summary["skipped"].append({"symbol": "*", "reason": "daily_trade_cap"})
        _log_summary("scan(trade-cap)", summary)
        return summary

    try:
        from intraday_entry import get_intraday_signals
        signals = get_intraday_signals(top_n=TOP_N) or []
    except Exception as exc:
        summary["errors"].append({"symbol": "*", "error": "get_intraday_signals: %s" % exc})
        logger.exception("Could not fetch intraday signals")
        _log_summary("scan", summary)
        return summary

    summary["signals_seen"] = len(signals)
    buy_now = [s for s in signals
               if str(s.get("decision")).upper() == "BUY NOW"
               and ICS_ENTRY <= (s.get("ics") or 0) <= ICS_ENTRY_MAX]
    for s in buy_now:
        s.setdefault("source", "ics_top")
    logger.info("Intraday signals: %d scored, %d BUY NOW", len(signals), len(buy_now))

    # Secondary path: re-analyse today's volume-spike alerts through the SAME ICS
    # engine and add any that independently clear BUY NOW. Alerts only widen the
    # candidate universe — the identical quality gate still decides.
    considered = {str(s.get("symbol") or "").upper() for s in signals}
    try:
        alert_buys = _alert_candidates(exclude_symbols=considered)
    except Exception as exc:
        alert_buys = []
        summary["errors"].append({"symbol": "*", "error": "alert_candidates: %s" % exc})
        logger.exception("Alert candidate scoring failed")
    summary["alert_buy_now"] = len(alert_buys)
    if alert_buys:
        buy_now.extend(alert_buys)
        logger.info("Added %d volume-alert BUY NOW candidate(s)", len(alert_buys))

    # Prioritise by ICS (desc); on ties prefer curated top-N over alert-sourced.
    buy_now.sort(key=lambda s: (-(s.get("ics") or 0), 1 if s.get("source") == "alert" else 0))

    # Drop deprioritised setup types before entering (see DEPRIORITISED_SETUPS).
    # Declines are recorded to the shadow book with a full plan so the exclusion
    # stays FALSIFIABLE. Without this, a deprioritised setup produces no trades,
    # therefore no evidence, therefore can never be restored -- a one-way ratchet
    # that converges on trading nothing. See shadow_book.py.
    _kept, _declined = [], []
    for s in buy_now:
        if (s.get("setup_type") or "") in DEPRIORITISED_SETUPS:
            summary["skipped"].append({
                "symbol": s.get("symbol"),
                "reason": "setup_deprioritised:%s" % s.get("setup_type"),
            })
            _declined.append((s, "setup_deprioritised", s.get("setup_type")))
            logger.info("SKIP %s: setup deprioritised (%s)", s.get("symbol"), s.get("setup_type"))
            continue
        _kept.append(s)
    buy_now = _kept
    _record_declined(_declined, dry_run)

    # Market-regime gate. Applied AFTER the setup filter and BEFORE the entry
    # loop so every blocked candidate is still costed by `_build_plan` and
    # written to the shadow book -- an exclusion that leaves no counterfactual
    # record is unfalsifiable (see shadow_book.py and AGENTS.md trap 9).
    if REGIME_FILTER_ENABLED and buy_now:
        _regime = _market_regime()
        if _regime and _regime in REGIME_BLOCKED:
            logger.warning("Regime %s is blocked -- declining %d candidate(s); "
                           "recording all to shadow book", _regime, len(buy_now))
            for s in buy_now:
                summary["skipped"].append({
                    "symbol": s.get("symbol"),
                    "reason": "market_regime:%s" % _regime,
                })
            _record_declined([(s, "market_regime", _regime) for s in buy_now], dry_run)
            buy_now = []

    _entered_this_run = 0
    for _idx, sig in enumerate(buy_now):
        symbol = sig.get("symbol")
        try:
            open_now = engine.get_open_positions()
            if len(open_now) >= MAX_CONCURRENT:
                summary["skipped"].append({"symbol": symbol, "reason": "max_concurrent"})
                logger.info("SKIP %s: max concurrent (%d)", symbol, MAX_CONCURRENT)
                _record_declined([(s, "max_concurrent", str(MAX_CONCURRENT))
                                  for s in buy_now[_idx:]], dry_run)
                break
            if _entered_this_run >= _slots:
                summary["skipped"].append({"symbol": symbol, "reason": "daily_trade_cap"})
                logger.info("SKIP %s: daily trade cap (%d)", symbol, MAX_TRADES_PER_DAY)
                # Everything from here on was declined by the cap, not by merit.
                # Recording it is what lets the cap be raised again on evidence.
                _record_declined([(s, "daily_trade_cap", str(MAX_TRADES_PER_DAY))
                                  for s in buy_now[_idx:]], dry_run)
                break
            if engine.get_position_by_symbol(symbol):
                summary["skipped"].append({"symbol": symbol, "reason": "already_open"})
                logger.info("SKIP %s: already open", symbol)
                continue

            entry_price = _ltp(symbol, fallback=sig.get("price"))
            if entry_price is None or entry_price <= 0:
                summary["skipped"].append({"symbol": symbol, "reason": "no_price"})
                logger.info("SKIP %s: no price", symbol)
                continue

            plan = _build_plan(float(entry_price), sig.get("stop"), sig.get("vwap_level"))
            if not plan:
                summary["skipped"].append({"symbol": symbol, "reason": "invalid_plan_or_no_cash"})
                logger.info("SKIP %s: invalid plan / insufficient cash", symbol)
                continue

            source = sig.get("source", "ics_top")
            if source == "alert":
                entry_reason = "Volume alert %s + ICS %s BUY NOW" % (
                    sig.get("alert_tier"), sig.get("ics"))
                setup_type = sig.get("setup_type") or "INTRADAY_ALERT"
            else:
                entry_reason = "ICS %s BUY NOW" % sig.get("ics")
                setup_type = sig.get("setup_type") or "INTRADAY"

            if not dry_run:
                pid = engine.open_position(
                    symbol=symbol,
                    entry_price=float(entry_price),
                    shares=plan["shares"],
                    stop_loss=plan["stop_loss"],
                    target=plan["target"],
                    ics=sig.get("ics"),
                    decision="BUY NOW",
                    setup_type=setup_type,
                    sector=sig.get("sector"),
                    entry_reason=entry_reason,
                )
                if pid is None:
                    summary["skipped"].append({"symbol": symbol, "reason": "open_rejected"})
                    logger.info("SKIP %s: open rejected (cash)", symbol)
                    continue

            summary["entered"].append({
                "symbol": symbol, "ics": sig.get("ics"), "source": source,
                "entry_price": round(float(entry_price), 2),
                "shares": plan["shares"], "stop_loss": plan["stop_loss"],
                "target": plan["target"], "dry_run": dry_run,
            })
            logger.info("ENTER %s x%d @ %.2f (ICS %s, %s, stop %.2f, target %.2f)%s",
                        symbol, plan["shares"], float(entry_price), sig.get("ics"),
                        source, plan["stop_loss"], plan["target"], " [DRY]" if dry_run else "")
            _entered_this_run += 1
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error entering %s", symbol)

    _log_summary("scan", summary)
    return summary


def run_squareoff(dry_run: bool = False, summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    engine.ensure_db()
    if summary is None:
        summary = {"entered": [], "exited": [], "squared_off": [],
                   "skipped": [], "errors": [], "signals_seen": 0}
    for pos in engine.get_open_positions():
        symbol = pos["symbol"]
        px = _ltp(symbol, fallback=pos.get("entry_price"))
        try:
            if not dry_run:
                engine.close_position(pos["id"], float(px), "squareoff_eod")
            summary["squared_off"].append({"symbol": symbol, "exit_price": round(float(px), 2),
                                           "dry_run": dry_run})
            logger.info("SQUAREOFF %s @ %.2f%s", symbol, float(px), " [DRY]" if dry_run else "")
        except Exception as exc:
            summary["errors"].append({"symbol": symbol, "error": str(exc)})
            logger.exception("Error squaring off %s", symbol)
    _log_summary("squareoff", summary)
    return summary


def run_monitor(dry_run: bool = False) -> Dict[str, Any]:
    engine.ensure_db()
    summary: Dict[str, Any] = {"entered": [], "exited": [], "squared_off": [],
                               "skipped": [], "errors": [], "signals_seen": 0}
    _force_close_stale(dry_run, summary)
    if _is_squareoff_time():
        run_squareoff(dry_run=dry_run, summary=summary)
    else:
        _manage_open_positions(dry_run, summary)
    _log_summary("monitor", summary)
    return summary


def _log_summary(label: str, summary: Dict[str, Any]) -> None:
    logger.info(
        "Intraday %s complete: %d entered, %d exited, %d squared_off, %d skipped, %d errors",
        label, len(summary["entered"]), len(summary["exited"]),
        len(summary["squared_off"]), len(summary["skipped"]), len(summary["errors"]),
    )


def print_status() -> None:
    engine.ensure_db()
    state = engine.get_portfolio_state()
    print("\n=== INTRADAY PAPER PORTFOLIO (separate pool) ===")
    print(json.dumps(state, indent=2))
    open_positions = engine.get_open_positions()
    print(f"\nOpen intraday positions ({len(open_positions)}):")
    for p in open_positions:
        ltp = _ltp(p["symbol"], fallback=p["entry_price"])
        upnl = (ltp - p["entry_price"]) * p["shares"]
        print(f"  {p['symbol']:<12} x{p['shares']:<4} entry {p['entry_price']:.2f} "
              f"ltp {ltp:.2f}  stop {p.get('stop_loss')}  tgt {p.get('target')}  uPnL {upnl:+.2f}")
    closed = engine.get_closed_trades(limit=10)
    if closed:
        print(f"\nLast {len(closed)} closed intraday trades:")
        for t in closed:
            print(f"  {t['symbol']:<12} {t['pnl']:+.2f} ({t['pnl_pct']:+.2f}%)  {t['exit_reason']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Intraday paper trading runner")
    parser.add_argument("command", nargs="?", default="scan",
                        choices=["scan", "monitor", "squareoff", "status", "reset", "cron"])
    parser.add_argument("--dry", action="store_true", help="dry run (no DB writes)")
    args = parser.parse_args()

    if args.command == "status":
        print_status()
    elif args.command == "reset":
        engine.reset(confirm=True)
        print("Intraday paper portfolio reset to ₹%.0f." % engine.INTRADAY_CAPITAL)
    elif args.command == "cron":
        import os, sys
        script = os.path.abspath(__file__)
        log = os.path.join(os.path.dirname(script), "intraday_paper_runner.log")
        print(CRONTAB_BLOCK.format(py=sys.executable, script=script, log=log))
    elif args.command == "monitor":
        run_monitor(dry_run=args.dry)
    elif args.command == "squareoff":
        run_squareoff(dry_run=args.dry)
    else:
        run_scan(dry_run=args.dry)


if __name__ == "__main__":
    main()
