"""Tests for the terminal's 52-Week Levels feed (nse-ai-terminal/backend).

The feed is a thin read-only wrapper around ``levels_52w.scan()``. What matters
here is not the scan maths (covered by tests/test_levels_52w.py) but the
*contract with the UI*:

  * a failure must surface as an honest ``error`` with empty tables, never as
    fabricated or demo 52-week extremes;
  * a missing value must stay missing, because 0% from the high genuinely means
    "at the high" — the single most significant reading on the page;
  * a transient failure must not be pinned in the cache for the whole TTL.

Everything is stubbed, so these never hit the network or run a real scan.
"""

import json
import os
import subprocess
import sys

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_BACKEND = os.path.join(_ROOT, "nse-ai-terminal", "backend")
for _p in (_ROOT, _BACKEND):
    if _p not in sys.path:
        sys.path.insert(0, _p)

feed = pytest.importorskip(
    "levels52w_feed",
    reason="terminal backend not present in this checkout",
)

_SERVER_PY = os.path.join(_BACKEND, "server.py")
_FEED_PY = os.path.join(_BACKEND, "levels52w_feed.py")
_PAGE_JSX = os.path.join(
    _ROOT, "nse-ai-terminal", "frontend", "src", "pages", "Levels52W.jsx")


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _clear_cache():
    feed._cache.clear()


class _Proc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def _envelope(data, ok=True, error=None):
    return feed._SENTINEL + json.dumps({"ok": ok, "error": error, "data": data})


def _scan_result(**over):
    base = {
        "highs": [], "lows": [],
        "at_pct": 1.0, "near_pct": 3.0,
        "scanned": 10, "eligible": 10, "skipped_short_history": 0,
        "data_timestamp": "2026-09-10", "source": "test", "error": None,
        "session_partial": False, "volume_asof": None, "stale_symbols": 0,
    }
    base.update(over)
    return base


@pytest.fixture(autouse=True)
def _isolate():
    _clear_cache()
    yield
    _clear_cache()


# --------------------------------------------------------------------------- #
# the empty/error contract
# --------------------------------------------------------------------------- #
def test_empty_has_every_key_the_ui_reads():
    """The failure payload must be shaped like a real scan, so the page renders
    a data-health state instead of crashing on a missing key."""
    empty = feed._empty("boom")
    for key in ("highs", "lows", "at_pct", "near_pct", "scanned", "eligible",
                "skipped_short_history", "data_timestamp", "source", "error",
                "session_partial", "volume_asof", "stale_symbols", "counts"):
        assert key in empty, key


def test_empty_reports_the_error_and_no_rows():
    empty = feed._empty("kaboom")
    assert empty["error"] == "kaboom"
    assert empty["highs"] == [] and empty["lows"] == []
    assert empty["counts"] == {"at_high": 0, "near_high": 0, "at_low": 0, "near_low": 0}


def test_empty_does_not_invent_thresholds():
    """at_pct/near_pct label the columns. Defaulting them to 1.0/3.0 on failure
    would state a band the scan never actually applied."""
    empty = feed._empty("x")
    assert empty["at_pct"] is None
    assert empty["near_pct"] is None


def test_empty_counts_are_zero_not_absent():
    assert set(feed._empty("x")["counts"]) == {"at_high", "near_high", "at_low", "near_low"}


# --------------------------------------------------------------------------- #
# failure modes -> honest errors
# --------------------------------------------------------------------------- #
def test_missing_swing_screener_dir_is_reported(monkeypatch):
    monkeypatch.setattr(feed._lb, "SS_DIR", None)
    out = feed.get_levels_52w()
    assert out["error"] and "swing_screener" in out["error"]
    assert out["highs"] == [] and out["lows"] == []


def test_timeout_is_reported_not_swallowed(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")

    def _boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="x", timeout=feed._TIMEOUT)

    monkeypatch.setattr(feed.subprocess, "run", _boom)
    out = feed.get_levels_52w()
    assert "timed out" in out["error"]
    assert out["highs"] == []


def test_no_sentinel_reports_stderr_tail(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    monkeypatch.setattr(feed.subprocess, "run",
                        lambda *a, **k: _Proc(stdout="", stderr="ImportError: no pandas", returncode=1))
    out = feed.get_levels_52w()
    assert "no JSON" in out["error"]
    assert "pandas" in out["error"]


def test_scan_exception_is_propagated_as_error(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    monkeypatch.setattr(feed.subprocess, "run",
                        lambda *a, **k: _Proc(stdout=_envelope(None, ok=False, error="ValueError: bad")))
    out = feed.get_levels_52w()
    assert out["error"] == "ValueError: bad"


def test_unparseable_output_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    monkeypatch.setattr(feed.subprocess, "run",
                        lambda *a, **k: _Proc(stdout=feed._SENTINEL + "{not json"))
    out = feed.get_levels_52w()
    assert "could not parse" in out["error"]


def test_failure_never_returns_rows(monkeypatch, tmp_path):
    """The whole point: a broken feed shows nothing, not something."""
    monkeypatch.setattr(feed._lb, "SS_DIR", None)
    out = feed.get_levels_52w()
    assert out["highs"] == [] and out["lows"] == []
    assert out["scanned"] == 0 and out["eligible"] == 0


# --------------------------------------------------------------------------- #
# caching
# --------------------------------------------------------------------------- #
def test_success_is_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    calls = []

    def _run(*a, **k):
        calls.append(1)
        return _Proc(stdout=_envelope(_scan_result()))

    monkeypatch.setattr(feed.subprocess, "run", _run)
    feed.get_levels_52w()
    feed.get_levels_52w()
    assert len(calls) == 1


def test_force_bypasses_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    calls = []

    def _run(*a, **k):
        calls.append(1)
        return _Proc(stdout=_envelope(_scan_result()))

    monkeypatch.setattr(feed.subprocess, "run", _run)
    feed.get_levels_52w()
    feed.get_levels_52w(force=True)
    assert len(calls) == 2


def test_errors_are_not_cached(monkeypatch, tmp_path):
    """A transient failure (throttle, cold cache) must be retried on the next
    request, not pinned for the full TTL."""
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    state = {"n": 0}

    def _run(*a, **k):
        state["n"] += 1
        if state["n"] == 1:
            return _Proc(stdout="", stderr="transient", returncode=1)
        return _Proc(stdout=_envelope(_scan_result(scanned=99)))

    monkeypatch.setattr(feed.subprocess, "run", _run)
    first = feed.get_levels_52w()
    assert first["error"]
    second = feed.get_levels_52w()
    assert second["error"] is None
    assert second["scanned"] == 99


# --------------------------------------------------------------------------- #
# counts
# --------------------------------------------------------------------------- #
def test_counts_are_derived_from_bands(monkeypatch, tmp_path):
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    data = _scan_result(
        highs=[{"symbol": "A", "band": "AT_HIGH"},
               {"symbol": "B", "band": "NEAR_HIGH"},
               {"symbol": "C", "band": "NEAR_HIGH"}],
        lows=[{"symbol": "D", "band": "AT_LOW"}],
    )
    monkeypatch.setattr(feed.subprocess, "run", lambda *a, **k: _Proc(stdout=_envelope(data)))
    out = feed.get_levels_52w()
    assert out["counts"] == {"at_high": 1, "near_high": 2, "at_low": 1, "near_low": 0}


def test_data_health_fields_survive_the_round_trip(monkeypatch, tmp_path):
    """session_partial / volume_asof / stale_symbols drive the honesty banner.
    If they were dropped, the page would silently present an open session's
    volume as a completed one's."""
    monkeypatch.setattr(feed._lb, "SS_DIR", tmp_path)
    monkeypatch.setattr(feed._lb, "_resolve_python", lambda d: "python3")
    data = _scan_result(session_partial=True, volume_asof="2026-09-09",
                        stale_symbols=7, skipped_short_history=3)
    monkeypatch.setattr(feed.subprocess, "run", lambda *a, **k: _Proc(stdout=_envelope(data)))
    out = feed.get_levels_52w()
    assert out["session_partial"] is True
    assert out["volume_asof"] == "2026-09-09"
    assert out["stale_symbols"] == 7
    assert out["skipped_short_history"] == 3


# --------------------------------------------------------------------------- #
# the _plain coercion inside the subprocess script
# --------------------------------------------------------------------------- #
def _plain_fn():
    """Execute just the _plain definition out of the embedded script."""
    ns = {"json": json}
    body = feed._SCAN_SCRIPT.split("def _plain", 1)[1]
    body = "def _plain" + body.split("\nsys.stdout.write", 1)[0]
    exec(body, ns)
    return ns["_plain"]


def test_plain_passes_through_json_natives():
    plain = _plain_fn()
    for v in (None, True, 3, 4.5, "x"):
        assert plain(v) == v


def test_plain_keeps_zero_as_zero():
    """0.0% from the high means AT the high. Coercing it to None would turn the
    strongest reading on the page into an em dash."""
    plain = _plain_fn()
    assert plain(0.0) == 0.0
    assert plain(0) == 0
    assert plain({"pct_from_high": 0.0})["pct_from_high"] == 0.0


def test_plain_unwraps_numpy_like_scalars():
    plain = _plain_fn()

    class _Np:
        def item(self):
            return 1.5

    assert plain(_Np()) == 1.5


def test_plain_unwraps_timestamps():
    plain = _plain_fn()

    class _Ts:
        def isoformat(self):
            return "2026-09-10"

    assert plain(_Ts()) == "2026-09-10"


def test_plain_recurses_into_containers():
    plain = _plain_fn()

    class _Np:
        def item(self):
            return 2

    assert plain({"a": [_Np(), 1]}) == {"a": [2, 1]}


def test_plain_returns_none_for_unrepresentable():
    plain = _plain_fn()

    class _Weird:
        pass

    assert plain(_Weird()) is None


# --------------------------------------------------------------------------- #
# wiring / source guards
# --------------------------------------------------------------------------- #
def _route_body(name: str) -> str:
    """The source of exactly one route handler, up to the next decorator, so a
    slice can't bleed into a neighbouring route and read its fallbacks."""
    src = open(_SERVER_PY).read()
    seg = src.split('@api_router.get("%s")' % name, 1)[1]
    return seg.split("@api_router.", 1)[0]


def test_route_is_registered():
    src = open(_SERVER_PY).read()
    assert '@api_router.get("/levels-52w")' in src
    assert "levels52w_feed.get_levels_52w" in src


def test_route_runs_off_the_event_loop():
    """A ~3s scan called straight from an async handler would block every other
    request, which is exactly the failure _live_or was written to avoid."""
    assert "asyncio.to_thread" in _route_body("/levels-52w")


def test_no_demo_fallback_is_wired():
    """Radar/Intel fall back to demo_data when live is down. 52-week extremes
    must not: a fabricated AT_HIGH is indistinguishable from a real one.

    Matches on invocation, not mention, so an explanatory comment naming
    _live_or does not trip the guard."""
    seg = _route_body("/levels-52w")
    assert "dd." not in seg
    assert "_live_or(" not in seg


def test_feed_never_imports_demo_data():
    src = open(_FEED_PY).read()
    assert "demo_data" not in src


def test_feed_reuses_live_bridge_path_resolution():
    """One source of truth for locating swing_screener; a second copy would
    drift and silently resolve to a different tree."""
    src = open(_FEED_PY).read()
    assert "import live_bridge" in src
    assert "_lb.SS_DIR" in src
    assert "_lb._resolve_python" in src


@pytest.mark.skipif(not os.path.exists(_PAGE_JSX), reason="frontend not present")
def test_page_renders_the_partial_session_warning():
    src = open(_PAGE_JSX).read()
    assert "session_partial" in src
    assert "volume_asof" in src
    assert "stale_symbols" in src


@pytest.mark.skipif(not os.path.exists(_PAGE_JSX), reason="frontend not present")
def test_page_distinguishes_scan_error_from_empty_result():
    """'no rows because the scan broke' and 'no rows because nothing qualified'
    look identical unless the page says which."""
    src = open(_PAGE_JSX).read()
    assert "data.error" in src
    assert "empty-because-nothing-qualified" in src
