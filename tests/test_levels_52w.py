"""Tests for the read-only 52-week levels screen."""

import numpy as np
import pandas as pd
import pytest

import levels_52w as L
from technical import add_52w_range


def _frame(bars=300, high=100.0, low=50.0, close=90.0, volume=1000):
    """A frame whose 252-bar window has a known high and low.

    The extremes must sit inside the trailing 252 bars or the rolling window
    never sees them -- placing them at the head of a 300-bar frame silently
    yields a flat range."""
    idx = pd.date_range("2025-01-01", periods=bars, freq="D")
    mid = (high + low) / 2.0
    df = pd.DataFrame({
        "Open": [mid] * bars,
        "High": [mid] * bars,
        "Low": [mid] * bars,
        "Close": [mid] * bars,
        "Volume": [volume] * bars,
    }, index=idx)
    df.iloc[-100, df.columns.get_loc("High")] = high
    df.iloc[-99, df.columns.get_loc("Low")] = low
    df.iloc[-1, df.columns.get_loc("Close")] = close
    return df


def _canonical_vol_ratio(df, position=-1):
    """Vol_Ratio straight from technical.add_volume, so volume expectations
    stay pinned to the canonical definition rather than to a hand-computed
    number that can drift away from it."""
    from technical import add_volume
    return float(add_volume(df.copy())["Vol_Ratio"].iloc[position])


# ── the range formula itself ────────────────────────────────────────────────

def test_52w_high_and_low_come_from_intraday_extremes():
    out = add_52w_range(_frame())
    assert out["High52W"].iloc[-1] == pytest.approx(100.0)
    assert out["Low52W"].iloc[-1] == pytest.approx(50.0)


def test_pct_from_low_is_zero_at_the_low():
    out = add_52w_range(_frame(close=50.0))
    assert out["Pct_from_52L"].iloc[-1] == pytest.approx(0.0)


def test_pct_from_high_is_zero_at_the_high():
    out = add_52w_range(_frame(close=100.0))
    assert out["Pct_from_52H"].iloc[-1] == pytest.approx(0.0)


def test_pct_from_low_and_high_have_opposite_signs():
    out = add_52w_range(_frame(close=75.0))
    assert out["Pct_from_52H"].iloc[-1] < 0      # below the high
    assert out["Pct_from_52L"].iloc[-1] > 0      # above the low


def test_adding_pct_from_52l_leaves_existing_columns_intact():
    out = add_52w_range(_frame(close=75.0))
    assert out["Range52_Pos"].iloc[-1] == pytest.approx(0.5)
    assert out["Pct_from_52H"].iloc[-1] == pytest.approx(-25.0)


def test_zero_low_does_not_produce_infinity():
    df = _frame(low=0.0, close=10.0)
    out = add_52w_range(df)
    assert not np.isinf(out["Pct_from_52L"].iloc[-1])


# ── band boundaries ─────────────────────────────────────────────────────────

def test_exactly_at_threshold_is_at_high():
    assert L.classify_high(-1.0) == L.BAND_AT_HIGH


def test_just_past_at_threshold_is_near_high():
    assert L.classify_high(-1.01) == L.BAND_NEAR_HIGH


def test_exactly_near_threshold_is_still_near_high():
    assert L.classify_high(-3.0) == L.BAND_NEAR_HIGH


def test_beyond_near_threshold_is_excluded():
    assert L.classify_high(-3.01) is None


def test_zero_distance_is_at_high():
    assert L.classify_high(0.0) == L.BAND_AT_HIGH


def test_new_high_above_the_range_counts_as_at_high():
    assert L.classify_high(0.4) == L.BAND_AT_HIGH


def test_low_band_boundaries():
    assert L.classify_low(0.0) == L.BAND_AT_LOW
    assert L.classify_low(1.0) == L.BAND_AT_LOW
    assert L.classify_low(1.01) == L.BAND_NEAR_LOW
    assert L.classify_low(3.0) == L.BAND_NEAR_LOW
    assert L.classify_low(3.01) is None


def test_new_low_below_the_range_counts_as_at_low():
    assert L.classify_low(-0.3) == L.BAND_AT_LOW


def test_thresholds_are_overridable_in_one_place():
    assert L.classify_high(-4.0) is None
    assert L.classify_high(-4.0, at_pct=1.0, near_pct=5.0) == L.BAND_NEAR_HIGH


# ── missing and invalid data ────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), "abc", ""])
def test_invalid_distances_are_excluded_not_guessed(bad):
    assert L.classify_high(bad) is None
    assert L.classify_low(bad) is None


def test_short_history_is_excluded():
    data = {"SHORTY": _frame(bars=100)}
    out = L.scan(price_data=data)
    assert out["eligible"] == 0
    assert out["skipped_short_history"] == 1
    assert out["highs"] == [] and out["lows"] == []


def test_exactly_252_bars_is_eligible():
    out = L.scan(price_data={"OK": _frame(bars=252, close=100.0)})
    assert out["eligible"] == 1


def test_none_frame_is_survived():
    out = L.scan(price_data={"NADA": None})
    assert out["eligible"] == 0
    assert out["error"] is None


def test_price_load_failure_reports_error_rather_than_empty_tables(monkeypatch):
    """A silent empty table would read as 'nothing near its 52-week levels',
    which is a very different claim from 'the data never loaded'."""
    import fetch
    monkeypatch.setattr(fetch, "get_ohlcv",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cache gone")))
    out = L.scan(symbols=["X"])
    assert out["error"] is not None
    assert "cache gone" in out["error"]
    assert out["highs"] == [] and out["lows"] == []


# ── no duplicate formula ────────────────────────────────────────────────────

def test_scan_agrees_with_technical_module():
    """The scan must not carry its own copy of the range maths. Four other
    modules in this repo compute a Close-based 52-week high; a fifth variant
    here would be a fifth answer to the same question."""
    df = _frame(close=99.5)
    out = L.scan(price_data={"SAME": df})
    row = out["highs"][0]
    ref = add_52w_range(df.copy()).iloc[-1]
    assert row["high_52w"] == pytest.approx(ref["High52W"])
    assert row["low_52w"] == pytest.approx(ref["Low52W"])
    assert row["pct_from_high"] == pytest.approx(ref["Pct_from_52H"])
    assert row["pct_from_low"] == pytest.approx(ref["Pct_from_52L"])


def test_scan_does_not_mutate_caller_data():
    df = _frame(close=99.5)
    before = list(df.columns)
    L.scan(price_data={"SAME": df})
    assert list(df.columns) == before


# ── IST date normalisation ──────────────────────────────────────────────────

def test_utc_and_naive_stamps_of_the_same_session_agree():
    """The price cache stamps one session two ways depending on the feed:
    tz-naive IST midnight, or 18:30 the previous day in UTC. Reading the date
    off the raw stamp marks a whole feed a day behind."""
    naive = pd.Timestamp("2026-09-04 00:00")
    utc = pd.Timestamp("2026-09-03 18:30", tz="UTC")
    assert L.ist_date(naive) == L.ist_date(utc) == "2026-09-04"


def test_same_session_across_feeds_is_not_flagged_stale():
    a = _frame(close=99.5)
    a.index = pd.date_range("2025-01-01", periods=len(a), freq="D")
    b = _frame(close=99.5)
    b.index = pd.date_range("2024-12-31 18:30", periods=len(b), freq="D", tz="UTC")
    out = L.scan(price_data={"NAIVE": a, "UTCFEED": b})
    assert out["stale_symbols"] == 0
    assert all(not r["stale"] for r in out["highs"])


def test_a_genuinely_older_symbol_is_flagged_stale():
    fresh = _frame(close=99.5)
    old = _frame(close=99.5)
    old.index = old.index - pd.Timedelta(days=3)
    out = L.scan(price_data={"FRESH": fresh, "OLD": old})
    assert out["stale_symbols"] == 1
    assert {r["symbol"]: r["stale"] for r in out["highs"]}["OLD"] is True


# ── partial-session volume ──────────────────────────────────────────────────

def test_partial_session_falls_back_to_last_closed_volume():
    """Mid-session the final bar holds a part-day count. Left alone it reads
    as near-zero volume everywhere and the surge flag can never fire."""
    data = {}
    for i in range(8):
        df = _frame(close=99.5, volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 10        # unfinished day
        df.iloc[-2, df.columns.get_loc("Volume")] = 3000      # a real surge
        data["S%d" % i] = df
    out = L.scan(price_data=data)
    assert out["session_partial"] is True
    row = out["highs"][0]
    expected = _canonical_vol_ratio(data["S0"], position=-2)
    assert row["vol_ratio"] == pytest.approx(expected)
    assert row["vol_ratio"] > L.VOLUME_SURGE_RATIO
    assert row["volume_surge"] is True
    # The reported volume date must be the closed session, not the open one.
    assert row["vol_asof"] == row["prev_timestamp"]


def test_complete_session_uses_the_final_bar():
    data = {}
    for i in range(8):
        df = _frame(close=99.5, volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 2000
        data["S%d" % i] = df
    out = L.scan(price_data=data)
    assert out["session_partial"] is False
    expected = _canonical_vol_ratio(data["S0"], position=-1)
    assert out["highs"][0]["vol_ratio"] == pytest.approx(expected)
    assert out["highs"][0]["vol_asof"] == out["highs"][0]["data_timestamp"]


def test_quiet_single_stock_does_not_declare_the_session_partial():
    """One thin stock is a thin stock; the whole market being thin is an open
    session. The distinction has to survive a mixed universe."""
    data = {}
    for i in range(9):
        df = _frame(close=99.5, volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 1000
        data["BUSY%d" % i] = df
    thin = _frame(close=99.5, volume=1000)
    thin.iloc[-1, thin.columns.get_loc("Volume")] = 5
    data["THIN"] = thin
    out = L.scan(price_data=data)
    assert out["session_partial"] is False


# ── descriptive flags are not signals ───────────────────────────────────────

def test_volume_surge_note_is_descriptive_only():
    data = {}
    for i in range(8):
        df = _frame(close=99.5, volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 2000
        data["S%d" % i] = df
    row = L.scan(price_data=data)["highs"][0]
    assert row["note"] == "Potential breakout"
    # No key on this row may be read as an entry instruction.
    for banned in ("signal", "action", "entry", "buy", "recommendation", "score"):
        assert banned not in row


def test_near_low_surge_reads_as_breakdown_not_breakout():
    data = {}
    for i in range(8):
        df = _frame(close=50.2, volume=1000)
        df.iloc[-1, df.columns.get_loc("Volume")] = 2000
        data["S%d" % i] = df
    assert L.scan(price_data=data)["lows"][0]["note"] == "Potential breakdown"


# ── UI / data contract ──────────────────────────────────────────────────────

def test_scan_result_carries_every_key_the_tab_reads():
    out = L.scan(price_data={"SAME": _frame(close=99.5)})
    for key in ("highs", "lows", "at_pct", "near_pct", "scanned", "eligible",
                "skipped_short_history", "data_timestamp", "source", "error",
                "session_partial", "volume_asof", "stale_symbols"):
        assert key in out, "scan() lost key the tab depends on: %s" % key


def test_rows_carry_every_column_the_table_renders():
    row = L.scan(price_data={"SAME": _frame(close=99.5)})["highs"][0]
    for key in ("symbol", "company", "close", "high_52w", "low_52w",
                "pct_from_high", "pct_from_low", "vol_ratio", "band",
                "volume_surge", "note", "stale", "vivek_state",
                "data_timestamp", "vol_asof"):
        assert key in row, "row lost column the table renders: %s" % key


def test_tab_renders_without_a_streamlit_runtime():
    """Import-and-call smoke test — catches a broken f-string or a helper
    renamed out from under the tab."""
    import tab_52week
    assert callable(tab_52week.render_52week_tab)
    rows = L.scan(price_data={"SAME": _frame(close=99.5)})["highs"]
    markup = tab_52week._table(rows, True)
    assert "SAME" in markup and "w52-grid" in markup


def test_missing_values_render_as_dash_not_zero():
    import tab_52week
    assert tab_52week._fmt(None) == "—"
    assert tab_52week._fmt(float("nan")) == "—"
    assert tab_52week._fmt(0.0) == "0.00"


def test_company_name_is_escaped_into_the_table():
    import tab_52week
    rows = [{"symbol": "X", "company": "<script>x</script>", "close": 1.0,
             "high_52w": 1.0, "low_52w": 1.0, "pct_from_high": 0.0,
             "pct_from_low": 0.0, "vol_ratio": 1.0, "band": "AT_HIGH",
             "volume_surge": False, "note": "", "stale": False,
             "vivek_state": ""}]
    assert "<script>" not in tab_52week._table(rows, True)


def test_sorted_nearest_to_the_extreme_first():
    data = {
        "FAR": _frame(close=97.5),    # -2.5% from high
        "NEAR": _frame(close=99.8),   # -0.2% from high
    }
    out = L.scan(price_data=data)
    assert [r["symbol"] for r in out["highs"]] == ["NEAR", "FAR"]


def test_low_table_sorted_nearest_to_the_low_first():
    data = {
        "FAR": _frame(close=51.4),
        "NEAR": _frame(close=50.1),
    }
    out = L.scan(price_data=data)
    assert [r["symbol"] for r in out["lows"]] == ["NEAR", "FAR"]


# ── sorting ─────────────────────────────────────────────────────────────────

def _rows(*specs):
    return [{"symbol": s, "pct_from_high": ph, "pct_from_low": pl,
             "vol_ratio": vr, "close": c}
            for s, ph, pl, vr, c in specs]


def test_sort_by_distance_high_puts_nearest_the_high_first():
    import tab_52week
    rows = _rows(("FAR", -2.8, 40.0, 1.0, 10.0), ("NEAR", -0.2, 60.0, 1.0, 20.0))
    assert [r["symbol"] for r in tab_52week._sort_rows(rows, "distance", True)] == ["NEAR", "FAR"]


def test_sort_by_distance_low_puts_nearest_the_low_first():
    import tab_52week
    rows = _rows(("FAR", -40.0, 2.8, 1.0, 10.0), ("NEAR", -60.0, 0.2, 1.0, 20.0))
    assert [r["symbol"] for r in tab_52week._sort_rows(rows, "distance", False)] == ["NEAR", "FAR"]


def test_sort_by_volume_is_descending():
    import tab_52week
    rows = _rows(("LO", -1.0, 1.0, 0.5, 10.0), ("HI", -1.0, 1.0, 3.2, 20.0))
    assert [r["symbol"] for r in tab_52week._sort_rows(rows, "volume", True)] == ["HI", "LO"]


def test_sort_by_symbol_is_alphabetical():
    import tab_52week
    rows = _rows(("ZZZ", -1.0, 1.0, 1.0, 10.0), ("AAA", -1.0, 1.0, 1.0, 20.0))
    assert [r["symbol"] for r in tab_52week._sort_rows(rows, "symbol", True)] == ["AAA", "ZZZ"]


def test_sorting_tolerates_missing_values_without_crashing():
    import tab_52week
    rows = _rows(("A", None, None, None, None), ("B", -1.0, 1.0, 2.0, 5.0))
    for mode in ("distance", "volume", "symbol", "price"):
        for is_high in (True, False):
            assert len(tab_52week._sort_rows(rows, mode, is_high)) == 2


# ── full render in a real Streamlit runtime ─────────────────────────────────

def test_tab_renders_end_to_end_in_streamlit():
    """Exercises the real render path -- st.tabs, checkboxes, the selectbox and
    the health line. The dashboard wraps this tab in a try/except that turns a
    failure into st.error, so a page that loads is not evidence the tab works."""
    pytest.importorskip("streamlit.testing.v1")
    from streamlit.testing.v1 import AppTest

    script = (
        "import sys; sys.path.insert(0, %r)\n"
        "import tab_52week\n"
        "import tests.test_levels_52w as T\n"
        "import levels_52w\n"
        "data = {'AAA': T._frame(close=99.5), 'BBB': T._frame(close=50.2)}\n"
        "tab_52week._load_52w = lambda: levels_52w.scan(price_data=data)\n"
        "tab_52week.render_52week_tab()\n"
    ) % str(__import__("pathlib").Path(__file__).resolve().parent.parent)

    at = AppTest.from_string(script, default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert len(at.tabs) == 2            # High and Low
    assert len(at.checkbox) == 6        # three filters per side
    assert len(at.selectbox) == 2       # one sort control per side
    markup = " ".join(m.value for m in at.markdown)
    assert "w52-grid" in markup
    assert "Prices as of" in markup
    assert "not a signal" in markup     # the disclaimer must survive


def test_tab_surfaces_a_load_error_instead_of_an_empty_table():
    pytest.importorskip("streamlit.testing.v1")
    from streamlit.testing.v1 import AppTest

    script = (
        "import sys; sys.path.insert(0, %r)\n"
        "import tab_52week\n"
        "tab_52week._load_52w = lambda: {'error': 'cache missing', 'highs': [], 'lows': []}\n"
        "tab_52week.render_52week_tab()\n"
    ) % str(__import__("pathlib").Path(__file__).resolve().parent.parent)

    at = AppTest.from_string(script, default_timeout=120).run()
    assert not at.exception
    assert any("cache missing" in e.value for e in at.error)


# ---------------------------------------------------------------------------
# VIVEK / OUR state
#
# These columns are OBSERVED, never computed here and never used to include,
# exclude, rank or score a row. The tests below exist because the original
# implementation imported a module that does not exist and passed a symbol
# where a DataFrame was required; a bare `except Exception: return ""` turned
# both errors into a blank cell, so the column silently reported nothing for
# every stock and 48 passing tests never noticed.
# ---------------------------------------------------------------------------

def _make_df(n=300, start=100.0):
    idx = pd.date_range("2024-01-01", periods=n, freq="B")
    close = np.linspace(start, start * 1.5, n)
    return pd.DataFrame({"Open": close, "High": close * 1.01,
                         "Low": close * 0.99, "Close": close,
                         "Volume": np.full(n, 1_000_000.0)}, index=idx)


def test_vivek_adapter_target_actually_exists():
    """Regression: the adapter must be importable and accept (symbol, df).

    This is the assertion that was missing. `_vivek_state` swallows every
    exception by design, so a broken import is invisible through it -- the
    target has to be checked directly.
    """
    import inspect
    from strategies.vivek_strategy import get_vivek_signal
    params = list(inspect.signature(get_vivek_signal).parameters)
    assert params[:2] == ["symbol", "df"]


def test_our_adapter_target_actually_exists():
    import inspect
    from strategies.our_strategy import get_our_signal
    params = list(inspect.signature(get_our_signal).parameters)
    assert params[:2] == ["symbol", "df"]


def test_vivek_state_is_populated_from_a_frame():
    state = L._vivek_state("RELIANCE", _make_df())
    assert state, "VIVEK state came back blank for a well-formed frame"
    assert state in {"BUY", "SELL", "CLOSE", "HOLD", "NO_DATA"}


def test_our_state_is_populated_from_a_frame():
    out = L._our_state("RELIANCE", _make_df())
    assert out["state"], "OUR state came back blank for a well-formed frame"
    assert out["state"] in {"BUY", "SELL", "CLOSE", "HOLD", "NO_DATA"}
    assert out["score"] is None or 0.0 <= out["score"] <= 100.0


def test_state_lookups_degrade_to_blank_when_the_adapter_raises(monkeypatch):
    import strategies.vivek_strategy as vs
    import strategies.our_strategy as os_
    monkeypatch.setattr(vs, "get_vivek_signal",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(os_, "get_our_signal",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert L._vivek_state("RELIANCE", _make_df()) == ""
    assert L._our_state("RELIANCE", _make_df()) == {"state": "", "score": None}


def test_state_lookups_never_raise_on_a_none_frame():
    """An unavailable frame must render blank, not crash the tab."""
    assert isinstance(L._vivek_state("NOSUCHSYM", None), str)
    assert isinstance(L._our_state("NOSUCHSYM", None)["state"], str)


def test_decorate_carries_both_states_onto_the_row():
    row = {"symbol": "RELIANCE", "close": 100.0, "pct_from_high": 0.5}
    out = L._decorate(row, "AT_HIGH", False, None, _make_df(), {})
    assert "vivek_state" in out and "our_state" in out and "our_score" in out
    assert out["vivek_state"] != "", "decorate produced a blank VIVEK cell"
    assert out["our_state"] != "", "decorate produced a blank OUR cell"


def test_decorate_reuses_the_cache_instead_of_recomputing(monkeypatch):
    """A symbol in both the high and low tables is looked up once."""
    calls = []
    monkeypatch.setattr(L, "_vivek_state", lambda s, d=None: calls.append(s) or "HOLD")
    monkeypatch.setattr(L, "_our_state", lambda s, d=None: {"state": "HOLD", "score": 50.0})
    cache = {}
    row = {"symbol": "RELIANCE", "close": 100.0}
    L._decorate(dict(row), "AT_HIGH", False, None, None, cache)
    L._decorate(dict(row), "AT_LOW", False, None, None, cache)
    assert calls == ["RELIANCE"], "state was recomputed for a cached symbol"


def test_state_lookup_does_not_open_a_second_download_path(monkeypatch):
    """The adapters must be handed the frame scan() already holds."""
    seen = {}

    def fake_vivek(symbol, df=None, **k):
        seen["df_is_none"] = df is None
        class S: signal = "HOLD"
        return S()

    import strategies.vivek_strategy as vs
    monkeypatch.setattr(vs, "get_vivek_signal", fake_vivek)
    L._vivek_state("RELIANCE", _make_df())
    assert seen["df_is_none"] is False, "adapter was called without the frame in hand"
