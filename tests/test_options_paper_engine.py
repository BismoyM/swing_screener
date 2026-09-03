"""tests/test_options_paper_engine.py

Offline tests for the options paper ledger. Every test runs against a temp
SQLite file — no real book is touched, no network is used.

The invariants that actually matter here are financial:
    * cash is conserved: end_cash == start_cash + net_pnl
    * charges are never skipped and never double-counted across open/close
    * a net-credit (naked short) structure is refused outright
    * a position can never be closed on partial prices
"""
import pytest

import options_paper_engine as ope


@pytest.fixture
def book(tmp_path, monkeypatch):
    """Fresh isolated options book."""
    monkeypatch.setattr(ope, "DB_PATH", str(tmp_path / "opt.db"))
    monkeypatch.setattr(ope, "_DB_INITIALIZED", False)
    ope.ensure_db()
    return ope


def _leg(token="1001", side="BUY", strike=23850.0, ot="PE", premium=89.7,
         lots=1, lot_size=65):
    return {
        "tradingsymbol": f"NIFTY08SEP26{int(strike)}{ot}", "token": token,
        "underlying": "NIFTY", "expiry": "2026-09-08", "strike": strike,
        "option_type": ot, "side": side, "lots": lots, "lot_size": lot_size,
        "entry_premium": premium, "is_index": True,
    }


def _open_long_put(book, premium=89.7, lots=1):
    return book.open_strategy(
        "LONG_PUT", "NIFTY", "2026-09-08", [_leg(premium=premium, lots=lots)],
        lots=lots, direction="BEARISH", entry_spot=23873.45,
        target_premium=premium * 1.5, stop_premium=premium * 0.6,
    )


# ── charges ────────────────────────────────────────────────────────────────

def test_charges_flat_brokerage_per_order():
    """Options brokerage is Rs 20 FLAT per order, not a percentage."""
    legs = [{"side": "BUY", "qty": 65, "entry_premium": 100.0,
             "exit_premium": 120.0}]
    c = ope.calculate_option_charges(legs)
    assert c["orders"] == 2                       # entry + exit
    assert c["brokerage"] == pytest.approx(40.0)  # 2 x Rs 20


def test_charges_entry_only_counts_one_order():
    legs = [{"side": "BUY", "qty": 65, "entry_premium": 100.0}]
    c = ope.calculate_option_charges(legs, include_exit=False)
    assert c["orders"] == 1
    assert c["brokerage"] == pytest.approx(20.0)
    assert c["stt"] == 0.0            # a BUY entry has no sell turnover


def test_stt_applies_to_sell_side_only():
    """Long option: STT hits the EXIT (the sell). 0.1% of sell premium."""
    legs = [{"side": "BUY", "qty": 100, "entry_premium": 10.0,
             "exit_premium": 20.0}]
    c = ope.calculate_option_charges(legs)
    assert c["sell_turnover"] == pytest.approx(2000.0)
    assert c["stt"] == pytest.approx(2000.0 * ope._OPT_STT_PCT)


def test_short_leg_pays_stt_on_entry():
    """A SELL entry is the taxable sale, so STT applies at entry."""
    legs = [{"side": "SELL", "qty": 100, "entry_premium": 20.0,
             "exit_premium": 10.0}]
    c = ope.calculate_option_charges(legs)
    assert c["sell_turnover"] == pytest.approx(2000.0)
    assert c["buy_turnover"] == pytest.approx(1000.0)


def test_charges_scale_with_legs():
    one = ope.calculate_option_charges([{"side": "BUY", "qty": 65,
                                         "entry_premium": 90.0,
                                         "exit_premium": 90.0}])
    two = ope.calculate_option_charges([
        {"side": "BUY", "qty": 65, "entry_premium": 90.0, "exit_premium": 90.0},
        {"side": "SELL", "qty": 65, "entry_premium": 13.0, "exit_premium": 13.0},
    ])
    assert two["orders"] == 4
    assert two["total"] > one["total"]


def test_charges_ignore_zero_qty_legs():
    c = ope.calculate_option_charges([{"side": "BUY", "qty": 0,
                                       "entry_premium": 90.0}])
    assert c["orders"] == 0 and c["total"] == 0.0


# ── open ───────────────────────────────────────────────────────────────────

def test_open_deducts_debit_plus_charges(book):
    start = book.get_portfolio_state()["cash"]
    pid = _open_long_put(book)
    assert pid is not None

    pos = book.get_position(pid)
    debit = 89.7 * 65
    assert pos["net_debit_total"] == pytest.approx(debit)

    entry_charges = book.calculate_option_charges(pos["legs"],
                                                  include_exit=False)["total"]
    end = book.get_portfolio_state()["cash"]
    assert end == pytest.approx(start - debit - entry_charges, abs=0.02)


def test_open_records_legs(book):
    pid = _open_long_put(book)
    legs = book.get_position(pid)["legs"]
    assert len(legs) == 1
    assert legs[0]["qty"] == 65
    assert legs[0]["side"] == "BUY"
    assert legs[0]["exit_premium"] is None


def test_net_credit_structure_is_refused(book):
    """Naked shorts need SPAN margin we do not model — must be rejected."""
    assert book.open_strategy("SHORT_PUT", "NIFTY", "2026-09-08",
                              [_leg(side="SELL")], lots=1) is None


def test_credit_spread_is_refused(book):
    legs = [_leg(token="A", side="SELL", strike=23850, premium=89.7),
            _leg(token="B", side="BUY", strike=23800, premium=70.0)]
    assert book.open_strategy("CREDIT_SPREAD", "NIFTY", "2026-09-08",
                              legs, lots=1) is None


def test_insufficient_cash_refused(book):
    assert _open_long_put(book, premium=89.7, lots=1000) is None


def test_bad_leg_refused(book):
    assert book.open_strategy("LONG_PUT", "NIFTY", "2026-09-08",
                              [{"side": "BUY"}], lots=1) is None
    assert book.open_strategy("LONG_PUT", "NIFTY", "2026-09-08", [],
                              lots=1) is None


def test_debit_spread_max_profit_is_width_minus_debit(book):
    legs = [_leg(token="A", side="BUY", strike=23850, premium=89.7),
            _leg(token="B", side="SELL", strike=23500, premium=12.9)]
    pid = book.open_strategy("BEAR_PUT_SPREAD", "NIFTY", "2026-09-08", legs,
                             lots=1, direction="BEARISH")
    pos = book.get_position(pid)
    debit = (89.7 - 12.9) * 65
    assert pos["max_profit"] == pytest.approx((23850 - 23500) * 65 - debit)


def test_breakeven_for_long_put(book):
    pid = _open_long_put(book)
    assert book.get_position(pid)["breakeven"] == pytest.approx(23850 - 89.7)


def test_breakeven_for_long_call(book):
    pid = book.open_strategy("LONG_CALL", "NIFTY", "2026-09-08",
                             [_leg(ot="CE", premium=128.9)], lots=1)
    assert book.get_position(pid)["breakeven"] == pytest.approx(23850 + 128.9)


# ── valuation ──────────────────────────────────────────────────────────────

def test_position_value_signs_long_and_short(book):
    legs = [_leg(token="A", side="BUY", strike=23850, premium=89.7),
            _leg(token="B", side="SELL", strike=23500, premium=12.9)]
    pid = book.open_strategy("BEAR_PUT_SPREAD", "NIFTY", "2026-09-08", legs,
                             lots=1)
    pos = book.get_position(pid)
    # long worth 100, short costs 20 to buy back -> net 80 x 65
    assert book.position_value(pos, {"A": 100.0, "B": 20.0}) == pytest.approx(80 * 65)


def test_position_value_none_when_leg_unpriced(book):
    pid = _open_long_put(book)
    pos = book.get_position(pid)
    assert book.position_value(pos, {"9999": 100.0}) is None


def test_mark_to_market_reports_unrealised(book):
    _open_long_put(book)
    mtm = book.mark_to_market({"1001": 134.55})
    assert len(mtm) == 1
    assert mtm[0]["unrealized_pct"] == pytest.approx(50.0, abs=0.1)


def test_portfolio_carries_at_cost_when_unpriced(book):
    _open_long_put(book)
    state = book.get_portfolio_state()
    assert state["marked_to_market"] is False
    assert state["positions_value"] == pytest.approx(state["cost_basis"])
    assert state["unrealized_pnl"] == 0.0


def test_portfolio_marks_to_market_when_priced(book):
    _open_long_put(book)
    state = book.get_portfolio_state({"1001": 134.55})
    assert state["marked_to_market"] is True
    assert state["unrealized_pnl"] > 0


# ── close ──────────────────────────────────────────────────────────────────

def test_close_conserves_cash(book):
    """The invariant: end_cash == start_cash + net_pnl. Always."""
    start = book.get_portfolio_state()["cash"]
    pid = _open_long_put(book)
    res = book.close_position(pid, {"1001": 134.55}, reason="TARGET")
    assert res is not None
    end = book.get_portfolio_state()["cash"]
    assert end == pytest.approx(start + res["net_pnl"], abs=0.02)


def test_close_net_is_gross_minus_charges(book):
    pid = _open_long_put(book)
    res = book.close_position(pid, {"1001": 134.55})
    assert res["gross_pnl"] == pytest.approx((134.55 - 89.7) * 65)
    assert res["net_pnl"] == pytest.approx(res["gross_pnl"] - res["charges_total"],
                                           abs=0.02)


def test_flat_round_trip_loses_exactly_the_charges(book):
    """No price move must produce a loss equal to the round-trip cost."""
    pid = _open_long_put(book)
    res = book.close_position(pid, {"1001": 89.7})
    assert res["gross_pnl"] == pytest.approx(0.0)
    assert res["net_pnl"] == pytest.approx(-res["charges_total"], abs=0.02)


def test_close_refuses_partial_pricing(book):
    legs = [_leg(token="A", side="BUY", strike=23850, premium=89.7),
            _leg(token="B", side="SELL", strike=23500, premium=12.9)]
    pid = book.open_strategy("BEAR_PUT_SPREAD", "NIFTY", "2026-09-08", legs,
                             lots=1)
    assert book.close_position(pid, {"A": 100.0}) is None
    assert book.get_position(pid)["status"] == "OPEN"


def test_close_twice_is_refused(book):
    pid = _open_long_put(book)
    assert book.close_position(pid, {"1001": 100.0}) is not None
    assert book.close_position(pid, {"1001": 100.0}) is None


def test_closed_trade_appears_in_history(book):
    pid = _open_long_put(book)
    book.close_position(pid, {"1001": 134.55}, reason="TARGET")
    closed = book.get_closed_trades()
    assert len(closed) == 1
    assert closed[0]["exit_reason"] == "TARGET"
    assert closed[0]["status"] == "CLOSED"
    assert book.get_open_positions() == []


def test_realized_pnl_accumulates(book):
    for _ in range(2):
        pid = _open_long_put(book)
        book.close_position(pid, {"1001": 100.0})
    state = book.get_portfolio_state()
    total = sum(t["net_pnl"] for t in book.get_closed_trades())
    assert state["realized_pnl"] == pytest.approx(total, abs=0.02)


def test_spread_close_conserves_cash(book):
    start = book.get_portfolio_state()["cash"]
    legs = [_leg(token="A", side="BUY", strike=23850, premium=89.7),
            _leg(token="B", side="SELL", strike=23500, premium=12.9)]
    pid = book.open_strategy("BEAR_PUT_SPREAD", "NIFTY", "2026-09-08", legs,
                             lots=1)
    res = book.close_position(pid, {"A": 200.0, "B": 30.0})
    end = book.get_portfolio_state()["cash"]
    assert end == pytest.approx(start + res["net_pnl"], abs=0.02)


# ── misc ───────────────────────────────────────────────────────────────────

def test_update_exits(book):
    pid = _open_long_put(book)
    assert book.update_exits(pid, target_premium=200.0, stop_premium=40.0)
    pos = book.get_position(pid)
    assert pos["target_premium"] == 200.0 and pos["stop_premium"] == 40.0


def test_reset_requires_confirm(book):
    with pytest.raises(ValueError):
        book.reset()


def test_reset_restores_capital(book):
    _open_long_put(book)
    book.reset(confirm=True)
    state = book.get_portfolio_state()
    assert state["cash"] == pytest.approx(ope.OPTIONS_CAPITAL)
    assert state["open_positions"] == 0
    assert state["realized_pnl"] == 0.0
