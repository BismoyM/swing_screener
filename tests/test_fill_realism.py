"""Stops and targets must be resolved against the bar range, not an LTP snapshot.

The monitor polls on a 15-minute cron. Checking `ltp <= stop` therefore ignores
everything that happened between two polls, so a position could trade clean
through its stop, recover, and be booked as a winner that no resting SL-M order
could have produced. Replayed on 77 real trades that gap was worth +Rs.6,343.
"""
from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

import intraday_paper_runner as runner


def _bars(rows, day="2026-10-06"):
    """15m bars stamped in UTC, exactly as the live feed delivers them."""
    idx = pd.to_datetime([f"{day} {t}" for t, _, _ in rows]).tz_localize("UTC")
    return pd.DataFrame(
        {"Open": [o for _, o, _ in rows],
         "High": [max(o, l) for _, o, l in rows],
         "Low": [l for _, _, l in rows],
         "Close": [o for _, o, _ in rows],
         "Volume": [1000] * len(rows)},
        index=idx,
    )


def _pos(**kw):
    p = {"id": 1, "symbol": "TEST", "entry_price": 100.0, "shares": 10,
         "stop_loss": 98.0, "target": 104.0,
         "entry_time": "2026-10-06T10:00:00"}
    p.update(kw)
    return p


@pytest.fixture(autouse=True)
def _clear():
    runner._BAR_CACHE.clear()
    yield
    runner._BAR_CACHE.clear()


# ── _intrabar_extremes ───────────────────────────────────────────────────────

def test_extremes_are_read_in_ist_not_utc():
    """03:45 UTC is 09:15 IST; a naive read would discard the whole session."""
    bars = _bars([("04:45", 100.0, 97.0), ("05:00", 101.0, 99.0)])  # 10:15, 10:30 IST
    with patch.object(runner, "get_candles", return_value=bars):
        lo, hi = runner._intrabar_extremes("TEST", datetime(2026, 10, 6, 10, 0))
    assert lo == 97.0


def test_extremes_ignore_bars_before_entry():
    bars = _bars([("03:45", 100.0, 90.0),   # 09:15 IST — before entry
                  ("04:45", 100.0, 99.0)])  # 10:15 IST — after entry
    with patch.object(runner, "get_candles", return_value=bars):
        lo, _ = runner._intrabar_extremes("TEST", datetime(2026, 10, 6, 10, 0))
    assert lo == 99.0, "a pre-entry low must not stop a position we did not hold"


def test_extremes_return_none_when_bars_missing():
    with patch.object(runner, "get_candles", return_value=None):
        assert runner._intrabar_extremes("TEST", datetime(2026, 10, 6, 10, 0)) is None


def test_extremes_never_raise():
    with patch.object(runner, "get_candles", side_effect=RuntimeError("feed down")):
        assert runner._intrabar_extremes("TEST", datetime(2026, 10, 6, 10, 0)) is None


def test_extremes_cached_per_symbol():
    bars = _bars([("04:45", 100.0, 99.0)])
    with patch.object(runner, "get_candles", return_value=bars) as gc:
        for _ in range(3):
            runner._intrabar_extremes("TEST", datetime(2026, 10, 6, 10, 0))
    assert gc.call_count == 1


# ── manage loop ──────────────────────────────────────────────────────────────

def _run_manage(pos, bars, ltp):
    closed = {}
    with patch.object(runner.engine, "get_open_positions", return_value=[pos]), \
         patch.object(runner, "get_candles", return_value=bars), \
         patch.object(runner, "_ltp", return_value=ltp), \
         patch.object(runner.engine, "close_position",
                      side_effect=lambda i, px, why: closed.update(px=px, why=why)):
        runner._manage_open_positions(False, {"exited": [], "skipped": []})
    return closed


def test_stop_breached_between_polls_is_taken():
    """The regression that mattered: dipped to 97, recovered to 103 by the poll."""
    bars = _bars([("04:45", 100.0, 97.0)])
    closed = _run_manage(_pos(), bars, ltp=103.0)
    assert closed["why"] == "stop_hit"
    assert closed["px"] == 98.0, "a resting SL-M fills at the stop, not at the LTP"


def test_stop_wins_ties_within_a_bar():
    """Stop and target both inside one bar: sequence unknowable, take the stop."""
    bars = _bars([("04:45", 105.0, 97.0)])  # high 105 >= target, low 97 <= stop
    closed = _run_manage(_pos(), bars, ltp=105.0)
    assert closed["why"] == "stop_hit"


def test_target_touched_between_polls_is_credited():
    bars = _bars([("04:45", 104.5, 99.5)])
    closed = _run_manage(_pos(), bars, ltp=100.5)
    assert closed["why"] == "target_hit"
    assert closed["px"] == 104.0, "a resting target fills at the limit"


def test_untouched_position_stays_open():
    bars = _bars([("04:45", 101.0, 99.5)])
    assert _run_manage(_pos(), bars, ltp=101.0) == {}


def test_trailing_cannot_rescue_an_already_breached_stop():
    """The ratchet must not move a stop the bar had already traded through."""
    bars = _bars([("04:45", 103.0, 97.0)])
    with patch.object(runner, "_apply_trailing_stop") as trail:
        closed = _run_manage(_pos(), bars, ltp=103.0)
    assert closed["why"] == "stop_hit"
    trail.assert_not_called()


def test_falls_back_to_ltp_when_bars_unavailable():
    """A feed outage degrades to the old snapshot check, never halts management."""
    closed = _run_manage(_pos(), None, ltp=97.0)
    assert closed["why"] == "stop_hit"


def test_outage_does_not_invent_a_stop():
    closed = _run_manage(_pos(), None, ltp=101.0)
    assert closed == {}


def test_realistic_fills_flag_restores_legacy_behaviour():
    bars = _bars([("04:45", 103.0, 97.0)])
    with patch.object(runner, "REALISTIC_FILLS", False):
        closed = _run_manage(_pos(), bars, ltp=103.0)
    assert closed == {}, "with the flag off, the between-poll dip is ignored again"


def test_dry_run_does_not_close():
    bars = _bars([("04:45", 100.0, 97.0)])
    pos = _pos()
    with patch.object(runner.engine, "get_open_positions", return_value=[pos]), \
         patch.object(runner, "get_candles", return_value=bars), \
         patch.object(runner, "_ltp", return_value=103.0), \
         patch.object(runner.engine, "close_position") as cp:
        summary = {"exited": [], "skipped": []}
        runner._manage_open_positions(True, summary)
    cp.assert_not_called()
    assert summary["exited"][0]["reason"] == "stop_hit"


def test_missing_entry_time_falls_back_to_ltp():
    assert runner._entry_dt({"entry_time": None}) is None
    closed = _run_manage(_pos(entry_time=None), _bars([("04:45", 100.0, 97.0)]), ltp=101.0)
    assert closed == {}


# ── the gate that was reverted ───────────────────────────────────────────────

def test_regime_gate_is_off_by_default():
    """It blocked 100% of observed trades, so it could not be shown to discriminate."""
    assert runner.REGIME_FILTER_ENABLED is False
    assert runner.REGIME_BLOCKED == set()


# ── cross-lane consistency ───────────────────────────────────────────────────

def test_live_and_shadow_lanes_resolve_a_bar_identically():
    """The live book and the counterfactual book must use the same ruler.

    shadow_book._simulate has always been pessimistic (stop wins a straddled
    bar); the live monitor used to compare an LTP snapshot instead. While that
    mismatch stood, every "the trade we declined would have lost more" claim was
    partly an artefact of comparing a strict simulator against a lenient one.
    """
    import shadow_book as sb

    entry, stop, target = 100.0, 98.0, 104.0
    straddle = _bars([("04:45", 105.0, 97.0)])          # breaches both
    sim = sb._simulate(straddle, datetime(2026, 10, 6, 10, 0), entry, stop, target)
    live = _run_manage(_pos(entry_price=entry, stop_loss=stop, target=target),
                       straddle, ltp=105.0)

    assert sim["exit_reason"] == "stop_loss"
    assert live["why"] == "stop_hit"
    assert sim["exit_price"] == live["px"] == stop
