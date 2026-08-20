"""Tests for centralized IST timezone module."""
from __future__ import annotations

import sys
import os
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ist import IST


def test_ist_is_zoneinfo_type():
    assert isinstance(IST, ZoneInfo)


def test_ist_offset_is_5h30m():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=IST)
    offset = now.utcoffset()
    assert offset == timedelta(hours=5, minutes=30)


def test_ist_no_dst():
    summer = datetime(2026, 6, 15, 12, 0, tzinfo=IST)
    winter = datetime(2026, 1, 15, 12, 0, tzinfo=IST)
    assert summer.dst() == timedelta(0)
    assert winter.dst() == timedelta(0)
    assert summer.utcoffset() == winter.utcoffset()


def test_ist_importable_from_module():
    import importlib
    mod = importlib.import_module("ist")
    assert hasattr(mod, "IST")
    assert mod.IST is IST


def test_all_files_use_same_ist_object():
    import ohlcv_cache
    import phase9_morning_section
    import strategy_center_ui

    assert ohlcv_cache._IST == IST
    assert phase9_morning_section._IST == IST
    assert strategy_center_ui._IST == IST


def test_ist_key_is_asia_kolkata():
    assert IST.key == "Asia/Kolkata"
