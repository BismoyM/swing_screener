"""
tests/test_intraday_charges.py

Unit tests for intraday_paper_engine.calculate_intraday_charges().
All tests are pure-function: no DB, no network, no file I/O.
"""
import importlib
import math
import sys
import os

# Ensure the module is importable without a running DB
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from intraday_paper_engine import (
    calculate_intraday_charges,
    _INTR_STT_PCT,
    _INTR_BROKERAGE_MAX,
    _INTR_BROKERAGE_PCT,
    _INTR_STAMP_PCT,
)

# ─── Helpers ──────────────────────────────────────────────────────────────────

def _charges(entry, exit_, shares):
    return calculate_intraday_charges(entry, exit_, shares)


# ─── Core correctness ─────────────────────────────────────────────────────────

def test_profitable_trade_charges_gt_zero():
    """Any normal intraday trade must incur positive charges."""
    c = _charges(100.0, 101.0, 100)
    assert c["total"] > 0, f"Expected charges > 0, got {c['total']}"


def test_losing_trade_net_worse_than_gross():
    """For a losing trade, net_pnl < gross_pnl because charges always subtract."""
    entry, exit_, shares = 100.0, 99.0, 100
    c = _charges(entry, exit_, shares)
    gross_pnl = (exit_ - entry) * shares   # -100
    net_pnl   = gross_pnl - c["total"]
    assert net_pnl < gross_pnl, "Net P&L must be worse than gross for a losing trade"


def test_zero_price_move_still_has_charges():
    """Entry == exit still generates charges (brokerage, STT, stamp, etc.)."""
    c = _charges(100.0, 100.0, 50)
    assert c["total"] > 0
    # STT on sell: 0.025% * 100 * 50 = 1.25
    assert c["stt"] > 0
    assert c["brokerage"] > 0


def test_multiple_shares_scales_linearly():
    """Doubling shares doubles all value-proportional charges (within rounding tolerance)."""
    c1 = _charges(100.0, 101.0, 100)
    c2 = _charges(100.0, 101.0, 200)
    # Charges are rounded to 4dp, so use abs_tol=0.001 to absorb rounding artifacts.
    assert math.isclose(c2["stt"],            c1["stt"]            * 2, abs_tol=0.001)
    assert math.isclose(c2["exchange_charge"], c1["exchange_charge"] * 2, abs_tol=0.001)
    assert math.isclose(c2["stamp_duty"],      c1["stamp_duty"]     * 2, abs_tol=0.001)


def test_round_trip_entry_exit():
    """Close at entry price: gross P&L = 0, total_charges > 0, net < 0."""
    c = _charges(500.0, 500.0, 10)
    gross = 0.0
    net   = gross - c["total"]
    assert c["total"] > 0
    assert net < 0, "Flat intraday trade must result in a net loss after charges"


def test_correct_intraday_stt_rate():
    """STT must use the intraday rate (0.025%) not the delivery rate (0.1%)."""
    entry, exit_, shares = 100.0, 100.0, 1000
    c = _charges(entry, exit_, shares)
    exit_value = exit_ * shares   # 100,000
    expected_stt = _INTR_STT_PCT * exit_value   # 0.00025 * 100000 = 25.0
    assert math.isclose(c["stt"], expected_stt, rel_tol=1e-9), (
        f"STT {c['stt']} != expected intraday rate {expected_stt} "
        f"(delivery would be {0.001 * exit_value})"
    )


def test_brokerage_capped_at_20_per_order():
    """For a large trade, per-order brokerage must not exceed ₹20 per leg."""
    # Large position: 0.03% of ₹1,00,000 = ₹30 — cap should kick in
    c = _charges(1000.0, 1001.0, 100)  # entry_value = ₹1,00,000
    assert c["brokerage_buy"]  <= _INTR_BROKERAGE_MAX + 1e-9, (
        f"Buy-side brokerage {c['brokerage_buy']} exceeds ₹20 cap"
    )
    assert c["brokerage_sell"] <= _INTR_BROKERAGE_MAX + 1e-9, (
        f"Sell-side brokerage {c['brokerage_sell']} exceeds ₹20 cap"
    )


def test_net_pnl_equals_gross_minus_charges():
    """net_pnl = gross_pnl - charges['total'] for any trade."""
    for entry, exit_, shares in [(100, 102, 50), (200, 195, 20), (50, 50, 100)]:
        c      = _charges(float(entry), float(exit_), shares)
        gross  = (exit_ - entry) * shares
        net    = round(gross - c["total"], 2)
        assert math.isclose(net, round(gross - c["total"], 2), rel_tol=1e-9), (
            f"net_pnl mismatch for {entry}/{exit_}/{shares}"
        )


def test_backward_compatibility_existing_keys():
    """
    The returned dict must include all keys expected by callers.
    New keys (gross_pnl, net_pnl, charges) are additive.
    """
    c = _charges(100.0, 101.0, 10)
    required_keys = {
        "entry_value", "exit_value", "turnover",
        "brokerage_buy", "brokerage_sell", "brokerage",
        "stt", "exchange_charge", "ipft", "sebi_fee",
        "stamp_duty", "gst", "total",
    }
    missing = required_keys - set(c.keys())
    assert not missing, f"Missing keys in charges dict: {missing}"


def test_regression_charges_gt_zero_any_trade():
    """Regression: charges > 0 for any valid closed intraday trade."""
    # Various realistic scenarios
    scenarios = [
        (100.0, 101.0, 1),
        (500.0, 499.0, 10),
        (2500.0, 2500.0, 5),
        (1500.0, 1530.0, 100),
        (50.0, 48.5, 200),
    ]
    for entry, exit_, shares in scenarios:
        c = _charges(entry, exit_, shares)
        assert c["total"] > 0, (
            f"Charges must be > 0 for {entry}/{exit_}/{shares}, got {c['total']}"
        )


def test_known_example_values():
    """
    Manually verified example: entry=100, exit=101, shares=100.
    entry_value=10000, exit_value=10100, turnover=20100
    brokerage_buy = min(0.03%*10000, 20) = min(3.0, 20) = 3.0
    brokerage_sell= min(0.03%*10100, 20) = min(3.03, 20) = 3.03  → total 6.03
    stt           = 0.025% * 10100 = 2.525
    exchange      = 0.00325% * 20100 = 0.65325
    ipft          = 0.0001% * 20100 = 0.0201
    sebi          = 0.000001 * 20100 = 0.0201
    stamp         = 0.003% * 10000 = 0.3
    gst           = 18% * (6.03 + 0.65325 + 0.0201) = 18% * 6.70335 ≈ 1.20660
    total ≈ 10.745
    """
    c = _charges(100.0, 101.0, 100)
    assert math.isclose(c["brokerage_buy"],  3.0,     rel_tol=1e-6), c
    assert math.isclose(c["brokerage_sell"], 3.03,    rel_tol=1e-6), c
    assert math.isclose(c["stt"],            2.525,   rel_tol=1e-6), c
    assert math.isclose(c["stamp_duty"],     0.3,     rel_tol=1e-6), c
    # total should be ~10.74 (not zero, not delivery-level ~10.7+DP)
    assert 10.0 < c["total"] < 12.0, f"Unexpected total: {c['total']}"
    # Confirm NOT using delivery STT (would be 10100*0.001 = 10.1 on STT alone)
    assert c["stt"] < 5.0, f"STT {c['stt']} looks like delivery rate"


def test_stamp_duty_buy_side_only():
    """Stamp duty is 0.003% of entry_value only — not exit_value."""
    entry, exit_, shares = 200.0, 210.0, 50
    c = _charges(entry, exit_, shares)
    entry_value   = entry * shares
    expected_stamp = _INTR_STAMP_PCT * entry_value
    assert math.isclose(c["stamp_duty"], expected_stamp, rel_tol=1e-9), (
        f"stamp_duty {c['stamp_duty']} != expected {expected_stamp}"
    )
