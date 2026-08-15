"""
perf_benchmark.py — batch inference performance for Kronos (research-only).

Answers "what does it cost to run Kronos across the universe?" so we never wire it into
fast interactive screening blind. Measures wall time, seconds/symbol, and peak RSS for
50/100/200 symbols, plus cold vs warm data-cache load time.

To reach symbol counts beyond the cached universe, windows are cycled/duplicated — this
measures pure inference scaling honestly (the model does identical work per series).
"""

import argparse
import os
import platform
import resource
import sys
import time
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_THIS_DIR)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import data_cache


def _peak_ram_mb() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    if platform.system() == "Darwin":
        return ru / 1e6
    return ru / 1e3


def _build_windows(data: Dict[str, pd.DataFrame], lookback: int, count: int):
    """Return an ordered dict of `count` PIT windows, cycling symbols if needed."""
    usable = [(s, df) for s, df in data.items() if len(df) >= lookback]
    if not usable:
        return {}
    windows = {}
    i = 0
    while len(windows) < count and usable:
        s, df = usable[i % len(usable)]
        key = s if s not in windows else "%s#%d" % (s, i)
        windows[key] = df.iloc[-lookback:]
        i += 1
        if i > count * 3:
            break
    return windows


def run(
    counts: Sequence[int] = (50, 100, 200),
    index: str = "100",
    start: str = "2022-01-01",
    end: Optional[str] = None,
    lookback: int = 400,
    n_samples: int = 10,
    horizons: Sequence[int] = (1, 5, 20),
    chunk_size: int = 64,
    verbose: bool = True,
) -> Dict:
    import kronos_forecast as KF

    # Cache behaviour: cold (force refetch) vs warm (disk cache).
    t = time.time()
    data, _bench = data_cache.load_universe(index=index, start=start, end=end, refresh=True)
    cold_s = time.time() - t
    t = time.time()
    data, _bench = data_cache.load_universe(index=index, start=start, end=end, refresh=False)
    warm_s = time.time() - t

    dev = KF.device()
    rows: List[Dict] = []
    for c in counts:
        windows = _build_windows(data, lookback, c)
        if not windows:
            continue
        t = time.time()
        KF.forecast_windows(windows, horizons=horizons, lookback=lookback,
                            n_samples=n_samples, chunk_size=chunk_size)
        wall = time.time() - t
        row = {
            "symbols": len(windows), "wall_s": wall,
            "sec_per_symbol": wall / max(1, len(windows)),
            "series_per_sec": (len(windows) * n_samples) / max(1e-9, wall),
            "peak_ram_mb": _peak_ram_mb(), "device": dev, "n_samples": n_samples,
        }
        rows.append(row)
        if verbose:
            print("[perf] %3d symbols | %6.1fs | %.2fs/sym | %.1f series/s | peak %.0f MB (%s)"
                  % (row["symbols"], row["wall_s"], row["sec_per_symbol"],
                     row["series_per_sec"], row["peak_ram_mb"], dev), flush=True)

    return {"rows": rows, "cache": {"cold_s": cold_s, "warm_s": warm_s},
            "config": {"index": index, "lookback": lookback, "n_samples": n_samples,
                       "horizons": list(horizons), "device": dev}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Kronos batch performance benchmark")
    ap.add_argument("--counts", type=int, nargs="+", default=[50, 100, 200])
    ap.add_argument("--index", default="100", choices=["50", "100"])
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--lookback", type=int, default=400)
    ap.add_argument("--n-samples", type=int, default=10)
    ap.add_argument("--chunk-size", type=int, default=64)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    if a.quick:
        a.counts = [5, 10]
        a.n_samples = min(a.n_samples, 4)

    res = run(counts=a.counts, index=a.index, start=a.start, lookback=a.lookback,
              n_samples=a.n_samples, chunk_size=a.chunk_size)
    print("\nCache: cold=%.1fs warm=%.1fs" % (res["cache"]["cold_s"], res["cache"]["warm_s"]))
    out = os.path.join(_THIS_DIR, "_out", "kronos_perf.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    pd.DataFrame(res["rows"]).to_csv(out, index=False)
    print("Wrote %s" % out)
