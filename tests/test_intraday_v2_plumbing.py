"""Offline tests for the intraday_v2 entry path in intraday_paper_runner (no broker, no DB)."""
from unittest.mock import MagicMock

import pytest

import intraday_paper_runner as runner
import intraday_v2


@pytest.fixture
def fake_engine(monkeypatch):
    eng = MagicMock()
    eng.get_open_positions.return_value = []
    eng.get_position_by_symbol.return_value = None
    eng.get_portfolio_state.return_value = {"cash": 200_000.0, "initial_capital": 200_000.0}
    eng.open_position.return_value = 1
    monkeypatch.setattr(runner, "engine", eng)
    monkeypatch.setattr(runner, "_ltp", lambda sym, fallback=None: fallback)
    monkeypatch.setattr(runner, "_log_summary", lambda *a, **k: None)
    return eng


def _sig(sym, price=1000.0, stop=985.0, target=1030.0, setup="V2:test", rank=0):
    return {"symbol": sym, "decision": "BUY NOW", "price": price, "stop": stop,
            "target": target, "setup_type": setup, "entry_reason": "test", "rank": rank}


def _summary():
    return {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [],
            "signals_seen": 0}


def test_strategy_stop_and_target_are_used_exactly(fake_engine, monkeypatch):
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: [_sig("AAA")])
    out = runner._run_v2_entries(False, _summary())
    kw = fake_engine.open_position.call_args.kwargs
    assert kw["stop_loss"] == 985.0 and kw["target"] == 1030.0      # no VWAP/fixed-% substitution
    assert kw["entry_price"] == pytest.approx(1000.6)                # 0.03%/side slippage booked
    assert kw["shares"] == int(198_000 / 1000.6) and kw["setup_type"] == "V2:test"  # 1 pick: all of Rs1.98L
    assert out["entered"][0]["symbol"] == "AAA"


def test_hold_to_squareoff_target_is_unreachable(fake_engine, monkeypatch):
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: [_sig("AAA", target=None)])
    runner._run_v2_entries(False, _summary())
    assert fake_engine.open_position.call_args.kwargs["target"] == pytest.approx(10 * 1000.6)


def test_capacity_is_top_k_per_day_and_priority(fake_engine, monkeypatch):
    assert intraday_v2.TOP_K == 2                                            # the locked config
    sigs = [_sig("CCC", rank=2), _sig("AAA", rank=0), _sig("BBB", rank=1)]
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: sigs)
    out = runner._run_v2_entries(False, _summary())
    assert [e["symbol"] for e in out["entered"]] == ["AAA", "BBB"]          # rank order
    assert {"symbol": "CCC", "reason": "daily_trade_cap"} in out["skipped"]


def test_todays_v2_entries_use_up_slots_and_cash_is_split_equally(fake_engine, monkeypatch):
    from datetime import date
    today = date.today().isoformat()
    fake_engine.get_open_positions.return_value = [{"setup_type": "V2:x", "entry_date": today}]
    fake_engine.get_closed_trades.return_value = []
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: [_sig("AAA"), _sig("BBB")])
    out = runner._run_v2_entries(False, _summary())
    assert [e["symbol"] for e in out["entered"]] == ["AAA"]              # 1 slot left of 2
    fake_engine.get_open_positions.return_value = []
    fake_engine.get_portfolio_state.return_value = {"cash": 120_000.0, "initial_capital": 200_000.0}
    fake_engine.open_position.reset_mock()
    monkeypatch.setattr(intraday_v2, "get_signals",
                        lambda now=None, dry_run=False: [_sig("A1"), _sig("A2"), _sig("A3")])
    runner._run_v2_entries(False, _summary())
    sizes = [c.kwargs["shares"] for c in fake_engine.open_position.call_args_list]
    assert sizes == [int(60_000 / 1000.6)] * 2                            # short pool: cash/2 each


def test_two_picks_split_the_notional_not_double_it(fake_engine, monkeypatch):
    """The backtest split Rs1.98L over the day's picks. With a large pool, two picks must get
    Rs99k each -- not Rs1.98L each."""
    fake_engine.get_portfolio_state.return_value = {"cash": 500_000.0, "initial_capital": 500_000.0}
    monkeypatch.setattr(intraday_v2, "get_signals",
                        lambda now=None, dry_run=False: [_sig("AAA"), _sig("BBB", rank=1)])
    runner._run_v2_entries(False, _summary())
    sizes = [c.kwargs["shares"] for c in fake_engine.open_position.call_args_list]
    assert sizes == [int(99_000 / 1000.6)] * 2


def test_non_v2_and_invalid_signals_are_ignored(fake_engine, monkeypatch):
    sigs = [_sig("OLD", setup="Momentum Swing"),          # legacy setup label: ignored
            _sig("BAD", stop=1005.0),                     # stop above price: invalid plan
            {**_sig("WAIT"), "decision": "WATCH"}]        # not BUY NOW
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: sigs)
    out = runner._run_v2_entries(False, _summary())
    assert out["entered"] == []
    assert {"symbol": "BAD", "reason": "invalid_plan_or_no_cash"} in out["skipped"]
    fake_engine.open_position.assert_not_called()


def test_dry_run_writes_nothing(fake_engine, monkeypatch):
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: [_sig("AAA")])
    out = runner._run_v2_entries(True, _summary())
    fake_engine.open_position.assert_not_called()
    assert out["entered"][0]["dry_run"] is True


def test_strategy_exception_is_contained(fake_engine, monkeypatch):
    def boom(now=None, dry_run=False):
        raise RuntimeError("feed down")
    monkeypatch.setattr(intraday_v2, "get_signals", boom)
    out = runner._run_v2_entries(False, _summary())
    assert out["entered"] == [] and "feed down" in out["errors"][0]["error"]


def test_ratchet_follows_the_strategy_flag(fake_engine, monkeypatch):
    pos = {"id": 1, "symbol": "AAA", "entry_price": 100.0, "stop_loss": 98.0, "initial_stop_loss": 98.0,
           "target": 110.0, "setup_type": "V2:test"}
    s = _summary()
    monkeypatch.setattr(intraday_v2, "USE_RATCHET", False)
    assert runner._apply_trailing_stop(pos, 104.0, True, s) == 98.0       # +2R: flag off, stop untouched
    monkeypatch.setattr(intraday_v2, "USE_RATCHET", True)
    assert runner._apply_trailing_stop(pos, 104.0, True, s) == pytest.approx(101.6)  # +1.6R -> +0.8R
    legacy = {**pos, "setup_type": "Trend Continuation (strong ADX)"}
    monkeypatch.setattr(intraday_v2, "USE_RATCHET", False)
    assert runner._apply_trailing_stop(legacy, 104.0, True, s) > 98.0     # legacy always ratchets


def test_switches_are_not_overridable():
    import intraday_overrides as ovr
    assert "SIGNAL_SOURCE" not in ovr.ALLOWED_PARAMS
    assert "ENTRIES_ENABLED" not in ovr.ALLOWED_PARAMS


def test_run_scan_routes_to_v2_and_never_calls_legacy_engine(fake_engine, monkeypatch):
    import sys
    legacy = MagicMock()
    monkeypatch.setitem(sys.modules, "intraday_entry", legacy)
    monkeypatch.setattr(runner, "ENTRIES_ENABLED", True)
    monkeypatch.setattr(runner, "SIGNAL_SOURCE", "v2")
    for name in ("_force_close_stale", "_manage_open_positions"):
        monkeypatch.setattr(runner, name, lambda *a, **k: None)
    monkeypatch.setattr(runner, "_is_squareoff_time", lambda: False)
    monkeypatch.setattr(runner, "_is_market_open", lambda *a, **k: True)
    monkeypatch.setattr(runner, "_entries_allowed", lambda *a, **k: False)   # v2 must not depend on it
    monkeypatch.setattr(runner, "_todays_entry_count", lambda: 0)
    fake_engine.get_portfolio_state.return_value = {"cash": 200_000.0, "initial_capital": 200_000.0,
                                                    "today_pnl": 0.0}
    calls = []
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: calls.append(1) or [_sig("AAA")])
    out = runner.run_scan(dry_run=True)
    assert calls and out["entered"][0]["symbol"] == "AAA"
    legacy.get_intraday_signals.assert_not_called()


def test_entries_off_blocks_v2_without_calling_the_strategy(fake_engine, monkeypatch):
    monkeypatch.setattr(runner, "ENTRIES_ENABLED", False)
    monkeypatch.setattr(runner, "SIGNAL_SOURCE", "v2")
    managed = []
    monkeypatch.setattr(runner, "_force_close_stale", lambda *a, **k: None)
    monkeypatch.setattr(runner, "_manage_open_positions", lambda *a, **k: managed.append(1))
    monkeypatch.setattr(runner, "_is_squareoff_time", lambda: False)
    calls = []
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: calls.append(1) or [_sig("AAA")])
    out = runner.run_scan(dry_run=False)
    assert calls == [] and out["entered"] == []                      # no new decision, no entry
    assert {"symbol": "*", "reason": "entries_disabled"} in out["skipped"]
    assert managed == [1]                                             # open positions are still managed
    fake_engine.open_position.assert_not_called()


def test_v2_ignores_loop5_hour_blocks_and_legacy_caps(fake_engine, monkeypatch):
    monkeypatch.setattr(runner, "MAX_TRADES_PER_DAY", 1)
    monkeypatch.setattr(runner, "MAX_CONCURRENT", 1)
    sigs = [_sig("AAA", rank=0), _sig("BBB", rank=1)]
    monkeypatch.setattr(intraday_v2, "get_signals", lambda now=None, dry_run=False: sigs)
    out = runner._run_v2_entries(False, _summary())
    assert len(out["entered"]) == 2


# ── the false-stop regression (2026-11-03 review) ─────────────────────────────

def _bars_5m(day, rows):
    import pandas as pd
    idx = pd.DatetimeIndex([pd.Timestamp(day).replace(hour=h, minute=m) for h, m, _, _ in rows])
    idx = (idx - pd.Timedelta(hours=5, minutes=30)).tz_localize("UTC")       # feed stamps UTC
    return pd.DataFrame({"Open": [r[3] for r in rows], "High": [r[3] for r in rows],
                         "Low": [r[2] for r in rows], "Close": [r[3] for r in rows],
                         "Volume": 1.0}, index=idx)


def _manage_once(monkeypatch, fake_engine, pos, bars, ltp):
    monkeypatch.setattr(runner, "REALISTIC_FILLS", True)
    monkeypatch.setattr(runner, "get_candles", lambda *a, **k: bars)
    monkeypatch.setattr(runner, "_ltp", lambda sym, fallback=None: ltp)
    fake_engine.get_open_positions.return_value = [pos]
    s = _summary()
    runner._manage_open_positions(False, s)
    return s


def test_raised_stop_ignores_lows_printed_before_it_moved(fake_engine, monkeypatch):
    from datetime import date
    d = date.today()
    pos = {"id": 7, "symbol": "NETWEB", "entry_price": 100.0, "shares": 10, "target": 1000.0,
           "stop_loss": 100.0, "initial_stop_loss": 98.0, "setup_type": "V2:test",
           "entry_time": f"{d}T10:15:20", "stop_updated_at": f"{d}T11:35:00"}
    # a 10:50 dip to 99.5 (below the breakeven stop set at 11:35), then strength above 104
    bars = _bars_5m(d, [(10, 15, 99.9, 100.0), (10, 50, 99.5, 100.5), (11, 35, 104.0, 105.0),
                        (11, 40, 104.5, 106.0)])
    s = _manage_once(monkeypatch, fake_engine, pos, bars, ltp=106.0)
    assert not s["exited"], s["exited"]                 # the pre-move dip must NOT stop it out
    fake_engine.close_position.assert_not_called()


def test_raised_stop_triggers_on_lows_after_it_moved(fake_engine, monkeypatch):
    from datetime import date
    d = date.today()
    pos = {"id": 7, "symbol": "NETWEB", "entry_price": 100.0, "shares": 10, "target": 1000.0,
           "stop_loss": 100.0, "initial_stop_loss": 98.0, "setup_type": "V2:test",
           "entry_time": f"{d}T10:15:20", "stop_updated_at": f"{d}T11:35:00"}
    bars = _bars_5m(d, [(10, 50, 103.0, 103.5), (11, 35, 104.0, 105.0), (11, 45, 99.8, 101.0)])
    s = _manage_once(monkeypatch, fake_engine, pos, bars, ltp=101.0)
    assert s["exited"] and s["exited"][0]["reason"] == "stop_hit"


def test_initial_stop_covers_the_entry_bar(fake_engine, monkeypatch):
    from datetime import date
    d = date.today()
    pos = {"id": 8, "symbol": "AAA", "entry_price": 100.0, "shares": 10, "target": 1000.0,
           "stop_loss": 98.0, "initial_stop_loss": 98.0, "setup_type": "V2:test",
           "entry_time": f"{d}T10:15:20", "stop_updated_at": f"{d}T10:15:20"}
    bars = _bars_5m(d, [(10, 15, 97.5, 99.0)])          # the entry bar itself breaks the stop
    s = _manage_once(monkeypatch, fake_engine, pos, bars, ltp=99.0)
    assert s["exited"] and s["exited"][0]["reason"] == "stop_hit"
