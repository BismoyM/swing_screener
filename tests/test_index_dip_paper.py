"""Tests for index_dip/index_dip_paper.py.  ai_assisted: true"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "index_dip"))
import index_dip_paper as ip  # noqa: E402


def _series(vals):
    return pd.Series(vals, index=pd.bdate_range("2025-01-01", periods=len(vals)), dtype=float)


def _uptrend_then_dip(n=230, drops=3):
    v = list(np.linspace(20000, 26000, n - drops)) + [26000 - 300 * (i + 1) for i in range(drops)]
    return _series(v)


def test_buys_on_dip_in_uptrend(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    out = ip.decide(c, _uptrend_then_dip())
    assert "BUY" in out
    assert c.execute("SELECT COUNT(*) FROM dip_positions WHERE status='OPEN'").fetchone()[0] == 1


def test_no_buy_below_200dma(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    v = list(np.linspace(26000, 20000, 230))      # downtrend: below 200-day average
    assert "WAIT" in ip.decide(c, _series(v))
    assert c.execute("SELECT COUNT(*) FROM dip_positions").fetchone()[0] == 0


def test_no_buy_without_dip(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    assert "WAIT" in ip.decide(c, _series(np.linspace(20000, 26000, 230)))


def test_exits_on_close_above_5dma_with_costs(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    s = _uptrend_then_dip()
    ip.decide(c, s)
    s2 = pd.concat([s, pd.Series([26500.0], index=[s.index[-1] + pd.offsets.BDay()])])
    out = ip.decide(c, s2)
    assert "SELL" in out and "5-day" in out
    entry, exit_, units, costs, net = c.execute(
        "SELECT entry_px, exit_px, units, costs, net FROM dip_positions").fetchone()
    assert abs(costs - ip.COST * units * (entry + exit_)) < 1e-6
    assert abs(net - (units * (exit_ - entry) - costs)) < 1e-6
    assert ip.capital(c) == ip.CAPITAL + net


def test_time_stop_after_10_days(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    s = _uptrend_then_dip()
    ip.decide(c, s)
    for k in range(1, 11):     # keep falling so close stays under the 5-day average
        s = pd.concat([s, pd.Series([s.iloc[-1] - 50], index=[s.index[-1] + pd.offsets.BDay()])])
        out = ip.decide(c, s)
        if k < 10:
            assert "HOLD" in out, out
    assert "10-day time stop" in out


def test_same_day_not_processed_twice(tmp_path):
    c = ip._connect(str(tmp_path / "d.db"))
    s = _uptrend_then_dip()
    ip.decide(c, s)
    assert "already processed" in ip.decide(c, s)
    assert c.execute("SELECT COUNT(*) FROM dip_positions").fetchone()[0] == 1
