"""Tests for options_overnight.py -- the research orchestration runner.

Offline: a fake provider and fake sweep rows stand in for the archive, so these
never touch the network, the bhavcopy cache or SQLite.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

import options_overnight as ov


# ---------------------------------------------------------------------------
# _jsonable
# ---------------------------------------------------------------------------

def test_jsonable_serialises_dates():
    out = ov._jsonable({"d": date(2025, 8, 1)})
    assert out == {"d": "2025-08-01"}
    json.dumps(out)


def test_jsonable_handles_nested_structures():
    out = ov._jsonable({"a": [date(2025, 1, 2), {"b": date(2025, 1, 3)}]})
    assert out == {"a": ["2025-01-02", {"b": "2025-01-03"}]}
    json.dumps(out)


def test_jsonable_coerces_numpy_scalars():
    np = pytest.importorskip("numpy")
    out = ov._jsonable({"n": np.float64(1.5), "i": np.int64(3)})
    assert out == {"n": 1.5, "i": 3}
    json.dumps(out)


def test_jsonable_stringifies_non_serialisable_keys():
    out = ov._jsonable({date(2025, 8, 1): 1})
    assert out == {"2025-08-01": 1}
    json.dumps(out)


# ---------------------------------------------------------------------------
# discover_window
# ---------------------------------------------------------------------------

class _FakeProvider(object):
    def __init__(self, by_symbol):
        self._by = by_symbol

    def available_dates(self, symbol=None):
        return self._by.get(symbol, [])


def test_discover_window_spans_all_symbols():
    p = _FakeProvider({
        "NIFTY": [date(2025, 8, 1), date(2025, 8, 5)],
        "BANKNIFTY": [date(2025, 7, 20), date(2025, 8, 3)],
    })
    w = ov.discover_window(p, ["NIFTY", "BANKNIFTY"])
    assert w["start"] == date(2025, 7, 20)
    assert w["end"] == date(2025, 8, 5)
    assert w["days_per_symbol"] == {"NIFTY": 2, "BANKNIFTY": 2}


def test_discover_window_returns_none_when_cache_empty():
    assert ov.discover_window(_FakeProvider({}), ["NIFTY"]) is None


def test_discover_window_survives_a_failing_symbol():
    """One bad symbol must not abort a multi-symbol overnight run."""
    class _Partial(object):
        def available_dates(self, symbol=None):
            if symbol == "BAD":
                raise RuntimeError("boom")
            return [date(2025, 8, 1)]

    w = ov.discover_window(_Partial(), ["BAD", "NIFTY"])
    assert w is not None
    assert w["start"] == date(2025, 8, 1)
    assert "BAD" not in w["days_per_symbol"]


def test_discover_window_ignores_symbol_with_no_dates():
    p = _FakeProvider({"NIFTY": [date(2025, 8, 1)], "EMPTY": []})
    w = ov.discover_window(p, ["NIFTY", "EMPTY"])
    assert w["days_per_symbol"]["EMPTY"] == 0
    assert w["start"] == date(2025, 8, 1)


# ---------------------------------------------------------------------------
# render_report
# ---------------------------------------------------------------------------

def _result(**over):
    base = {
        "ok": True,
        "generated_at": "2025-08-10T01:00:00",
        "window": {"start": "2025-08-01", "end": "2025-08-09"},
        "elapsed_sec": 12.0,
        "baseline": {
            "stats": {"trades": 40, "win_rate": 55.0, "gross_pnl": 9000.0,
                      "charges": 2000.0, "net_pnl": 7000.0,
                      "profit_factor": 1.4, "expectancy": 175.0,
                      "max_drawdown": 3000.0, "max_drawdown_pct": 4.0},
            "by_symbol": {"NIFTY": {"trades": 40, "win_rate": 55.0,
                                    "net_pnl": 7000.0, "profit_factor": 1.4}},
            "by_exit_reason": {},
            "ohlc_source": {"NIFTY": "candles"},
        },
        "sweeps": {},
    }
    base.update(over)
    return base


def test_report_states_in_sample_limitation():
    """The honesty caveat is the point of the report; it must never drop out."""
    md = ov.render_report(_result())
    assert "In-sample" in md
    assert "SUGGESTIVE" in md
    assert "Do **not** change live config" in md


def test_report_shows_net_and_charges_not_just_gross():
    md = ov.render_report(_result())
    assert "Net P&L" in md and "7000" in md
    assert "Charges" in md and "2000" in md


def test_report_warns_when_underlying_is_close_only():
    res = _result()
    res["baseline"]["ohlc_source"] = {"NIFTY": "bhavcopy_close_only"}
    md = ov.render_report(res)
    assert "close_only" in md or "Close-only" in md
    assert "indicative only" in md


def test_report_has_no_close_only_warning_when_candles_used():
    md = ov.render_report(_result())
    assert "indicative only" not in md


def test_report_renders_sweep_tables():
    res = _result(sweeps={"wall_ratio": [
        {"value": 1.5, "stats": {"trades": 40, "win_rate": 55.0,
                                 "net_pnl": 7000.0, "profit_factor": 1.4,
                                 "max_drawdown": 3000.0}},
        {"value": 3.0, "stats": {"trades": 8, "win_rate": 75.0,
                                 "net_pnl": 9000.0, "profit_factor": 2.9,
                                 "max_drawdown": 900.0}},
    ]})
    md = ov.render_report(res)
    assert "### wall_ratio" in md
    assert "one parameter at a time" in md.lower()
    assert "1.5" in md and "3.0" in md


def test_report_surfaces_a_failed_sweep_rather_than_hiding_it():
    res = _result(sweeps={"target_pct": {"error": "provider exploded"}})
    md = ov.render_report(res)
    assert "provider exploded" in md


def test_report_handles_none_metrics():
    """An empty backtest yields None metrics; they must render, not crash."""
    res = _result()
    res["baseline"]["stats"] = {"trades": 0, "win_rate": None,
                                "net_pnl": 0.0, "profit_factor": None,
                                "max_drawdown_pct": None}
    md = ov.render_report(res)
    assert "--" in md


def test_report_for_failed_run_says_so():
    md = ov.render_report({"ok": False, "error": "no data"})
    assert "FAILED" in md and "no data" in md


def test_report_embeds_evidence_as_valid_json():
    res = _result()
    res["evidence"] = {"report": {"counts": {"SUGGESTIVE": 4}}}
    md = ov.render_report(res)
    assert "```json" in md
    blob = md.split("```json", 1)[1].split("```", 1)[0]
    assert json.loads(blob)["counts"]["SUGGESTIVE"] == 4


# ---------------------------------------------------------------------------
# run() wiring
# ---------------------------------------------------------------------------

def test_run_reports_missing_data_without_raising(monkeypatch, tmp_path):
    import options_backtest as bt
    monkeypatch.setattr(bt, "HistoryProvider", lambda *a, **k: _FakeProvider({}))
    res = ov.run(["NIFTY"], out_dir=str(tmp_path))
    assert res["ok"] is False
    assert "No cached bhavcopy data" in res["error"]


def test_sweeps_are_one_parameter_at_a_time():
    """Guards the anti-overfitting design: never a combinatorial grid."""
    params = [p for p, _ in ov.SWEEPS]
    assert len(params) == len(set(params))
    for _, values in ov.SWEEPS:
        assert len(values) >= 2


# ---------------------------------------------------------------------------
# Upper-bound diagnostic
# ---------------------------------------------------------------------------

def test_upper_bound_is_labelled_a_ceiling_not_a_proposal():
    res = _result()
    res["upper_bound"] = {
        "params": {"max_dte": 7},
        "runs": {"with_slippage": {"trades": 20, "win_rate": 55.0,
                                   "gross_pnl": -727.0, "charges": 2413.0,
                                   "net_pnl": -3140.0, "profit_factor": 0.9},
                 "zero_slippage": {"trades": 20, "win_rate": 60.0,
                                   "gross_pnl": 13654.0, "charges": 2513.0,
                                   "net_pnl": 11141.0, "profit_factor": 1.42}},
    }
    md = ov.render_report(res)
    assert "overfitted" in md.lower()
    assert "ceiling" in md.lower() or "not a candidate" in md.lower()


def test_report_calls_out_cost_driven_edge():
    """Loses with slippage, wins without -> must be named as a cost problem."""
    res = _result()
    res["upper_bound"] = {"params": {}, "runs": {
        "with_slippage": {"net_pnl": -3140.0, "profit_factor": 0.9},
        "zero_slippage": {"net_pnl": 11141.0, "profit_factor": 1.42}}}
    md = ov.render_report(res)
    assert "execution assumption" in md


def test_report_calls_out_signal_driven_loss():
    """Loses even at zero slippage -> must blame the signal, not costs."""
    res = _result()
    res["upper_bound"] = {"params": {}, "runs": {
        "with_slippage": {"net_pnl": -9000.0, "profit_factor": 0.4},
        "zero_slippage": {"net_pnl": -5000.0, "profit_factor": 0.7}}}
    md = ov.render_report(res)
    assert "signal itself" in md


def test_wall_ratio_sweep_spans_binding_values():
    """Measured OI ratios run 26x-198x above median; 1.5-3.0 never binds.

    A sweep confined to the non-binding range returns identical rows and looks
    like the parameter does not matter, when in fact it was never tested.
    """
    vals = dict(ov.SWEEPS)["wall_ratio"]
    assert max(vals) >= 50, "must probe where the wall filter actually bites"


def test_upper_bound_params_are_real_config_fields():
    bt = pytest.importorskip("options_backtest")
    cfg = bt.BacktestConfig(**ov.UPPER_BOUND)
    for k, v in ov.UPPER_BOUND.items():
        assert getattr(cfg, k) == v


# ---------------------------------------------------------------------------
# Selection-order sensitivity + portfolio gate reporting
# ---------------------------------------------------------------------------

def test_report_calls_out_ordering_artifact():
    """A negative median with few profitable orderings must be named as such."""
    res = _result()
    res["sensitivity"] = {"seeds": 40, "net_min": -239257.0,
                          "net_median": -61902.0, "net_mean": -48094.0,
                          "net_max": 184639.0, "net_stdev": 104627.0,
                          "pf_median": 0.88, "profitable_runs": 11}
    md = ov.render_report(res)
    assert "Selection-order sensitivity" in md
    assert "artifact" in md
    assert "11 of 40" in md or "11 / 40" in md


def test_report_omits_sensitivity_verdict_when_median_is_positive():
    res = _result()
    res["sensitivity"] = {"seeds": 40, "net_min": 1.0, "net_median": 5000.0,
                          "net_mean": 5000.0, "net_max": 9000.0,
                          "net_stdev": 100.0, "pf_median": 1.4,
                          "profitable_runs": 40}
    md = ov.render_report(res)
    assert "Selection-order sensitivity" in md
    assert "is not a result" not in md


def test_report_shows_gate_rejections_and_ungated_gap():
    res = _result()
    res["baseline"]["portfolio_gate"] = {
        "candidates": 9408, "accepted": 274,
        "rejected": {"max_positions": 9134, "insufficient_capital": 0}}
    res["baseline"]["unconstrained_stats"] = {"trades": 9408,
                                              "net_pnl": 233779098.0}
    md = ov.render_report(res)
    assert "9408" in md and "274" in md
    assert "nobody could" in md


def test_report_survives_failed_sensitivity():
    res = _result()
    res["sensitivity"] = {"error": "boom"}
    md = ov.render_report(res)
    assert "Selection-order sensitivity" not in md
