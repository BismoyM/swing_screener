"""tests/test_options_chain.py

Offline tests for options_chain.py — the NFO contract master, chain assembly
and Black-Scholes maths. No network: contracts are injected via
load_contracts_from() and quotes are monkeypatched.
"""
import math
from datetime import date, datetime, timedelta

import pytest

import options_chain as oc


# ── fixtures ───────────────────────────────────────────────────────────────

def _raw(symbol, name, expiry, strike_x100, lot, itype="OPTIDX", token="1"):
    """A raw Angel scrip-master row (strike and tick are x100 in the feed)."""
    return {
        "token": token, "symbol": symbol, "name": name, "expiry": expiry,
        "strike": str(strike_x100), "lotsize": str(lot),
        "instrumenttype": itype, "exch_seg": "NFO", "tick_size": "5.000000",
    }


def _future(days):
    return (date.today() + timedelta(days=days))


def _exp_raw(days):
    return _future(days).strftime("%d%b%Y").upper()


@pytest.fixture
def chain_contracts():
    """A synthetic NIFTY chain: 5 strikes x CE/PE on two expiries."""
    rows = []
    tok = 1000
    for days in (7, 14):
        exp = _exp_raw(days)
        for strike in (23800, 23850, 23900, 23950, 24000):
            for ot in ("CE", "PE"):
                tok += 1
                rows.append(_raw(f"NIFTY{exp}{strike}{ot}", "NIFTY", exp,
                                 strike * 100, 65, token=str(tok)))
    normalised = [oc._normalise(r) for r in rows]
    oc.load_contracts_from([n for n in normalised if n])
    yield oc._contracts
    oc.load_contracts_from([])


# ── master parsing ─────────────────────────────────────────────────────────

def test_parse_expiry_uppercase_month():
    assert oc._parse_expiry("08SEP2026") == date(2026, 9, 8)


def test_parse_expiry_bad_input_returns_none():
    assert oc._parse_expiry("notadate") is None
    assert oc._parse_expiry("") is None


def test_normalise_divides_strike_and_tick_by_100():
    """Angel encodes strike/tick as paise x100 — a raw read would be 100x off."""
    row = _raw("NIFTY08SEP2623850CE", "NIFTY", "08SEP2026", 2385000, 65)
    got = oc._normalise(row)
    assert got["strike"] == 23850.0
    assert got["tick_size"] == 0.05
    assert got["lot_size"] == 65
    assert got["option_type"] == "CE"
    assert got["expiry"] == "2026-09-08"
    assert got["is_index"] is True


def test_normalise_rejects_futures_and_bad_rows():
    assert oc._normalise(_raw("NIFTYFUT", "NIFTY", "08SEP2026", 0, 65,
                              itype="FUTIDX")) is None
    # no CE/PE suffix
    assert oc._normalise(_raw("NIFTYXX", "NIFTY", "08SEP2026", 100, 65)) is None
    # zero lot size
    assert oc._normalise(_raw("NIFTY08SEP2623850CE", "NIFTY", "08SEP2026",
                              100, 0)) is None


def test_option_type_detection():
    assert oc._option_type_of("NIFTY23850CE") == "CE"
    assert oc._option_type_of("NIFTY23850PE") == "PE"
    assert oc._option_type_of("NIFTYFUT") is None


# ── lookups ────────────────────────────────────────────────────────────────

def test_expiries_sorted_and_future_only(chain_contracts):
    exps = oc.get_expiries("NIFTY")
    assert exps == sorted(exps)
    assert len(exps) == 2
    assert all(date.fromisoformat(e) >= date.today() for e in exps)


def test_nearest_expiry_respects_min_days(chain_contracts):
    near = oc.nearest_expiry("NIFTY", min_days=0)
    far = oc.nearest_expiry("NIFTY", min_days=10)
    assert near != far
    assert (date.fromisoformat(far) - date.today()).days >= 10


def test_strikes_and_step(chain_contracts):
    exp = oc.nearest_expiry("NIFTY")
    assert oc.get_strikes("NIFTY", exp) == [23800, 23850, 23900, 23950, 24000]
    assert oc.strike_step("NIFTY", exp) == 50


def test_atm_picks_closest_listed_strike(chain_contracts):
    exp = oc.nearest_expiry("NIFTY")
    assert oc.atm_strike("NIFTY", 23873.45, exp) == 23850.0
    assert oc.atm_strike("NIFTY", 23880.0, exp) == 23900.0


def test_find_contract_and_symbol(chain_contracts):
    exp = oc.nearest_expiry("NIFTY")
    c = oc.find_contract("NIFTY", exp, 23900, "PE")
    assert c is not None and c["option_type"] == "PE"
    assert oc.find_by_symbol(c["tradingsymbol"])["token"] == c["token"]
    assert oc.find_contract("NIFTY", exp, 99999, "CE") is None


def test_underlyings_filter_by_kind(chain_contracts):
    assert "NIFTY" in oc.get_underlyings("index")
    assert oc.get_underlyings("stock") == []


# ── chain assembly ─────────────────────────────────────────────────────────

def test_build_chain_marks_quotes_unavailable(monkeypatch, chain_contracts):
    """A throttled broker must yield quotes_available=False, not silent zeros."""
    monkeypatch.setattr(oc, "get_quotes", lambda contracts: {})
    chain = oc.build_chain("NIFTY", width=1, spot=23873.45)
    assert chain["quotes_available"] is False
    assert chain["atm"] == 23850.0
    assert chain["rows"]


def test_build_chain_attaches_quotes(monkeypatch, chain_contracts):
    def fake_quotes(contracts):
        return {str(c["token"]): {"token": str(c["token"]), "ltp": 100.0,
                                  "oi": 500000.0, "volume": 1000.0}
                for c in contracts}
    monkeypatch.setattr(oc, "get_quotes", fake_quotes)
    chain = oc.build_chain("NIFTY", width=1, spot=23873.45)
    assert chain["quotes_available"] is True
    mid = [r for r in chain["rows"] if r["strike"] == 23850.0][0]
    assert mid["CE"]["quote"]["ltp"] == 100.0
    assert mid["PE"]["quote"]["oi"] == 500000.0


def test_build_chain_width_limits_rows(monkeypatch, chain_contracts):
    monkeypatch.setattr(oc, "get_quotes", lambda c: {})
    chain = oc.build_chain("NIFTY", width=1, spot=23873.45)
    # ATM +/- 1 strike = 3 rows
    assert len(chain["rows"]) == 3


# ── Black-Scholes ──────────────────────────────────────────────────────────

def test_bs_put_call_parity():
    """C - P == S - K*exp(-rT) must hold or the pricing is wrong."""
    S, K, T, r, sig = 23873.0, 23850.0, 0.02, 0.065, 0.13
    call = oc.bs_price(S, K, T, r, sig, "CE")
    put = oc.bs_price(S, K, T, r, sig, "PE")
    assert call - put == pytest.approx(S - K * math.exp(-r * T), abs=1e-6)


def test_bs_price_zero_vol_is_intrinsic():
    assert oc.bs_price(100, 90, 0.5, 0.05, 0.0, "CE") == 10.0
    assert oc.bs_price(100, 110, 0.5, 0.05, 0.0, "PE") == 10.0
    assert oc.bs_price(100, 110, 0.5, 0.05, 0.0, "CE") == 0.0


def test_bs_price_expired_is_intrinsic():
    assert oc.bs_price(100, 90, 0.0, 0.05, 0.2, "CE") == 10.0
    assert oc.bs_price(100, 90, 0.0, 0.05, 0.2, "PE") == 0.0


def test_call_price_rises_with_vol_and_spot():
    base = oc.bs_price(100, 100, 0.25, 0.06, 0.20, "CE")
    assert oc.bs_price(100, 100, 0.25, 0.06, 0.35, "CE") > base
    assert oc.bs_price(105, 100, 0.25, 0.06, 0.20, "CE") > base


def test_greeks_signs_and_bounds():
    g_call = oc.bs_greeks(100, 100, 0.25, 0.06, 0.25, "CE")
    g_put = oc.bs_greeks(100, 100, 0.25, 0.06, 0.25, "PE")

    assert 0.0 < g_call["delta"] < 1.0
    assert -1.0 < g_put["delta"] < 0.0
    # long options: gamma/vega positive, theta negative (time decay)
    assert g_call["gamma"] > 0 and g_put["gamma"] > 0
    assert g_call["vega"] > 0 and g_put["vega"] > 0
    assert g_call["theta"] < 0 and g_put["theta"] < 0


def test_atm_call_delta_near_half():
    g = oc.bs_greeks(100, 100, 0.08, 0.065, 0.20, "CE")
    assert 0.45 < g["delta"] < 0.62


def test_greeks_degenerate_inputs_are_directional():
    itm = oc.bs_greeks(120, 100, 0.0, 0.06, 0.2, "CE")
    otm = oc.bs_greeks(80, 100, 0.0, 0.06, 0.2, "CE")
    assert itm["delta"] == 1.0 and otm["delta"] == 0.0
    assert itm["gamma"] == 0.0


def test_implied_vol_round_trips():
    S, K, T, r, sig = 23873.0, 23850.0, 0.019, 0.065, 0.144
    px = oc.bs_price(S, K, T, r, sig, "CE")
    assert oc.implied_vol(px, S, K, T, r, "CE") == pytest.approx(sig, abs=1e-3)


def test_implied_vol_rejects_impossible_price():
    # below intrinsic -> no solution
    assert oc.implied_vol(1.0, 120, 100, 0.25, 0.06, "CE") is None
    assert oc.implied_vol(0.0, 100, 100, 0.25, 0.06, "CE") is None


def test_years_to_expiry_positive_and_floored():
    future = (date.today() + timedelta(days=7)).isoformat()
    t = oc.years_to_expiry(future)
    assert 0.015 < t < 0.025
    # expiry already past still returns a small positive floor, never zero
    past = (date.today() - timedelta(days=5)).isoformat()
    assert oc.years_to_expiry(past) > 0


def test_enrich_greeks_returns_iv_and_dte(chain_contracts):
    exp = oc.nearest_expiry("NIFTY")
    contract = oc.find_contract("NIFTY", exp, 23850, "CE")
    S = 23873.45
    T = oc.years_to_expiry(exp)
    premium = oc.bs_price(S, 23850, T, oc.DEFAULT_RATE, 0.15, "CE")
    got = oc.enrich_greeks(contract, premium, S)
    assert got["iv"] == pytest.approx(0.15, abs=5e-3)
    assert got["days_to_expiry"] > 0
    assert 0.0 < got["delta"] < 1.0
