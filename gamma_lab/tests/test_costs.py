"""Transaction-cost and slippage tests.

The cost model is date-aware because Indian option STT and exchange charges
changed during the backtest window. Getting these wrong is one of the easiest
ways to overstate a high-frequency option strategy.
"""
import pytest

import costs as C


@pytest.mark.parametrize("date,stt", [
    ("2021-06-01", 0.000500),
    ("2023-03-31", 0.000500),
    ("2023-04-01", 0.000625),      # Finance Act 2023
    ("2024-09-30", 0.000625),
    ("2024-10-01", 0.001000),      # Budget 2024
    ("2026-01-01", 0.001000),
])
def test_option_stt_boundaries(date, stt):
    """Both sides of every statutory STT boundary (audit finding 11)."""
    assert C.rates_for(date)["stt_sell"] == pytest.approx(stt)


@pytest.mark.parametrize("date,exch", [
    ("2021-06-01", 0.000530),
    ("2023-03-31", 0.000530),
    ("2023-04-01", 0.000500),
    ("2024-03-31", 0.000500),
    ("2024-04-01", 0.000495),
    ("2024-09-30", 0.000495),
    ("2024-10-01", 0.0003503),     # Rs 3,503 per crore
])
def test_exchange_txn_boundaries(date, exch):
    assert C.rates_for(date)["exch"] == pytest.approx(exch)


def test_stt_is_monotonically_non_decreasing():
    dates = ["2021-06-01", "2023-04-01", "2024-10-01", "2026-01-01"]
    vals = [C.rates_for(d)["stt_sell"] for d in dates]
    assert vals == sorted(vals)


def test_rates_stable_within_a_period():
    assert C.rates_for("2021-06-01") == C.rates_for("2022-06-01")


def test_charges_are_positive_and_itemised():
    ch = C.option_charges(100.0, 120.0, 750, "2023-05-02", "2023-05-03")
    for k in ("brokerage", "stt", "exchange", "gst", "stamp_duty", "sebi", "total"):
        assert k in ch
        assert ch[k] >= 0
    assert ch["total"] == pytest.approx(sum(
        ch[k] for k in ("brokerage", "stt", "exchange", "gst", "stamp_duty", "sebi")))


def test_stt_charged_on_sell_side_only():
    """STT applies to the sell premium, so a higher exit raises STT."""
    lo = C.option_charges(100.0, 100.0, 750, "2023-05-02", "2023-05-03")
    hi = C.option_charges(100.0, 200.0, 750, "2023-05-02", "2023-05-03")
    assert hi["stt"] > lo["stt"]


def test_stamp_duty_charged_on_buy_side_only():
    a = C.option_charges(100.0, 100.0, 750, "2023-05-02", "2023-05-03")
    b = C.option_charges(100.0, 500.0, 750, "2023-05-02", "2023-05-03")
    assert a["stamp_duty"] == pytest.approx(b["stamp_duty"])


def test_charges_scale_with_quantity():
    a = C.option_charges(100.0, 120.0, 750, "2023-05-02", "2023-05-03")
    b = C.option_charges(100.0, 120.0, 7500, "2023-05-02", "2023-05-03")
    assert b["total"] > a["total"] * 5


def test_costs_later_period_exceed_earlier_for_same_trade():
    old = C.option_charges(100.0, 120.0, 750, "2023-05-02", "2023-05-03")
    new = C.option_charges(100.0, 120.0, 750, "2025-05-02", "2025-05-05")
    assert new["stt"] > old["stt"]


def test_slippage_is_adverse_in_both_directions():
    assert C.apply_slippage(100.0, 2.0, "BUY") == pytest.approx(102.0)
    assert C.apply_slippage(100.0, 2.0, "SELL") == pytest.approx(98.0)


def test_zero_slippage_is_identity():
    assert C.apply_slippage(100.0, 0.0, "BUY") == pytest.approx(100.0)
    assert C.apply_slippage(100.0, 0.0, "SELL") == pytest.approx(100.0)


def test_slippage_never_returns_negative_price():
    assert C.apply_slippage(1.0, 500.0, "SELL") >= 0.0


def test_cost_pct_of_premium_is_material_for_cheap_options():
    """Cheap premiums are dominated by fixed brokerage; this must show up."""
    cheap = C.cost_pct_of_premium(5.0, 5.0, 750, "2023-05-02", "2023-05-03")
    rich = C.cost_pct_of_premium(500.0, 500.0, 750, "2023-05-02", "2023-05-03")
    assert cheap > rich
