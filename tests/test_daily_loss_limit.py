"""
Tests for the daily loss-limit guard in intraday_paper_runner.run_scan().

Strategy: mock engine.get_portfolio_state() to control realized_pnl and
initial_capital, then assert whether run_scan() skips or proceeds to the
entry path (get_intraday_signals).
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import intraday_paper_runner as runner


@pytest.fixture(autouse=True)
def _entries_enabled(monkeypatch):
    """These tests exercise the loss-limit gate, which sits after the ENTRIES_ENABLED
    switch. Production has entries off (2026-10-29), so turn them on here;
    test_entries_disabled_blocks_new_entries_but_still_manages_exits covers the switch."""
    monkeypatch.setattr(runner, "ENTRIES_ENABLED", True)
    # the loss-limit gate sits before the signal-source branch; these tests use the
    # legacy signal fetch as their "got past the gate" probe, so pin that source
    monkeypatch.setattr(runner, "SIGNAL_SOURCE", "ics")


# ── helpers ─────────────────────────────────────────────────────────────────

def _portfolio(realized_pnl: float, initial_capital: float = 100_000.0) -> dict:
    return {
        "cash": initial_capital + realized_pnl,
        "initial_capital": initial_capital,
        "realized_pnl": realized_pnl,
        # run_scan()'s daily loss-limit guard reads TODAY's realized P&L
        # (engine.get_portfolio_state()["today_pnl"]), not all-time realized_pnl.
        "today_pnl": realized_pnl,
        "unrealized_pnl": 0.0,
        "open_positions": 0,
        "total_value": initial_capital + realized_pnl,
        "total_pnl": realized_pnl,
        "total_pnl_pct": realized_pnl / initial_capital * 100,
    }


def _patch_run_scan(realized_pnl: float, initial_capital: float = 100_000.0):
    """Context manager that patches all external I/O in run_scan()."""
    return [
        patch("intraday_paper_runner.engine.ensure_db"),
        patch("intraday_paper_runner._force_close_stale"),
        patch("intraday_paper_runner._manage_open_positions"),
        patch("intraday_paper_runner._is_squareoff_time", return_value=False),
        patch("intraday_paper_runner._entries_allowed", return_value=True),
        # Isolate the loss-limit guard from the sibling daily-trade-cap guard,
        # which otherwise reads the real DB (engine.get_closed_trades) and makes
        # these tests depend on how many trades cron entered today.
        patch("intraday_paper_runner._todays_entry_count", return_value=0),
        patch(
            "intraday_paper_runner.engine.get_portfolio_state",
            return_value=_portfolio(realized_pnl, initial_capital),
        ),
    ]


# ── tests ────────────────────────────────────────────────────────────────────

def test_entries_blocked_when_loss_limit_hit():
    """realized_pnl < -2% → run_scan returns without calling get_intraday_signals."""
    import sys
    signal_mock = MagicMock(return_value=[])
    fake_module = MagicMock()
    fake_module.get_intraday_signals = signal_mock

    patches = _patch_run_scan(realized_pnl=-2_500.0)  # -2.5%, exceeds 2% limit
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        with patch("intraday_paper_runner.engine.get_open_positions", return_value=[]):
            with patch("intraday_paper_runner.engine.get_position_by_symbol", return_value=None):
                with patch.dict(sys.modules, {"intraday_entry": fake_module}):
                    summary = runner.run_scan(dry_run=True)

    assert any(s.get("reason") == "daily_loss_limit" for s in summary["skipped"]), \
        "Expected daily_loss_limit in skipped"
    signal_mock.assert_not_called()


def test_entries_allowed_when_within_limit():
    """realized_pnl = -1% (within 2% limit) → get_intraday_signals IS called."""
    import sys
    signal_mock = MagicMock(return_value=[])
    fake_module = MagicMock()
    fake_module.get_intraday_signals = signal_mock

    patches = _patch_run_scan(realized_pnl=-1_000.0)  # -1%, within limit
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        with patch("intraday_paper_runner.engine.get_open_positions", return_value=[]):
            with patch("intraday_paper_runner.engine.get_position_by_symbol", return_value=None):
                with patch.dict(sys.modules, {"intraday_entry": fake_module}):
                    summary = runner.run_scan(dry_run=True)

    assert not any(s.get("reason") == "daily_loss_limit" for s in summary["skipped"]), \
        "Should NOT block when within limit"
    signal_mock.assert_called_once()


def test_entries_allowed_when_pnl_is_zero():
    """realized_pnl = 0 → entries allowed."""
    import sys
    signal_mock = MagicMock(return_value=[])
    fake_module = MagicMock()
    fake_module.get_intraday_signals = signal_mock

    patches = _patch_run_scan(realized_pnl=0.0)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        with patch("intraday_paper_runner.engine.get_open_positions", return_value=[]):
            with patch("intraday_paper_runner.engine.get_position_by_symbol", return_value=None):
                with patch.dict(sys.modules, {"intraday_entry": fake_module}):
                    summary = runner.run_scan(dry_run=True)

    assert not any(s.get("reason") == "daily_loss_limit" for s in summary["skipped"])
    signal_mock.assert_called_once()


def test_loss_limit_exactly_at_boundary():
    """realized_pnl = exactly -2000 (= -2% of 100k) → NOT blocked (strict <)."""
    import sys
    signal_mock = MagicMock(return_value=[])
    fake_module = MagicMock()
    fake_module.get_intraday_signals = signal_mock

    patches = _patch_run_scan(realized_pnl=-2_000.0)  # exactly at boundary
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
        with patch("intraday_paper_runner.engine.get_open_positions", return_value=[]):
            with patch("intraday_paper_runner.engine.get_position_by_symbol", return_value=None):
                with patch.dict(sys.modules, {"intraday_entry": fake_module}):
                    summary = runner.run_scan(dry_run=True)

    # exactly at -2% should NOT block (guard uses strict <)
    assert not any(s.get("reason") == "daily_loss_limit" for s in summary["skipped"]), \
        "Boundary -2% should not block (guard is strict <)"


def test_loss_limit_constant_is_2pct():
    """DAILY_LOSS_LIMIT_PCT must be 0.02."""
    assert runner.DAILY_LOSS_LIMIT_PCT == 0.02


def test_entries_disabled_blocks_new_entries_but_still_manages_exits(monkeypatch):
    """ENTRIES_ENABLED=False -> no signal fetch, reason recorded, open positions still managed."""
    import sys
    monkeypatch.setattr(runner, "ENTRIES_ENABLED", False)
    signal_mock = MagicMock(return_value=[])
    fake_module = MagicMock()
    fake_module.get_intraday_signals = signal_mock

    patches = _patch_run_scan(realized_pnl=0.0)
    with patches[0], patches[1], patches[2] as manage_mock, patches[3], patches[4], patches[5], patches[6]:
        with patch.dict(sys.modules, {"intraday_entry": fake_module}):
            summary = runner.run_scan(dry_run=True)

    assert {"symbol": "*", "reason": "entries_disabled"} in summary["skipped"]
    signal_mock.assert_not_called()
    manage_mock.assert_called_once()          # stops/targets on open positions still run


def test_entries_switch_is_not_overridable(tmp_path):
    """The loop-5 override layer must never be able to switch entries back on."""
    import json
    import types
    import intraday_overrides as ovr
    p = tmp_path / "ovr.json"
    p.write_text(json.dumps({"values": {"ENTRIES_ENABLED": True, "MAX_TRADES_PER_DAY": 3}}))
    mod = types.SimpleNamespace(ENTRIES_ENABLED=False, MAX_TRADES_PER_DAY=4)
    applied = ovr.apply_to(mod, str(p))
    assert "ENTRIES_ENABLED" not in applied and mod.ENTRIES_ENABLED is False
    assert "ENTRIES_ENABLED" not in ovr.ALLOWED_PARAMS
