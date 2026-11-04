"""Offline tests for intraday_v2 (selective strength) -- no broker, no network."""
import json
from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

import intraday_v2 as v2

DAY = datetime(2026, 11, 3)          # a Tuesday
AT_1030 = DAY.replace(hour=10, minute=30, second=20)


def session(day=DAY, open_=1000.0, close=1060.0, vol=1000.0, until=time(10, 30), rng=2.0):
    """One session of 5-min bars 09:15..`until`: the 09:15 bar opens at open_ and closes at
    close, every later bar is flat at close with a High-Low range of rng."""
    idx = pd.date_range(datetime.combine(day.date(), time(9, 15)),
                        datetime.combine(day.date(), until), freq="5min")
    c = np.full(len(idx), close)
    o = c.copy()
    o[0] = open_
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) + rng / 2, "Low": np.minimum(o, c) - rng / 2,
                         "Close": c, "Volume": vol}, index=idx)


def market(nifty_close=100.5, until=time(10, 30)):
    """NIFTY +0.5% at 10:25 unless told otherwise. 15 morning bars x 1000 = 15,000 volume
    per name, so RVOL = 15,000 / base."""
    bars = {"__NIFTY__": session(open_=100.0, close=nifty_close, vol=0.0, until=until),
            "A": session(close=1060.0, until=until),     # RS 5.5%, RVOL 5    -> pick 2
            "B": session(close=1080.0, until=until),     # RS 7.5%, RVOL 3.75 -> pick 1
            "C": session(close=1050.0, until=until),     # RS 4.5%, RVOL 6    -> qualifies, 3rd
            "D": session(close=1100.0, until=until),     # RS 9.5%, RVOL 2.5  -> fails RVOL
            "E": session(close=1040.0, until=until)}     # RS 3.5%            -> fails RS
    prev = {"__NIFTY__": 100.0, **{s: 1000.0 for s in "ABCDE"}}
    base = {"A": 3000.0, "B": 4000.0, "C": 2500.0, "D": 6000.0, "E": 3000.0}
    return bars, prev, base


def write_universe(tmp_path, symbols, prev_close, rvol_base, day=DAY, **extra):
    data = {"date": day.date().isoformat(), "fetched": 500, "requested": 500, "symbols": list(symbols),
            "prev_close": prev_close, "rvol_base": rvol_base, **extra}
    (tmp_path / "uni.json").write_text(json.dumps(data))


def wire(monkeypatch, tmp_path, bars, prev, base, quotes=None):
    monkeypatch.setattr(v2, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(v2, "LOCK_FILE", str(tmp_path / "v2.lock"))
    monkeypatch.setattr(v2, "UNIVERSE_FILE", str(tmp_path / "uni.json"))
    monkeypatch.setattr(v2, "DECISIONS_LOG", str(tmp_path / "decisions.jsonl"))
    monkeypatch.setattr(v2, "_decided_today", lambda now: False)
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    write_universe(tmp_path, [s for s in bars if s != "__NIFTY__"], prev, base)
    calls = {"yahoo": [], "quotes": []}

    def yahoo(symbols, period="1mo"):
        calls["yahoo"].append(period)
        return {s: bars[s] for s in symbols if s in bars}

    def fetch_quotes(symbols):
        calls["quotes"].append(list(symbols))
        q = quotes or {}
        return {s: q.get(s, {"ltp": float(bars[s]["Close"].iloc[-1]), "upper_circuit": 0.0}) for s in symbols}

    monkeypatch.setattr(v2, "yahoo_5m", yahoo)
    monkeypatch.setattr(v2, "fetch_quotes", fetch_quotes)
    return calls


def decisions(tmp_path):
    p = tmp_path / "decisions.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


# ── pure signal logic ─────────────────────────────────────────────────────────

def test_atr_uses_only_completed_bars():
    b = session(close=1000.0)                              # 2-point range on 1000 = 0.2%
    b.loc[b.index[-1], ["High", "Low"]] = [1100.0, 900.0]  # 10:30 bar, still forming at 10:30:20
    assert v2.atr_pct(b, AT_1030) == pytest.approx(0.002)
    assert v2.atr_pct(b, AT_1030 + timedelta(minutes=5)) > 0.002   # complete at 10:35:20


def test_stop_formula_and_floor():
    assert v2.stop_for(1000.0, 0.002) == pytest.approx(994.0)       # 3 x 0.2% = 0.6%
    assert v2.stop_for(1000.0, 0.03) == pytest.approx(950.0)        # 9% capped at 5%


def test_turnover_universe_uses_prior_sessions_and_threshold():
    days = pd.bdate_range(end=pd.Timestamp(DAY), periods=12)

    def frame(value_per_bar, today_spike=False):
        rows = []
        for d in days:
            for i in range(75):
                ts = d + pd.Timedelta(hours=9, minutes=15 + 5 * i)
                vol = value_per_bar / 500.0
                if today_spike and d == days[-1]:
                    vol *= 1000                          # today's volume must not count
                rows.append((ts, 500.0, 500.0, 500.0, 500.0, vol))
        return pd.DataFrame(rows, columns=["ts", "Open", "High", "Low", "Close", "Volume"]).set_index("ts")

    bars = {"LIQ": frame(60e5), "THIN": frame(40e5, today_spike=True)}
    assert v2.turnover_universe(bars, DAY) == ["LIQ"]
    # a new listing with only 2 prior sessions (+ today) has too little history:
    # today's session must not count towards the 3-session minimum
    young = frame(60e5)
    young = young[young.index.normalize() >= days[-3]]
    assert v2.turnover_universe({"YOUNG": young}, DAY) == []


def test_rvol_base_averages_the_morning_window_over_full_sessions():
    days = pd.bdate_range(end=pd.Timestamp(DAY) - pd.Timedelta(days=1), periods=12)
    df = pd.concat([session(day=d.to_pydatetime(), vol=100.0 * (i + 1), until=time(15, 25))
                    for i, d in enumerate(days)])
    sessions = list(days[-10:])                            # sessions i = 2..11
    # the morning window is 09:15..10:25 = 15 bars; later bars and older sessions do not count
    assert v2.rvol_base({"A": df}, sessions)["A"] == pytest.approx(15 * 100.0 * np.mean(range(3, 13)))
    # a session with < 8 of the 15 morning bars is not a comparable session
    def thin(n_sessions):
        drop = df.index.normalize().isin(days[-n_sessions:]) & (df.index.time < time(9, 55))   # 8 bars gone
        return df[~drop]
    assert v2.rvol_base({"A": thin(5)}, sessions)["A"] == pytest.approx(15 * 100.0 * np.mean(range(3, 8)))
    assert v2.rvol_base({"A": thin(6)}, sessions) == {}   # only 4 full sessions left (< 5)


def test_day_features_use_the_1025_bar_and_the_morning_window():
    b = session(open_=1100.0, close=1060.0, until=time(15, 25))
    later = b.index.time > time(10, 25)
    b.loc[later, ["Open", "High", "Low", "Close"]] = 2000.0    # after the decision: must not count
    b.loc[later, "Volume"] = 1e9
    yesterday = session(day=DAY - timedelta(days=1), vol=1e9, until=time(15, 25))
    f = v2.day_features(pd.concat([yesterday, b]), DAY, 1000.0, 3000.0)
    assert f["close"] == 1060.0 and f["ret"] == pytest.approx(0.06) and f["gap"] == pytest.approx(0.10)
    assert f["rvol"] == pytest.approx(15 * 1000.0 / 3000.0)
    assert v2.day_features(b, DAY, 1000.0, None)["rvol"] is None          # no baseline -> no RVOL
    assert v2.day_features(b, DAY, None, 3000.0) is None                  # no prior close
    assert v2.day_features(b[b.index.time != time(10, 25)], DAY, 1000.0, 3000.0) is None
    assert v2.day_features(b[b.index.time != time(9, 15)], DAY, 1000.0, 3000.0) is None


def feat(ret, rvol=5.0, gap=0.0, high=1.0, low=0.0, prev_close=1000.0):
    return {"close": prev_close * (1 + ret), "open": prev_close * (1 + gap), "high": high, "low": low,
            "ret": ret, "gap": gap, "prev_close": prev_close, "rvol": rvol}


def test_select_applies_the_locked_thresholds():
    nifty = 0.01
    f = {"OK": feat(0.06), "RS_LOW": feat(0.049), "RS_EDGE": feat(0.0505),
         "RVOL_LOW": feat(0.06, rvol=2.9), "RVOL_EDGE": feat(0.07, rvol=3.0),
         "GAP_UP": feat(0.06, gap=0.21), "GAP_DOWN": feat(0.06, gap=-0.21), "UPPER": feat(0.19),
         "FROZEN": feat(0.06, high=5.0, low=5.0), "CHEAP": feat(0.06, prev_close=90.0),
         "NO_BASE": feat(0.06, rvol=None), "NO_BARS": None}
    rows = v2.select(f, nifty)
    assert [r["symbol"] for r in rows] == ["RVOL_EDGE", "OK", "RS_EDGE"]     # best RS first
    assert rows[1]["rs"] == pytest.approx(0.05) and rows[1]["rvol"] == 5.0


def test_legacy_rank_candidates_still_rank_and_guard():
    """research_lab/intraday_early_strength/fresh_oos still imports it."""
    def q(ltp, prev, **kw):
        return {"ltp": ltp, "prev_close": prev, "open": prev, **kw}
    quotes = {"__NIFTY__": q(101.0, 100.0), "A": q(1030.0, 1000.0), "B": q(1008.0, 1000.0),
              "LOCK": q(1050.0, 1000.0, upper_circuit=1050.0), "UPPER": q(1200.0, 1000.0)}
    assert [r["symbol"] for r in v2.rank_candidates(quotes)] == ["A"]
    assert v2.rank_candidates({"A": q(1020.0, 1000.0)}) == []      # no NIFTY quote -> nothing


# ── fetching today's bars ─────────────────────────────────────────────────────

def test_fetch_today_waits_until_the_1025_bar_has_closed(monkeypatch):
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    forming = {"__NIFTY__": session(open_=100.0, close=100.5, until=time(10, 25)), "A": session(until=time(10, 25))}
    closed = {"__NIFTY__": session(open_=100.0, close=100.5, until=time(10, 30)), "A": session(until=time(10, 25))}
    calls = []
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="1mo": calls.append(period) or
                        (forming if len(calls) == 1 else closed))
    got = v2.fetch_today(["A"], AT_1030)
    assert calls == ["1d", "1d"] and time(10, 30) in set(got["__NIFTY__"].index.time)


def test_fetch_today_falls_back_to_the_latest_bars_then_gives_up(monkeypatch):
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    forming = {"__NIFTY__": session(open_=100.0, close=100.5, until=time(10, 25)), "A": session(until=time(10, 25))}
    calls = []
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="1mo": calls.append(1) or forming)
    assert v2.fetch_today(["A"], AT_1030)["A"] is forming["A"]       # NIFTY's 10:30 bar never came
    assert len(calls) == v2.TODAY_FETCH_TRIES
    late = {"__NIFTY__": forming["__NIFTY__"], "A": session(until=time(10, 20))}   # A lacks 10:25
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="1mo": late)
    with pytest.raises(RuntimeError):
        v2.fetch_today(["A"], AT_1030)


# ── the 10:30 decision ────────────────────────────────────────────────────────

def test_buys_the_top_two_by_rs_with_atr_stops(monkeypatch, tmp_path):
    bars, prev, base = market()
    calls = wire(monkeypatch, tmp_path, bars, prev, base,
                 quotes={"B": {"ltp": 1081.0, "upper_circuit": 1200.0}, "A": {"ltp": 1061.0, "upper_circuit": 1200.0}})
    sigs = v2.get_signals(AT_1030)
    assert [s["symbol"] for s in sigs] == ["B", "A"] and [s["rank"] for s in sigs] == [0, 1]
    b = sigs[0]
    assert b["decision"] == "BUY NOW" and b["target"] is None and b["setup_type"] == v2.SETUP_TYPE
    assert b["price"] == 1081.0                                        # the live LTP
    assert b["stop"] == pytest.approx(1081.0 * (1 - 3 * 2.0 / 1080.0), abs=0.01)   # ATR = 2/1080
    assert "RS +7.50%" in b["entry_reason"]
    assert calls["quotes"] == [["B", "A"]]                             # quotes for the picks only
    rec = decisions(tmp_path)
    assert len(rec) == 1 and rec[0]["gate_ok"] is True
    assert [q["symbol"] for q in rec[0]["qualifying"]] == ["B", "A", "C"]


def test_nifty_down_means_no_trade_but_the_would_have_picks_are_logged(monkeypatch, tmp_path):
    bars, prev, base = market(nifty_close=99.8)                        # NIFTY -0.2% at 10:25
    calls = wire(monkeypatch, tmp_path, bars, prev, base)
    assert v2.get_signals(AT_1030) == []
    assert calls["quotes"] == []
    rec = decisions(tmp_path)
    assert len(rec) == 1 and rec[0]["gate_ok"] is False and rec[0]["nifty_ret"] == pytest.approx(-0.002)
    assert [q["symbol"] for q in rec[0]["qualifying"]] == ["B", "A", "C", "E"]   # RS vs a falling NIFTY
    assert json.loads((tmp_path / "state.json").read_text())["status"] == "none"
    assert v2.get_signals(AT_1030.replace(minute=33)) == [] and len(decisions(tmp_path)) == 1


def test_no_substitute_when_a_pick_cannot_trade(monkeypatch, tmp_path):
    """As backtested: the top 2 are the picks. A pick at its upper circuit or without an ATR
    is skipped, and the 3rd name is NOT bought in its place."""
    bars, prev, base = market()
    gap = (bars["A"].index.time >= time(9, 20)) & (bars["A"].index.time <= time(9, 40))
    bars["A"] = bars["A"][~gap]                    # 10 completed bars at 10:30 -> no ATR (RVOL 3.3)
    wire(monkeypatch, tmp_path, bars, prev, base, quotes={"B": {"ltp": 1188.0, "upper_circuit": 1188.0}})
    assert v2.get_signals(AT_1030) == []


def test_decides_only_in_the_1030_window_and_once_a_day(monkeypatch, tmp_path):
    bars, prev, base = market()
    calls = wire(monkeypatch, tmp_path, bars, prev, base)
    assert v2.get_signals(DAY.replace(hour=10, minute=25)) == []        # before the window
    assert v2.get_signals(DAY.replace(hour=10, minute=35)) == []        # too late: no late entries
    assert calls["yahoo"] == []
    assert [s["symbol"] for s in v2.get_signals(AT_1030)] == ["B", "A"]
    assert v2.get_signals(DAY.replace(hour=10, minute=34)) == []        # decided already
    assert json.loads((tmp_path / "state.json").read_text())["status"] == "signals"
    (tmp_path / "state.json").unlink()
    monkeypatch.setattr(v2, "_decided_today", lambda now: True)         # a V2 position is open today
    assert v2.get_signals(AT_1030) == []


def test_missing_stale_or_old_format_universe_means_no_trade(monkeypatch, tmp_path):
    """No fallback universe: the daily-value proxy picked different names and lost OOS."""
    bars, prev, base = market()
    calls = wire(monkeypatch, tmp_path, bars, prev, base)
    used = []
    monkeypatch.setattr(v2, "liquid_universe", lambda daily=None: used.append(1) or ["A"])
    write_universe(tmp_path, ["A", "B"], prev, base, day=DAY - timedelta(days=1))       # stale
    assert v2.get_signals(AT_1030) == [] and not used and calls["yahoo"] == []
    (tmp_path / "state.json").unlink()
    write_universe(tmp_path, ["A", "B"], prev, {})                       # early-strength format
    assert v2.get_signals(AT_1030) == [] and calls["yahoo"] == []


def test_universe_file_from_a_partial_fetch_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(v2, "UNIVERSE_FILE", str(tmp_path / "uni.json"))
    write_universe(tmp_path, ["A"] * 13, {}, {"A": 1.0}, fetched=29)
    assert v2.load_universe(DAY.date()) is None
    write_universe(tmp_path, ["A"], {}, {"A": 1.0}, fetched=480)
    assert v2.load_universe(DAY.date()) == {"symbols": ["A"], "prev_close": {}, "rvol_base": {"A": 1.0}}


def test_feed_failure_is_an_error_and_may_be_retried_inside_the_window(monkeypatch, tmp_path):
    bars, prev, base = market()
    wire(monkeypatch, tmp_path, bars, prev, base)
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="1mo": {})
    with pytest.raises(RuntimeError):
        v2.get_signals(AT_1030)
    assert json.loads((tmp_path / "state.json").read_text())["status"] == "error"
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="1mo": {s: bars[s] for s in syms if s in bars})
    assert [s["symbol"] for s in v2.get_signals(DAY.replace(hour=10, minute=33))] == ["B", "A"]


def test_missing_nifty_prior_close_is_an_error_not_a_quiet_no_trade(monkeypatch, tmp_path):
    bars, prev, base = market()
    wire(monkeypatch, tmp_path, bars, prev, base)
    write_universe(tmp_path, list("ABCDE"), {s: 1000.0 for s in "ABCDE"}, base)   # no "__NIFTY__"
    with pytest.raises(RuntimeError):
        v2.get_signals(AT_1030)
    assert json.loads((tmp_path / "state.json").read_text())["status"] == "error"


def test_lock_held_means_skip(monkeypatch, tmp_path):
    import fcntl
    bars, prev, base = market()
    wire(monkeypatch, tmp_path, bars, prev, base)
    holder = open(tmp_path / "v2.lock", "w")
    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert v2.get_signals(AT_1030) == []
    finally:
        fcntl.flock(holder, fcntl.LOCK_UN)
        holder.close()
    assert [s["symbol"] for s in v2.get_signals(AT_1030)] == ["B", "A"]    # free again -> decides


def test_dry_run_writes_no_state_and_no_decision_record(monkeypatch, tmp_path):
    bars, prev, base = market()
    wire(monkeypatch, tmp_path, bars, prev, base)
    assert v2.get_signals(AT_1030, dry_run=True)
    assert not (tmp_path / "state.json").exists() and decisions(tmp_path) == []
    assert v2.get_signals(AT_1030)                                      # the real run still decides
    assert len(decisions(tmp_path)) == 1


def test_preview_is_read_only_and_measures_atr_at_the_decision(monkeypatch, tmp_path):
    bars, prev, base = market(until=time(15, 25))
    for s in ("A", "B"):                         # wild afternoon ranges must not leak into the stop
        late = bars[s].index.time > time(10, 25)
        bars[s].loc[late, "High"] += 50.0
        bars[s].loc[late, "Low"] -= 50.0
    calls = wire(monkeypatch, tmp_path, bars, prev, base)
    out = v2.preview(DAY.replace(hour=16))
    assert out["gate_ok"] is True and [p["symbol"] for p in out["would_buy"]] == ["B", "A"]
    assert out["would_buy"][0]["atr_pct"] == pytest.approx(2.0 / 1080.0)
    assert out["would_buy"][0]["stop_on_close"] == pytest.approx(1080.0 * (1 - 3 * 2.0 / 1080.0), abs=0.01)
    assert calls["quotes"] == [] and decisions(tmp_path) == [] and not (tmp_path / "state.json").exists()


# ── pre-market universe build ─────────────────────────────────────────────────

def _history(day, value_per_bar=60e5, sessions=12):
    days = pd.bdate_range(end=pd.Timestamp(day) - pd.Timedelta(days=1), periods=sessions)
    rows = [(d + pd.Timedelta(hours=9, minutes=15 + 5 * i), 500.0, value_per_bar / 500.0)
            for d in days for i in range(75)]
    df = pd.DataFrame(rows, columns=["ts", "Close", "Volume"]).set_index("ts")
    df["Open"] = df["High"] = df["Low"] = df["Close"]
    df.loc[df.index[-1], "Close"] = 501.0                 # last bar of the prior session
    return df


def _fake_angel(monkeypatch):
    import market_data
    monkeypatch.setattr(market_data._AngelDataProvider, "_connect", classmethod(lambda cls: True))
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)


def _build_paths(monkeypatch, tmp_path, yahoo=None):
    monkeypatch.setattr(v2, "UNIVERSE_FILE", str(tmp_path / "uni.json"))
    monkeypatch.setattr(v2, "BARS_CACHE", str(tmp_path / "bars.pkl"))
    monkeypatch.setattr(v2, "LOCK_FILE", str(tmp_path / "v2.lock"))

    def no_yahoo(symbols, period="1mo"):
        raise RuntimeError("offline")
    monkeypatch.setattr(v2, "yahoo_5m", yahoo or no_yahoo)    # tests never touch the network


def test_build_universe_saves_symbols_prior_closes_and_rvol_baseline(monkeypatch, tmp_path):
    _build_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(v2, "nifty500_symbols", lambda: ["AAA", "BBB"])
    _fake_angel(monkeypatch)
    hist = _history(DAY)
    monkeypatch.setattr(v2, "_fetch_history_5m", lambda s, days=21, token=None: hist)
    assert v2.build_universe(DAY.date()) == ["AAA", "BBB"]
    data = json.loads((tmp_path / "uni.json").read_text())
    assert data["date"] == DAY.date().isoformat() and data["symbols"] == ["AAA", "BBB"]
    assert data["prev_close"] == {"AAA": 501.0, "BBB": 501.0, "__NIFTY__": 501.0}
    assert data["rvol_base"] == {"AAA": 15 * 12000.0, "BBB": 15 * 12000.0}   # 15 morning bars
    assert v2.load_universe(DAY.date())["rvol_base"]["AAA"] == 180000.0


def test_build_universe_refuses_a_partial_fetch_and_resumes(monkeypatch, tmp_path):
    _build_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(v2, "nifty500_symbols", lambda: [f"S{i}" for i in range(10)])
    _fake_angel(monkeypatch)
    hist, calls, ok = _history(DAY), [], {"S0", "S1", "S2", "NIFTY50"}

    def fetch(s, days=21, token=None):
        calls.append(s)
        return hist if s in ok else None
    monkeypatch.setattr(v2, "_fetch_history_5m", fetch)
    assert v2.build_universe(DAY.date()) == []                 # 3/10 fetched -> not saved
    assert not (tmp_path / "uni.json").exists() and v2.load_universe(DAY.date()) is None
    # next attempt: the rest come back; only the 7 missing stocks are requested again
    calls.clear()
    ok.update(f"S{i}" for i in range(10))
    assert len(v2.build_universe(DAY.date())) == 10
    assert sorted(calls) == sorted(f"S{i}" for i in range(3, 10))
    assert v2.load_universe(DAY.date()) is not None


def test_build_universe_respects_the_time_box(monkeypatch, tmp_path):
    _build_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(v2, "nifty500_symbols", lambda: [f"S{i}" for i in range(10)])
    _fake_angel(monkeypatch)
    hist = _history(DAY)
    monkeypatch.setattr(v2, "_fetch_history_5m", lambda s, days=21, token=None: hist)
    assert v2.build_universe(DAY.date(), timebox_s=-1) == []   # stops before fetching anything
    assert not (tmp_path / "uni.json").exists()


def test_build_universe_from_yahoo_needs_no_angel_calls(monkeypatch, tmp_path):
    hist = _history(DAY)
    _build_paths(monkeypatch, tmp_path,
                 yahoo=lambda symbols, period="1mo": {s: hist for s in symbols})
    monkeypatch.setattr(v2, "nifty500_symbols", lambda: ["AAA", "BBB"])
    _fake_angel(monkeypatch)
    angel = []
    monkeypatch.setattr(v2, "_fetch_history_5m", lambda *a, **k: angel.append(a) or None)
    assert v2.build_universe(DAY.date()) == ["AAA", "BBB"]
    assert angel == []                                         # Yahoo covered everything
    assert json.loads((tmp_path / "uni.json").read_text())["prev_close"]["__NIFTY__"] == 501.0


def test_build_ignores_a_previous_days_bar_cache(monkeypatch, tmp_path):
    _build_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(v2, "nifty500_symbols", lambda: ["AAA"])
    _fake_angel(monkeypatch)
    stale = _history(DAY - timedelta(days=1))
    pd.to_pickle({"date": (DAY - timedelta(days=1)).date().isoformat(), "bars": {"AAA": stale, "__NIFTY__": stale}},
                 tmp_path / "bars.pkl")
    hist, calls = _history(DAY), []
    monkeypatch.setattr(v2, "_fetch_history_5m",
                        lambda s, days=21, token=None, backoff=None: calls.append(s) or hist)
    v2.build_universe(DAY.date())
    assert sorted(calls) == ["AAA", "NIFTY50"]                 # yesterday's cache was not reused
    assert pd.read_pickle(tmp_path / "bars.pkl")["date"] == DAY.date().isoformat()


def test_fetch_5m_falls_back_to_yahoo_for_throttled_symbols(monkeypatch):
    good = session()
    monkeypatch.setattr(v2, "_fetch_history_5m",
                        lambda s, days=7, token=None, backoff=None: good if s == "A" else None)
    asked = []
    monkeypatch.setattr(v2, "yahoo_5m", lambda syms, period="5d": asked.append(list(syms)) or {s: good for s in syms})
    out = v2.fetch_5m(["A", "B", "C"])
    assert set(out) == {"A", "B", "C"} and asked == [["B", "C"]]


# ── forward test ──────────────────────────────────────────────────────────────

def test_forward_report_applies_extra_slippage_and_gates(monkeypatch, tmp_path):
    import sqlite3
    import intraday_paper_engine as eng
    monkeypatch.setattr(eng, "DB_PATH", str(tmp_path / "id.db"))
    monkeypatch.setattr(eng, "_DB_INITIALIZED", False)
    eng.ensure_db()
    con = sqlite3.connect(eng.DB_PATH)
    for i in range(3):                       # 3 sessions, one V2 trade each, +Rs100 net
        con.execute("INSERT INTO id_positions (symbol, status, entry_price, shares, exit_price, net_pnl, "
                    "setup_type, entry_date) VALUES (?, 'CLOSED', 100.0, 10, 101.0, 100.0, 'V2:x', ?)",
                    (f"S{i}", f"2026-11-0{i + 4}"))
    con.execute("INSERT INTO id_positions (symbol, status, entry_price, shares, exit_price, net_pnl, "
                "setup_type, entry_date) VALUES ('OLD', 'CLOSED', 100.0, 10, 90.0, -999.0, 'Momentum', '2026-11-04')")
    con.commit()
    con.close()
    rep = v2.forward_report()
    assert rep["sessions"] == 3 and rep["trades"] == 3                 # legacy trade ignored
    haircut = 0.0003 * 10 * (100.0 + 101.0)
    assert rep["net_after_0.06pct"] == round(3 * (100.0 - haircut))
    assert rep["verdict"] == "COLLECTING"                              # < 120 sessions
