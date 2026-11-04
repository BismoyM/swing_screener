"""Offline tests for intraday_v3 (open-strength shadow strategy).

Fully synthetic bars and no network, so these never touch the shared Angel/Yahoo quota.
The important ones are the exit-simulation tests: the breakeven move is worth ~20 points
of win rate, and the conservative fill conventions are what keep the backtest honest.
"""
import os
import sys
from datetime import datetime, time

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import intraday_v3 as v3


def bars(day: str, rows):
    """rows = [(HH, MM, o, h, l, c, v), ...] -> a 5-min OHLCV frame with an IST index."""
    idx = [pd.Timestamp(f"{day} {hh:02d}:{mm:02d}:00") for hh, mm, *_ in rows]
    data = [{"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}
            for _, _, o, h, l, c, v in rows]
    return pd.DataFrame(data, index=pd.DatetimeIndex(idx)).astype(float)


def session(day, base=100.0, vol=10_000):
    """A flat full session used as filler history."""
    out = []
    for i in range(75):
        t = (datetime(2000, 1, 1, 9, 15) + pd.Timedelta(minutes=5 * i)).time()
        out.append((t.hour, t.minute, base, base * 1.001, base * 0.999, base, vol))
    return bars(day, out)


# ────────────────────────────────────────────────────────────────── levels ────
def test_levels_match_the_locked_rule():
    lv = v3.levels(100.0, 0.04)          # prevRange 4%
    assert lv["target"] == pytest.approx(101.0)        # +0.25 * 4% = +1%
    assert lv["stop"] == pytest.approx(96.8)           # -0.80 * 4% = -3.2%


def test_disaster_stop_caps_a_wild_prev_range():
    lv = v3.levels(100.0, 0.50)          # 0.8 * 50% = 40% stop -> must clamp to 5%
    assert lv["stop"] == pytest.approx(95.0)


# ──────────────────────────────────────────────────── exit simulation ─────────
ENTRY, TGT, STOP = 100.0, 101.0, 96.8


def test_target_then_runner_to_close_books_the_blend():
    b = bars("2026-01-05", [
        (10, 15, 100.0, 101.5, 99.8, 101.2, 1),    # T1 fills at 101.0
        (15, 10, 101.2, 103.0, 101.0, 102.5, 1),   # runner closes at 102.5
    ])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["t1_done"] is True
    assert r["px1"] == pytest.approx(101.0)
    assert r["rest"] == pytest.approx(102.5)
    assert r["gross_bps"] == pytest.approx(1e4 * ((0.5 * 101.0 + 0.5 * 102.5) / 100 - 1))


def test_runner_stop_moves_to_breakeven_after_t1():
    """After T1 the runner must exit at entry, not at the original 96.8 stop."""
    b = bars("2026-01-05", [
        (10, 15, 100.0, 101.5, 99.9, 101.0, 1),    # T1 fills
        (10, 20, 101.0, 101.0, 97.0, 97.5, 1),     # dips below entry -> breakeven stop
    ])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["t1_done"] is True
    assert r["rest"] == pytest.approx(ENTRY)       # 100.0, NOT 96.8


def test_stop_wins_a_same_bar_tie():
    """One bar touching both levels must be booked as the stop, never the target."""
    b = bars("2026-01-05", [(10, 15, 100.0, 101.5, 96.0, 99.0, 1)])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["t1_done"] is False
    assert r["rest"] == pytest.approx(STOP)


def test_gap_through_the_stop_fills_at_the_bar_open():
    b = bars("2026-01-05", [(10, 15, 94.0, 94.5, 93.0, 93.5, 1)])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["rest"] == pytest.approx(94.0)        # the open, not the 96.8 level


def test_gap_through_the_target_fills_at_the_bar_open():
    b = bars("2026-01-05", [
        (10, 15, 104.0, 104.5, 103.5, 104.0, 1),
        (15, 10, 104.0, 104.0, 104.0, 104.0, 1),
    ])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["px1"] == pytest.approx(104.0)        # the open, not the 101.0 level


def test_no_touch_holds_to_square_off():
    b = bars("2026-01-05", [
        (10, 15, 100.0, 100.4, 99.6, 100.2, 1),
        (15, 10, 100.2, 100.3, 99.9, 100.1, 1),
    ])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["t1_done"] is False
    assert r["rest"] == pytest.approx(100.1)


def test_entry_bar_itself_is_excluded():
    """Only bars strictly after DEC_BAR may trigger; the 10:10 bar is the entry bar."""
    b = bars("2026-01-05", [
        (10, 10, 100.0, 120.0, 80.0, 100.0, 1),    # violent entry bar -> ignored
        (15, 10, 100.0, 100.2, 99.8, 100.0, 1),
    ])
    r = v3.simulate_day(b, "2026-01-05", ENTRY, TGT, STOP)
    assert r["t1_done"] is False
    assert r["rest"] == pytest.approx(100.0)


# ──────────────────────────────────────────────── prior-session features ──────
def test_prior_session_stats_uses_only_earlier_sessions():
    hist = pd.concat([session("2026-01-01", 50.0), session("2026-01-02", 60.0),
                      session("2026-01-05", 100.0), session("2026-01-06", 200.0)])
    st = v3.prior_session_stats(hist, "2026-01-07")
    assert st["prev_close"] == pytest.approx(200.0)       # 01-06, not any earlier day
    assert st["prev_range"] == pytest.approx(0.002, abs=1e-6)


def test_prior_session_stats_ignores_the_day_itself():
    hist = pd.concat([session("2026-01-01", 100.0), session("2026-01-02", 100.0),
                      session("2026-01-05", 100.0), session("2026-01-06", 999.0)])
    st = v3.prior_session_stats(hist, "2026-01-06")
    assert st["prev_close"] == pytest.approx(100.0)       # the 999 session is excluded


def test_prior_session_stats_needs_enough_history():
    assert v3.prior_session_stats(session("2026-01-01"), "2026-01-01") is None
    two = pd.concat([session("2026-01-01"), session("2026-01-02")])
    assert v3.prior_session_stats(two, "2026-01-05") is None   # < TURNOVER_MIN_SESS


# ─────────────────────────────────────────────────────── ranking + filters ────
def _feat(ropen, price=500.0, turn=1e7, gap=0.0, prng=0.03):
    return {"open": price, "close": price * (1 + ropen), "ropen": ropen, "gap": gap,
            "prev_close": price, "prev_range": prng, "med_turnover": turn}


def test_select_ranks_by_return_since_open():
    picks = v3.select({"A": _feat(0.01), "B": _feat(0.05), "C": _feat(0.03)})
    assert [p["symbol"] for p in picks] == ["B", "C", "A"]


def test_select_drops_illiquid_cheap_and_gapped_names():
    feats = {
        "GOOD": _feat(0.04),
        "THIN": _feat(0.09, turn=1e5),                      # below turnover floor
        "CHEAP": _feat(0.08, price=50.0),                   # below Rs100
        "GAPPY": _feat(0.07, gap=0.35),                     # |gap| > 20%
        "FLAT": _feat(0.06, prng=0.0),                      # no volatility scale
    }
    assert [p["symbol"] for p in v3.select(feats)] == ["GOOD"]


def test_select_tolerates_missing_features():
    assert v3.select({"A": None, "B": _feat(0.02)})[0]["symbol"] == "B"


# ─────────────────────────────────────────────────────────── signal shape ─────
def test_signal_splits_into_two_tranches_that_sum_to_the_whole():
    p = {"symbol": "X", "ropen": 0.05, "close": 100.0, "prev_range": 0.04,
         "med_turnover": 1e7}
    s = v3._signal(0, p, 100_000.0)
    shares = [t["shares"] for t in s["tranches"]]
    assert sum(shares) == int(100_000.0 / 100.0)
    assert s["tranches"][0]["role"] == "t1"
    assert s["tranches"][1]["role"] == "runner"
    assert s["tranches"][1]["target"] is None
    assert s["tranches"][1]["stop_to_breakeven_on_t1"] is True
    assert s["setup_type"].startswith(v3.SETUP_PREFIX)
    assert s["stop"] < s["price"] < s["target"]


def test_get_signals_is_silent_outside_the_decision_window():
    assert v3.get_signals(datetime(2026, 1, 5, 9, 40)) == []     # too early
    assert v3.get_signals(datetime(2026, 1, 5, 11, 0)) == []     # too late
    assert v3.get_signals(datetime(2026, 1, 3, 10, 16)) == []    # Saturday


def test_the_module_cannot_be_auto_promoted():
    """SIGNAL_SOURCE must stay outside the override layer's reach."""
    import intraday_overrides as ovr
    assert "SIGNAL_SOURCE" not in ovr.ALLOWED_PARAMS


def test_live_runner_is_still_on_v2():
    """This module is shadow-only; flipping the live source must be a deliberate edit."""
    import intraday_paper_runner as runner
    assert runner.SIGNAL_SOURCE == "v2"
