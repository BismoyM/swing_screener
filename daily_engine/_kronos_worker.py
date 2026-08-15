"""
daily_engine._kronos_worker — executed INSIDE the Kronos venv (torch) as a subprocess.

Reads a JSON payload of OHLCV frames, runs ``kronos_lab.kronos_forecast.forecast_windows``
and writes the per-symbol forecast summary back as JSON. It deliberately imports ONLY
json / sys / pandas / kronos_lab so it stays runnable in the minimal Kronos environment
(no Angel / config / market_data dependencies).

Invocation (from daily_engine.kronos_confirm):
    <kronos_venv_python> _kronos_worker.py <in.json> <out.json> <lookback> <n_samples> <h1,h2,..>

Payload (in.json):   {symbol: {"index": [iso...], "open": [...], "high": [...],
                               "low": [...], "close": [...], "volume": [...]}}
Result  (out.json):  {symbol: {"last_close": float, "n_samples": int,
                               "by_h": {"5": {...}, "10": {...}, ...}}}
                     or {"__error__": "message"} on a fatal forecasting failure.
"""
import json
import sys


def _to_jsonable(results):
    out = {}
    for sym, res in results.items():
        if sym == "__error__":
            out[sym] = res
            continue
        by_h = res.get("by_h", {})
        out[sym] = {
            "last_close": res.get("last_close"),
            "n_samples": res.get("n_samples"),
            "by_h": dict((str(h), v) for h, v in by_h.items()),
        }
    return out


def main():
    if len(sys.argv) < 6:
        sys.stderr.write("usage: _kronos_worker.py in.json out.json lookback n_samples horizons\n")
        return 2
    in_path, out_path = sys.argv[1], sys.argv[2]
    lookback = int(sys.argv[3])
    n_samples = int(sys.argv[4])
    horizons = tuple(int(x) for x in sys.argv[5].split(",") if x.strip())

    import pandas as pd

    with open(in_path) as fh:
        payload = json.load(fh)

    windows = {}
    for sym, rec in payload.items():
        try:
            idx = pd.to_datetime(rec["index"])
            n = len(rec["close"])
            df = pd.DataFrame(
                {
                    "open": rec["open"],
                    "high": rec["high"],
                    "low": rec["low"],
                    "close": rec["close"],
                    "volume": rec.get("volume", [0.0] * n),
                },
                index=idx,
            )
            if len(df) >= lookback:
                windows[sym] = df.iloc[-lookback:]
        except Exception:
            continue

    results = {}
    if windows:
        try:
            from kronos_lab.kronos_forecast import forecast_windows

            results = forecast_windows(
                windows, horizons=horizons, lookback=lookback, n_samples=n_samples
            )
        except Exception as exc:  # fatal — surface to parent, which degrades gracefully
            results = {"__error__": "%s: %s" % (type(exc).__name__, exc)}

    with open(out_path, "w") as fh:
        json.dump(_to_jsonable(results), fh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
