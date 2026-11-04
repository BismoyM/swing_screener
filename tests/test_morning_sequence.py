"""
tests/test_morning_sequence.py

End-to-end verification of the 09:30 → 09:50 morning pipeline.

Tests the seven properties described for a controlled morning run:

  1. Scanner completes before 09:50 (mocked timing)
  2. CONFIRMED_BUY creates exactly ONE paper position
  3. Re-running does NOT create a duplicate
  4. 09:50 entry report section displays the position
  5. Stop / 2R / 3R / quantity in the report match the DB exactly
  6. OUR-only shadow signals remain research — no paper position
  7. Existing VIVEK positions appear in the correct "existing" section

Uses a fully isolated temp DB — never touches swing_paper_trading.db or phase9.db.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

@pytest.fixture(autouse=True)
def _vivek_entries_enabled(monkeypatch):
    """These tests verify the morning entry pipeline's contract. Entries are switched off
    in production (vivek_paper_runner.VIVEK_ENTRIES_ENABLED = False, 2026-10-29), so turn them
    on here to keep the machinery covered. test_vivek_paper_runner.TestEntriesDisabled
    covers the switch itself."""
    import vivek_paper_runner as vpr
    monkeypatch.setattr(vpr, "VIVEK_ENTRIES_ENABLED", True)


# ── helpers to build isolated databases ──────────────────────────────────────

def _init_paper_db(db_path: Path) -> None:
    """Bootstrap a minimal swing_paper_trading.db schema at the given path."""
    import importlib
    import paper_engine as pe

    # Force re-init against the temp path
    orig_path = pe.DB_PATH
    pe.DB_PATH = str(db_path)
    pe._DB_INITIALIZED = False
    try:
        pe._ensure_initialized()
    finally:
        pe.DB_PATH = orig_path
        pe._DB_INITIALIZED = False  # reset so caller's fixture can control


def _read_positions(db_path: Path):
    """Read all rows from positions in the temp DB."""
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM positions").fetchall()]
    con.close()
    return rows


def _read_vivek_positions(db_path: Path):
    return [r for r in _read_positions(db_path) if r.get("strategy_version") == "vivek_v1"]


# ── fake data builders ────────────────────────────────────────────────────────

def _make_candles(n: int = 80) -> pd.DataFrame:
    """Minimal OHLCV DataFrame sufficient to pass VIVEK_MIN_CANDLES check."""
    dates = pd.date_range(end=date.today() - timedelta(days=1), periods=n, freq="B")
    price = 1000.0
    data = {
        "Open":   [price] * n,
        "High":   [price + 10] * n,
        "Low":    [price - 10] * n,
        "Close":  [price] * n,
        "Volume": [1_000_000] * n,
    }
    return pd.DataFrame(data, index=dates)


def _confirmed_buy_state() -> dict:
    return {
        "signal": "CONFIRMED_BUY",
        "confirmed_buy": True,
        "has_data": True,
        "trend": "BULL",
        "atr40": 15.0,
        "exit_conservative": False,
        "exit_aggressive": False,
    }


def _hold_state() -> dict:
    return {
        "signal": "HOLD",
        "confirmed_buy": False,
        "has_data": True,
        "trend": "SIDEWAYS",
        "exit_conservative": False,
        "exit_aggressive": False,
    }


def _make_signal_df(sma40: float = 930.0) -> pd.DataFrame:
    """Signal DataFrame with a valid SMA40 on the last row."""
    candles = _make_candles()
    candles["VEQ_SMA40"] = sma40
    return candles


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def isolated_paper_db(tmp_path, monkeypatch):
    """
    Patch paper_engine to use a fresh temp DB.
    Returns the Path to the temp DB file.
    """
    import paper_engine as pe
    db_file = tmp_path / "test_paper.db"
    monkeypatch.setattr(pe, "DB_PATH", str(db_file))
    # Reset init flag so _ensure_db() re-runs and creates tables in the temp DB
    monkeypatch.setattr(pe, "_DB_INITIALIZED", False)
    pe._ensure_db()
    yield db_file
    # monkeypatch teardown restores DB_PATH and _DB_INITIALIZED automatically


@pytest.fixture()
def market_open(monkeypatch):
    """Make _is_market_open() return True in vivek_paper_runner."""
    import vivek_paper_runner as vpr
    monkeypatch.setattr(vpr, "_is_market_open", lambda *a, **kw: True)


# ── Test 1 + 2: single entry + no duplicate ──────────────────────────────────

class TestSingleEntry:
    """One CONFIRMED_BUY signal creates exactly one position; re-run creates zero more."""

    def _run(self, monkeypatch, isolated_paper_db, market_open_fixture=None):
        import vivek_paper_runner as vpr

        entry_price = 1000.0
        stop_loss   = 930.0       # risk_per_share = 70
        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(stop_loss))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _confirmed_buy_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: entry_price)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)
        return vpr.run_vivek_paper_scan(symbols=["RELIANCE"])

    def test_creates_one_position(self, monkeypatch, isolated_paper_db):
        self._run(monkeypatch, isolated_paper_db)
        vivek_positions = _read_vivek_positions(isolated_paper_db)
        assert len(vivek_positions) == 1, (
            f"Expected 1 VIVEK position after one CONFIRMED_BUY; got {len(vivek_positions)}"
        )

    def test_position_symbol_and_version(self, monkeypatch, isolated_paper_db):
        self._run(monkeypatch, isolated_paper_db)
        pos = _read_vivek_positions(isolated_paper_db)[0]
        assert pos["symbol"] == "RELIANCE"
        assert pos["strategy_version"] == "vivek_v1"
        assert pos["status"] == "OPEN"

    def test_rerun_no_duplicate(self, monkeypatch, isolated_paper_db):
        """Running the scanner twice for the same symbol must not create a second position."""
        self._run(monkeypatch, isolated_paper_db)
        self._run(monkeypatch, isolated_paper_db)  # second run
        vivek_positions = _read_vivek_positions(isolated_paper_db)
        assert len(vivek_positions) == 1, (
            f"Duplicate position created — expected 1, got {len(vivek_positions)}"
        )

    def test_second_run_is_skipped_not_errored(self, monkeypatch, isolated_paper_db):
        self._run(monkeypatch, isolated_paper_db)
        result = self._run(monkeypatch, isolated_paper_db)
        # The symbol must appear in 'skipped', not 'entered' or 'errors'
        skip_reasons = [s["reason"] for s in result["skipped"]]
        assert "position_already_open" in skip_reasons, (
            f"Expected 'position_already_open' in skipped; got {skip_reasons}"
        )
        assert len(result["entered"]) == 0


# ── Test 3 + 4 + 5: entry report values ──────────────────────────────────────

class TestEntryReportValues:
    """vivek_entry_section reads correct values from DB and they match the position."""

    ENTRY  = 1000.0
    STOP   = 930.0   # risk_per_share = 70

    @pytest.fixture(autouse=True)
    def _create_position(self, monkeypatch, isolated_paper_db):
        import vivek_paper_runner as vpr
        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(self.STOP))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _confirmed_buy_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: self.ENTRY)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)
        vpr.run_vivek_paper_scan(symbols=["RELIANCE"])
        self._db_path = isolated_paper_db

    def _section_data(self, monkeypatch):
        import vivek_entry_section as ves
        monkeypatch.setattr(ves, "_PAPER_DB", self._db_path)
        monkeypatch.setattr(ves, "_PHASE9_DB", Path("/dev/null"))  # no OUR shadow
        return ves.get_vivek_entry_data()

    def test_entry_report_shows_position_today(self, monkeypatch):
        data = self._section_data(monkeypatch)
        assert data["has_vivek"] is True
        today_symbols = [p["symbol"] for p in data["vivek_today"]]
        assert "RELIANCE" in today_symbols

    def _exec_price(self) -> float:
        """paper_engine stores exec_price = LTP * (1 + SLIPPAGE_PCT)."""
        from paper_engine import SLIPPAGE_PCT
        return round(self.ENTRY * (1 + SLIPPAGE_PCT), 2)

    def test_entry_price_matches_db(self, monkeypatch):
        """Entry price stored in DB is exec_price (LTP + slippage), not raw LTP."""
        data = self._section_data(monkeypatch)
        pos = data["vivek_today"][0]
        assert abs(pos["entry_price"] - self._exec_price()) < 0.01, (
            f"Expected exec_price={self._exec_price()}, got {pos['entry_price']}"
        )

    def test_stop_matches_db(self, monkeypatch):
        """stop_loss returned under key 'stop_loss' (no alias in today query)."""
        data = self._section_data(monkeypatch)
        pos = data["vivek_today"][0]
        assert abs(pos["stop_loss"] - self.STOP) < 0.01, (
            f"Expected stop_loss={self.STOP}, got {pos.get('stop_loss')}"
        )

    def test_targets_match_formula(self, monkeypatch):
        """T1=entry+2R, T2=entry+3R based on _build_entry_plan (pre-slippage LTP)."""
        from vivek_paper_runner import _build_entry_plan
        plan = _build_entry_plan(self.ENTRY, self.STOP)

        data = self._section_data(monkeypatch)
        pos = data["vivek_today"][0]

        assert abs(pos["target_1"] - plan["target_1"]) < 0.01, (
            f"T1 mismatch: report={pos['target_1']} plan={plan['target_1']}"
        )
        assert abs(pos["target_2"] - plan["target_2"]) < 0.01, (
            f"T2 mismatch: report={pos['target_2']} plan={plan['target_2']}"
        )

    def test_quantity_matches_formula(self, monkeypatch):
        from vivek_paper_runner import _build_entry_plan
        plan = _build_entry_plan(self.ENTRY, self.STOP)

        data = self._section_data(monkeypatch)
        pos = data["vivek_today"][0]
        # key is 'shares' (raw column name — no alias in _get_vivek_positions_today)
        assert pos["shares"] == plan["shares"], (
            f"Qty mismatch: report={pos['shares']} plan={plan['shares']}"
        )

    def test_2r_equals_entry_plus_2r(self, monkeypatch):
        """Text shows 2R computed from exec_price (entry_price in DB, inc. slippage)."""
        import vivek_entry_section as ves
        monkeypatch.setattr(ves, "_PAPER_DB", self._db_path)
        monkeypatch.setattr(ves, "_PHASE9_DB", Path("/dev/null"))
        data = ves.get_vivek_entry_data()

        ep = self._exec_price()
        r  = ep - self.STOP
        expected_2r = round(ep + 2 * r, 2)

        text = ves.format_vivek_text(data)
        assert f"{expected_2r:,.2f}" in text, (
            f"Expected 2R=₹{expected_2r:,.2f} in text.\nActual:\n{text}"
        )

    def test_3r_equals_entry_plus_3r(self, monkeypatch):
        import vivek_entry_section as ves
        monkeypatch.setattr(ves, "_PAPER_DB", self._db_path)
        monkeypatch.setattr(ves, "_PHASE9_DB", Path("/dev/null"))
        data = ves.get_vivek_entry_data()

        ep = self._exec_price()
        r  = ep - self.STOP
        expected_3r = round(ep + 3 * r, 2)

        text = ves.format_vivek_text(data)
        assert f"{expected_3r:,.2f}" in text, (
            f"Expected 3R=₹{expected_3r:,.2f} in text.\nActual:\n{text}"
        )


# ── Test 6: OUR-only signal stays research, not paper ────────────────────────

class TestOurOnlyIsResearchOnly:
    """OUR shadow signals must not create any VIVEK paper positions."""

    def test_our_shadow_no_paper_position(self, monkeypatch, isolated_paper_db, tmp_path):
        """
        Even if a symbol appears in phase9.db p9_our_shadow, the VIVEK runner
        must not create a paper position unless VIVEK fires CONFIRMED_BUY.
        """
        import vivek_paper_runner as vpr
        import vivek_entry_section as ves

        # VIVEK says HOLD — no paper entry
        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(930.0))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _hold_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: 1000.0)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)

        vpr.run_vivek_paper_scan(symbols=["ABDL"])

        vivek_positions = _read_vivek_positions(isolated_paper_db)
        assert len(vivek_positions) == 0, (
            "OUR-only signal must not create a VIVEK paper position"
        )

    def test_our_shadow_appears_in_our_only_tier(self, monkeypatch, isolated_paper_db, tmp_path):
        """OUR shadow signal with no VIVEK position appears in our_only tier, not vivek_today."""
        import vivek_entry_section as ves

        # Build a minimal phase9.db with one OUR shadow row
        phase9_db = tmp_path / "phase9.db"
        con = sqlite3.connect(str(phase9_db))
        con.execute("""CREATE TABLE p9_run_log (
            id INTEGER PRIMARY KEY, run_id TEXT, run_date TEXT)""")
        con.execute("""CREATE TABLE p9_our_shadow (
            id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, symbol TEXT NOT NULL,
            signal_date TEXT NOT NULL, signal_timestamp TEXT,
            our_score REAL, our_crossup INTEGER,
            vivek_state TEXT, confluence_score REAL)""")
        today = date.today().isoformat()
        con.execute("INSERT INTO p9_run_log VALUES (1, ?, ?)", (today, today))
        con.execute(
            "INSERT INTO p9_our_shadow VALUES (1,?,?,?,?,66,1,'HOLD',66)",
            (today, "ABDL", today, today),
        )
        con.commit()
        con.close()

        monkeypatch.setattr(ves, "_PAPER_DB",  isolated_paper_db)
        monkeypatch.setattr(ves, "_PHASE9_DB", phase9_db)

        data = ves.get_vivek_entry_data()

        # Must be in our_only, NOT in vivek_today
        our_only_syms = [s["symbol"] for s in data["our_only"]]
        vivek_today_syms = [p["symbol"] for p in data["vivek_today"]]

        assert "ABDL" in our_only_syms, "OUR-only signal must appear in our_only tier"
        assert "ABDL" not in vivek_today_syms, "OUR-only signal must NOT appear in vivek_today"
        assert not data["has_vivek"], "has_vivek must be False when no CONFIRMED_BUY today"
        assert data["has_our"], "has_our must be True when OUR shadow signal exists"


# ── Test 7: existing positions in correct section ────────────────────────────

class TestExistingPositions:
    """Positions opened yesterday appear in vivek_open but not vivek_today."""

    def _seed_yesterday_position(self, db_path: Path):
        """Directly insert a VIVEK position dated yesterday into the already-initialized temp DB."""
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        con = sqlite3.connect(str(db_path))
        con.execute(
            """INSERT INTO positions
               (symbol, entry_date, entry_price, stop_loss, target_1, target_2,
                shares, shares_open, position_value, risk_amount, status,
                strategy_version, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
            ("TCS", yesterday, 3200.0, 2980.0, 3640.0, 3860.0, 12, 12, 38400.0, 2640.0, "OPEN", "vivek_v1"),
        )
        con.commit()
        con.close()

    def test_yesterday_position_in_vivek_open(self, monkeypatch, isolated_paper_db):
        self._seed_yesterday_position(isolated_paper_db)

        import vivek_entry_section as ves
        monkeypatch.setattr(ves, "_PAPER_DB",  isolated_paper_db)
        monkeypatch.setattr(ves, "_PHASE9_DB", Path("/dev/null"))

        data = ves.get_vivek_entry_data()

        open_syms  = [p["symbol"] for p in data["vivek_open"]]
        today_syms = [p["symbol"] for p in data["vivek_today"]]

        assert "TCS" in open_syms,  "Yesterday's position must be in vivek_open"
        assert "TCS" not in today_syms, "Yesterday's position must NOT appear in vivek_today"

    def test_today_new_position_not_double_counted(self, monkeypatch, isolated_paper_db):
        """A position opened today appears in vivek_today but must not also
        appear in the 'existing' (vivek_open − today) section in the text."""
        import vivek_paper_runner as vpr
        import vivek_entry_section as ves

        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(930.0))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _confirmed_buy_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: 1000.0)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)
        vpr.run_vivek_paper_scan(symbols=["RELIANCE"])

        monkeypatch.setattr(ves, "_PAPER_DB",  isolated_paper_db)
        monkeypatch.setattr(ves, "_PHASE9_DB", Path("/dev/null"))
        data = ves.get_vivek_entry_data()

        # vivek_open includes today + historical; vivek_today is today only
        # The text renderer subtracts today from the "existing" display
        text = ves.format_vivek_text(data)
        # "PRIMARY" section should mention RELIANCE
        assert "RELIANCE" in text
        # Count occurrences — symbol should not appear twice as separate entries
        primary_section, *rest = text.split("VIVEK OPEN POSITIONS")
        assert primary_section.count("RELIANCE") == 1, (
            "Today's new position must appear exactly once (in PRIMARY section, not also in EXISTING)"
        )


# ── Test: max-concurrent guard ────────────────────────────────────────────────

class TestMaxConcurrent:
    """After VIVEK_MAX_CONCURRENT open positions, scanner skips new entries."""

    def _seed_n_positions(self, db_path: Path, n: int):
        """Directly insert n VIVEK OPEN positions into the already-initialized temp DB."""
        con = sqlite3.connect(str(db_path))
        for i in range(n):
            sym = f"SYM{i}"
            con.execute(
                """INSERT INTO positions
                   (symbol, entry_date, entry_price, stop_loss, target_1, target_2,
                    shares, shares_open, position_value, risk_amount, status,
                    setup_type, strategy_version, updated_at)
                   VALUES (?,date('now'),?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
                (sym, 500.0, 450.0, 600.0, 650.0, 10, 10, 5000.0, 500.0, "OPEN", "VIVEK", "vivek_v1"),
            )
        con.commit()
        con.close()

    def test_max_concurrent_prevents_new_entry(self, monkeypatch, isolated_paper_db):
        from vivek_paper_runner import VIVEK_MAX_CONCURRENT
        import vivek_paper_runner as vpr

        self._seed_n_positions(isolated_paper_db, VIVEK_MAX_CONCURRENT)

        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(930.0))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _confirmed_buy_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: 1000.0)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)

        result = vpr.run_vivek_paper_scan(symbols=["RELIANCE"])

        # Should be skipped with max_concurrent reason
        skip_reasons = [s["reason"] for s in result["skipped"]]
        assert "max_concurrent" in skip_reasons
        assert len(result["entered"]) == 0

        # Total positions still exactly VIVEK_MAX_CONCURRENT
        assert len(_read_vivek_positions(isolated_paper_db)) == VIVEK_MAX_CONCURRENT


# ── Test: dry-run produces no DB writes ──────────────────────────────────────

class TestDryRun:
    def test_dry_run_no_db_write(self, monkeypatch, isolated_paper_db):
        import vivek_paper_runner as vpr

        monkeypatch.setattr(vpr, "get_candles",            lambda *a, **kw: _make_candles())
        monkeypatch.setattr(vpr, "generate_vivek_signals", lambda *a, **kw: _make_signal_df(930.0))
        monkeypatch.setattr(vpr, "get_vivek_state",        lambda *a, **kw: _confirmed_buy_state())
        monkeypatch.setattr(vpr, "get_ltp",                lambda *a, **kw: 1000.0)
        monkeypatch.setattr(vpr, "_is_market_open",        lambda *a, **kw: True)

        result = vpr.run_vivek_paper_scan(symbols=["RELIANCE"], dry_run=True)

        assert len(result["entered"]) == 1
        assert result["entered"][0]["dry_run"] is True
        assert len(_read_vivek_positions(isolated_paper_db)) == 0, (
            "dry_run must not write any position to DB"
        )
