"""tests/test_options_strategy.py

Offline tests for options_strategy.py — trade construction, position sizing,
liquidity gating and exit rules. The chain is synthetic; nothing hits Angel.
"""
from datetime import date, timedelta

import pytest

import options_strategy as ost
import options_paper_engine as ope


LOT = 65


def _contract(strike, ot, ltp, oi_lots=500, vol_lots=100, bid=None, ask=None,
              lot_size=LOT):
    exp = (date.today() + timedelta(days=9)).isoformat()
    quote = {"ltp": ltp, "oi": oi_lots * lot_size, "volume": vol_lots * lot_size}
    if bid is not None:
        quote["bid"] = bid
    if ask is not None:
        quote["ask"] = ask
    return {
        "tradingsymbol": "NIFTY%d%s" % (strike, ot), "token": "%d%s" % (strike, ot),
        "underlying": "NIFTY", "expiry": exp, "strike": float(strike),
        "option_type": ot, "lot_size": lot_size, "is_index": True,
        "quote": quote,
    }


def _chain(spot=23873.45, atm=23850.0, dte_days=9, **overrides):
    """A 7-strike NIFTY chain with a plausible premium skew."""
    exp = (date.today() + timedelta(days=dte_days)).isoformat()
    ce = {23700: 220.0, 23750: 185.0, 23800: 152.0, 23850: 128.9,
          23900: 98.0, 23950: 74.0, 24000: 55.0}
    pe = {23700: 42.0, 23750: 55.0, 23800: 70.0, 23850: 89.7,
          23900: 112.0, 23950: 140.0, 24000: 176.0}
    rows = []
    for k in sorted(ce):
        rows.append({
            "strike": float(k),
            "CE": _contract(k, "CE", overrides.get("ce_%d" % k, ce[k])),
            "PE": _contract(k, "PE", overrides.get("pe_%d" % k, pe[k])),
        })
    return {"underlying": "NIFTY", "expiry": exp, "spot": spot, "atm": atm,
            "rows": rows, "quotes_available": True}


# ── sizing ─────────────────────────────────────────────────────────────────

def test_size_lots_respects_risk_budget():
    assert ost._size_lots(4992.0, 6000.0, 200000.0) == 1
    assert ost._size_lots(4992.0, 15000.0, 200000.0) == 3


def test_size_lots_respects_cash_when_tighter_than_risk():
    assert ost._size_lots(4992.0, 50000.0, 10000.0) == 2


def test_size_lots_returns_zero_rather_than_breaching_budget():
    """Never round up to 1 lot — that silently breaks the risk mandate."""
    assert ost._size_lots(8320.0, 6000.0, 200000.0) == 0


def test_size_lots_guards_bad_input():
    assert ost._size_lots(0.0, 6000.0, 200000.0) == 0
    assert ost._size_lots(-100.0, 6000.0, 200000.0) == 0


# ── liquidity ──────────────────────────────────────────────────────────────

def test_liquidity_normalises_to_lots():
    liq = ost._lot_liquidity({"oi": 1_778_920, "volume": 130_000}, LOT)
    assert liq["oi_lots"] == pytest.approx(27368.0, abs=1.0)
    assert liq["volume_lots"] == pytest.approx(2000.0, abs=1.0)


def test_liquidity_spread_pct_from_bid_ask():
    liq = ost._lot_liquidity({"oi": 1e6, "volume": 1e5, "bid": 99.0,
                              "ask": 101.0}, LOT)
    assert liq["spread_pct"] == pytest.approx(2.0)


def test_missing_depth_leaves_spread_none():
    assert ost._lot_liquidity({"oi": 1e6, "volume": 1e5}, LOT)["spread_pct"] is None


def test_illiquid_on_oi_or_volume_is_rejected():
    assert not ost._liquid_enough(ost._lot_liquidity({"oi": 10, "volume": 1e5}, LOT))
    assert not ost._liquid_enough(ost._lot_liquidity({"oi": 1e6, "volume": 10}, LOT))


def test_wide_spread_is_rejected():
    liq = ost._lot_liquidity({"oi": 1e6, "volume": 1e5, "bid": 80.0,
                              "ask": 120.0}, LOT)
    assert not ost._liquid_enough(liq)


def test_missing_spread_passes_on_oi_evidence():
    """Absence of depth is not evidence of a tight spread — but OI/vol suffice."""
    assert ost._liquid_enough(ost._lot_liquidity({"oi": 1e6, "volume": 1e5}, LOT))


# ── strike selection ───────────────────────────────────────────────────────

def test_long_strike_is_atm():
    assert ost._pick_long_strike(_chain(), "PE", 23873.45) == 23850.0


def test_short_strike_snaps_to_the_wall():
    """The whole point of the Vivek setup: sell where writers are defending."""
    ch = _chain()
    assert ost._pick_short_strike(ch, "PE", 23850.0, wall_strike=23700.0) == 23700.0
    assert ost._pick_short_strike(ch, "CE", 23850.0, wall_strike=24000.0) == 24000.0


def test_short_strike_falls_back_without_a_wall():
    ch = _chain()
    ce = ost._pick_short_strike(ch, "CE", 23850.0, wall_strike=None)
    pe = ost._pick_short_strike(ch, "PE", 23850.0, wall_strike=None)
    assert ce > 23850.0
    assert pe < 23850.0


def test_short_strike_ignores_wall_on_the_wrong_side():
    ch = _chain()
    # a call wall BELOW the long call strike cannot be the short leg
    got = ost._pick_short_strike(ch, "CE", 23850.0, wall_strike=23700.0)
    assert got > 23850.0


# ── propose_trade ──────────────────────────────────────────────────────────

def test_propose_bearish_builds_put_debit_spread():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0,
                          wall_strike=23700.0)
    assert p["ok"] is True
    assert p["strategy"] == ost.BEAR_PUT_SPREAD
    assert [l["side"] for l in p["legs"]] == [ope.BUY, ope.SELL]
    assert p["legs"][0]["strike"] == 23850.0
    assert p["legs"][1]["strike"] == 23700.0   # snapped to the put wall
    assert p["net_debit_per_unit"] == pytest.approx(89.7 - 42.0)


def test_propose_bullish_builds_call_debit_spread():
    p = ost.propose_trade("NIFTY", "BULLISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0,
                          wall_strike=24000.0)
    assert p["strategy"] == ost.BULL_CALL_SPREAD
    assert p["legs"][0]["option_type"] == "CE"
    assert p["legs"][1]["strike"] == 24000.0


def test_max_loss_equals_total_debit():
    """Defined risk: a debit spread cannot lose more than it cost."""
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0)
    assert p["max_loss"] == p["total_debit"]
    assert p["total_debit"] <= 6000.0


def test_max_profit_is_width_minus_debit():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0,
                          wall_strike=23700.0)
    width = 23850.0 - 23700.0
    expected = (width - p["net_debit_per_unit"]) * p["lot_size"] * p["lots"]
    assert p["max_profit"] == pytest.approx(expected)


def test_naked_long_when_spread_disabled():
    p = ost.propose_trade("NIFTY", "BULLISH", chain=_chain(),
                          risk_amount=20000.0, cash=200000.0,
                          prefer_spread=False)
    assert p["strategy"] == ost.LONG_CALL
    assert len(p["legs"]) == 1


def test_target_and_stop_derived_from_debit():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0)
    d = p["net_debit_per_unit"]
    assert p["target_premium"] == pytest.approx(round(d * 1.5, 2))
    assert p["stop_premium"] == pytest.approx(round(d * 0.6, 2))


def test_unaffordable_trade_is_refused_with_reason():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=100.0, cash=200000.0)
    assert p["ok"] is False
    assert "exceeds risk budget" in p["reason"]


def test_unquoted_chain_is_refused():
    ch = _chain()
    ch["quotes_available"] = False
    p = ost.propose_trade("NIFTY", "BEARISH", chain=ch, risk_amount=6000.0,
                          cash=200000.0)
    assert p["ok"] is False and "unavailable" in p["reason"]


def test_expiry_too_close_is_refused():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(dte_days=1),
                          risk_amount=6000.0, cash=200000.0)
    assert p["ok"] is False and "too close" in p["reason"]


def test_expiry_too_far_is_refused():
    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(dte_days=90),
                          risk_amount=6000.0, cash=200000.0)
    assert p["ok"] is False and "too far" in p["reason"]


def test_illiquid_long_leg_is_refused():
    ch = _chain()
    row = [r for r in ch["rows"] if r["strike"] == 23850.0][0]
    row["PE"]["quote"]["oi"] = 10
    p = ost.propose_trade("NIFTY", "BEARISH", chain=ch, risk_amount=6000.0,
                          cash=200000.0)
    assert p["ok"] is False and "illiquid" in p["reason"]


def test_illiquid_short_leg_degrades_to_naked_long():
    """A bad short leg must not block the trade — just drop the spread."""
    ch = _chain()
    for r in ch["rows"]:
        if r["strike"] != 23850.0:
            r["PE"]["quote"]["oi"] = 10
    p = ost.propose_trade("NIFTY", "BEARISH", chain=ch, risk_amount=20000.0,
                          cash=200000.0)
    assert p["ok"] is True and p["strategy"] == ost.LONG_PUT


def test_invalid_bias_returns_none():
    assert ost.propose_trade("NIFTY", "SIDEWAYS", chain=_chain()) is None
    assert ost.propose_trade("NIFTY", "", chain=_chain()) is None


def test_proposal_is_accepted_by_the_engine(tmp_path, monkeypatch):
    """End-to-end contract: what propose_trade emits, open_strategy accepts."""
    monkeypatch.setattr(ope, "DB_PATH", str(tmp_path / "opt.db"))
    monkeypatch.setattr(ope, "_DB_INITIALIZED", False)
    ope.ensure_db()

    p = ost.propose_trade("NIFTY", "BEARISH", chain=_chain(),
                          risk_amount=6000.0, cash=200000.0,
                          wall_strike=23700.0)
    pid = ope.open_strategy(p["strategy"], p["underlying"], p["expiry"],
                            p["legs"], lots=p["lots"], direction=p["bias"],
                            entry_spot=p["spot"],
                            target_premium=p["target_premium"],
                            stop_premium=p["stop_premium"])
    assert pid is not None
    pos = ope.get_position(pid)
    assert pos["net_debit_total"] == pytest.approx(p["total_debit"])


# ── build_from_observation ─────────────────────────────────────────────────

def _obs(bias="BEARISH", kind="RESISTANCE_CALL_OI"):
    return {
        "symbol": "NIFTY", "spot": 23873.45, "bias": bias,
        "expiry": (date.today() + timedelta(days=9)).isoformat(),
        "watchlist": [{"kind": kind}],
        "top_match": {"kind": kind, "level": 23999.55, "strike": 24000.0,
                      "oi_ratio": 6.64, "gap_pct": 0.002, "bias": bias},
        "call_wall": {"strike": 24000.0}, "put_wall": {"strike": 23700.0},
    }


def test_build_from_observation_uses_put_wall_when_bearish(monkeypatch):
    seen = {}

    def spy(underlying, bias, **kw):
        seen.update(kw)
        seen["bias"] = bias
        return {"ok": True}

    monkeypatch.setattr(ost, "propose_trade", spy)
    ost.build_from_observation(_obs("BEARISH"))
    assert seen["bias"] == "BEARISH"
    assert seen["wall_strike"] == 23700.0
    assert seen["signal_source"] == "oi_confluence"


def test_build_from_observation_uses_call_wall_when_bullish(monkeypatch):
    seen = {}
    monkeypatch.setattr(ost, "propose_trade",
                        lambda u, b, **kw: seen.update(kw) or {"ok": True})
    ost.build_from_observation(_obs("BULLISH", "SUPPORT_PUT_OI"))
    assert seen["wall_strike"] == 24000.0


def test_build_from_observation_skips_empty_and_errored(monkeypatch):
    monkeypatch.setattr(ost, "propose_trade",
                        lambda *a, **k: pytest.fail("should not be called"))
    assert ost.build_from_observation({}) is None
    assert ost.build_from_observation({"error": "throttled"}) is None
    assert ost.build_from_observation({"watchlist": []}) is None


def test_build_from_observation_carries_reason(monkeypatch):
    seen = {}
    monkeypatch.setattr(ost, "propose_trade",
                        lambda u, b, **kw: seen.update(kw) or {"ok": True})
    ost.build_from_observation(_obs())
    assert "oi_ratio=6.64x" in seen["reason"]


# ── evaluate_exit ──────────────────────────────────────────────────────────

def _pos(cost=4992.0, target=115.2, stop=46.08, lots=1, lot_size=LOT):
    return {"id": 1, "net_debit_total": cost, "lots": lots,
            "lot_size": lot_size, "target_premium": target,
            "stop_premium": stop, "expiry": "2026-09-08"}


def test_exit_holds_inside_the_band():
    r = ost.evaluate_exit(_pos(), current_value=5200.0, dte=9)
    assert r["action"] == "HOLD"
    assert r["unrealized_pnl"] == pytest.approx(208.0)


def test_exit_on_target():
    r = ost.evaluate_exit(_pos(), current_value=115.2 * LOT, dte=9)
    assert r["action"] == "EXIT" and r["reason"] == "TARGET"


def test_exit_on_stop():
    r = ost.evaluate_exit(_pos(), current_value=46.0 * LOT, dte=9)
    assert r["action"] == "EXIT" and r["reason"] == "STOP"


def test_time_stop_outranks_target():
    """Near expiry, exit regardless — theta beats a paper profit."""
    r = ost.evaluate_exit(_pos(), current_value=115.2 * LOT, dte=0.5)
    assert r["action"] == "EXIT" and r["reason"] == "TIME_STOP"


def test_time_stop_works_without_a_price():
    r = ost.evaluate_exit(_pos(), current_value=None, dte=0.5)
    assert r["action"] == "EXIT" and r["reason"] == "TIME_STOP"


def test_unpriced_position_never_invents_a_pnl_exit():
    r = ost.evaluate_exit(_pos(), current_value=None, dte=9)
    assert r["action"] == "HOLD"
    assert r["unrealized_pnl"] is None


def test_unrealized_pct_is_relative_to_cost():
    r = ost.evaluate_exit(_pos(cost=5000.0), current_value=7500.0, dte=9)
    assert r["unrealized_pct"] == pytest.approx(50.0)


def test_exit_scales_per_unit_across_multiple_lots():
    """Per-unit comparison must not break when lots > 1."""
    pos = _pos(cost=4992.0 * 3, lots=3)
    r = ost.evaluate_exit(pos, current_value=115.2 * LOT * 3, dte=9)
    assert r["action"] == "EXIT" and r["reason"] == "TARGET"
