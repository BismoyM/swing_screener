"""Expiry settlement in options_paper_runner (2026-11-10 review fixes).  ai_assisted: true"""
import sys
import types
from datetime import datetime

import pandas as pd
import pytest

import options_paper_runner as r

POS = {"underlying": "NIFTY", "expiry": "2026-11-24",
       "legs": [{"token": "1", "strike": 24000, "option_type": "CE"},
                {"token": "2", "strike": 24200, "option_type": "CE"}]}


def _fake_oc(monkeypatch, candles=None, spot=None):
    calls = {"spot": 0}

    def get_spot(_u):
        calls["spot"] += 1
        return spot
    mod = types.SimpleNamespace(get_underlying_candles=lambda *a, **k: candles, get_spot=get_spot)
    monkeypatch.setitem(sys.modules, "options_chain", mod)
    return calls


def _candles(rows):
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d, _ in rows])
    return pd.DataFrame({"Close": [c for _, c in rows]}, index=idx)


def test_no_settlement_during_the_expiry_session(monkeypatch):
    calls = _fake_oc(monkeypatch, candles=_candles([("2026-11-24", 24100.0)]), spot=24100.0)
    assert r._expiry_settlement_exits(POS, now=datetime(2026, 11, 24, 10, 0)) == (None, None)
    assert calls["spot"] == 0


def test_settles_after_close_on_expiry_day_from_the_daily_close(monkeypatch):
    _fake_oc(monkeypatch, candles=_candles([("2026-11-23", 23900.0), ("2026-11-24", 24100.0)]), spot=99999.0)
    exits, spot = r._expiry_settlement_exits(POS, now=datetime(2026, 11, 24, 15, 45))
    assert spot == 24100.0 and exits == {"1": 100.0, "2": 0.0}


def test_utc_stamped_candle_is_read_as_the_ist_day(monkeypatch):
    # 18:30 UTC on the 23rd == midnight IST on the 24th (the expiry-day bar)
    c = pd.DataFrame({"Close": [24100.0]}, index=pd.DatetimeIndex([pd.Timestamp("2026-11-23 18:30", tz="UTC")]))
    _fake_oc(monkeypatch, candles=c, spot=None)
    exits, spot = r._expiry_settlement_exits(POS, now=datetime(2026, 11, 26, 10, 0))
    assert spot == 24100.0


def test_old_expiry_never_settles_against_todays_live_spot(monkeypatch):
    calls = _fake_oc(monkeypatch, candles=None, spot=26000.0)     # candle lookup failed (throttled)
    assert r._expiry_settlement_exits(POS, now=datetime(2026, 12, 4, 11, 0)) == (None, None)
    assert calls["spot"] == 0


def test_old_expiry_without_its_own_bar_waits_unless_later_bars_exist(monkeypatch):
    # feed stops before the expiry -> no reliable level yet
    _fake_oc(monkeypatch, candles=_candles([("2026-11-20", 23800.0)]), spot=26000.0)
    assert r._expiry_settlement_exits(POS, now=datetime(2026, 12, 4, 11, 0)) == (None, None)
    # holiday-shifted: bars exist after the expiry date but none on it -> last close on/before it
    _fake_oc(monkeypatch, candles=_candles([("2026-11-23", 24050.0), ("2026-11-25", 24500.0)]), spot=26000.0)
    exits, spot = r._expiry_settlement_exits(POS, now=datetime(2026, 12, 4, 11, 0))
    assert spot == 24050.0


def test_live_spot_fallback_only_on_expiry_day_after_close(monkeypatch):
    _fake_oc(monkeypatch, candles=None, spot=24150.0)
    exits, spot = r._expiry_settlement_exits(POS, now=datetime(2026, 11, 24, 15, 50))
    assert spot == 24150.0 and exits["1"] == pytest.approx(150.0)
