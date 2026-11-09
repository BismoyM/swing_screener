"""live_bridge._cached: stale-while-revalidate is opt-in, bounded, and respects clear_cache (2026-11-10 review
fixes #6/#9); _source_constant reads engine capitals.  ai_assisted: true"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nse-ai-terminal", "backend"))
import live_bridge as lb  # noqa: E402


def setup_function(_):
    lb.clear_cache()


def _expire(key):
    t, v = lb._cache[key]
    lb._cache[key] = (t - 10_000, v)


def test_default_keys_block_for_a_fresh_value_after_expiry():
    n = {"calls": 0}

    def prod():
        n["calls"] += 1
        return n["calls"]
    assert lb._cached("ltp::X", prod, ttl=60) == 1
    _expire("ltp::X")
    assert lb._cached("ltp::X", prod, ttl=60) == 2          # fresh, not the stale 1


def test_swr_key_serves_stale_and_refreshes_in_background():
    gate = threading.Event()
    n = {"calls": 0}

    def prod():
        n["calls"] += 1
        if n["calls"] > 1:
            gate.wait(2)
        return n["calls"]
    assert lb._cached("_raw", prod, swr=True) == 1
    _expire("_raw")
    assert lb._cached("_raw", prod, swr=True) == 1          # stale served immediately
    gate.set()
    for _ in range(50):
        if lb._cache["_raw"][1] == 2:
            break
        time.sleep(0.02)
    assert lb._cache["_raw"][1] == 2


def test_background_refreshes_are_bounded():
    release = threading.Event()
    started = []

    def slow(k):
        def p():
            started.append(k)
            release.wait(2)
            return k
        return p
    for k in ("a", "b", "c", "d"):
        lb._cache[k] = (time.time() - 10_000, "old")
    for k in ("a", "b", "c", "d"):
        assert lb._cached(k, slow(k), ttl=1, swr=True) == "old"
    time.sleep(0.1)
    assert len(started) == 2                                  # BoundedSemaphore(2)
    release.set()


def test_clear_cache_drops_in_flight_refresh_results():
    go = threading.Event()

    def prod():
        go.wait(2)
        return "from-before-clear"
    lb._cache["k"] = (time.time() - 10_000, "old")
    assert lb._cached("k", prod, ttl=1, swr=True) == "old"
    lb.clear_cache()
    go.set()
    time.sleep(0.2)
    assert "k" not in lb._cache


def test_source_constant_reads_engine_capitals():
    assert lb._source_constant("vrp_lab/vrp_paper.py", "CONDOR_CAPITAL") == 200000.0
    assert lb._source_constant("index_dip/index_dip_paper.py", "CAPITAL") == 200000.0
    assert lb._source_constant("index_dip/index_dip_paper.py", "NOPE_NOT_THERE") is None
