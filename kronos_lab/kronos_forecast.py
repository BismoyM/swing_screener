"""
kronos_forecast.py — research-only wrapper around the Kronos foundation model.

RESEARCH SANDBOX. This module is intentionally isolated under kronos_lab/ and is
NEVER imported by any live swing_screener module (decision_engine, config.CRITERIA,
Multibagger Radar, dashboard, etc. all remain untouched). Its only job is to turn an
OHLCV window into a forward-looking price-path forecast so we can *backtest* whether
Kronos adds selection value — before it is ever allowed near live scoring.

Data contract
-------------
Input is a pandas DataFrame in the swing_screener OHLCV format returned by
``fetch.get_ohlcv`` — columns ``Open/High/Low/Close/Volume`` (case-insensitive),
indexed by a DatetimeIndex. Kronos internally consumes lowercase
``open/high/low/close/volume/amount``; we adapt transparently.

Why we draw independent sample paths
------------------------------------
``KronosPredictor.predict`` averages ``sample_count`` paths internally
(``auto_regressive_inference`` does ``np.mean(preds, axis=1)``), so it only returns a
single mean path. To get a genuine probability ("X/10 sampled paths bullish") for the
calibration study, we draw N *independent* stochastic paths via
``predict_batch([window]*N, sample_count=1)`` and summarise the distribution ourselves.

Environment
-----------
Runs in the Kronos virtualenv (torch + MPS). The Kronos repo is located via the
``KRONOS_HOME`` env var (default: sibling ``../Kronos`` of this repo). Weights default
to ``$KRONOS_HOME/weights/{tokenizer-2k,kronos-mini}`` and may be overridden with
``KRONOS_TOKENIZER`` / ``KRONOS_MODEL``.
"""

import os
import sys
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

# ── Locate the Kronos repo and import its model package ───────────────────────

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_THIS_DIR)


def _kronos_home() -> str:
    env = os.environ.get("KRONOS_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.abspath(os.path.join(_REPO_ROOT, "..", "Kronos"))


KRONOS_HOME = _kronos_home()
if KRONOS_HOME not in sys.path:
    sys.path.insert(0, KRONOS_HOME)

TOKENIZER_PATH = os.environ.get(
    "KRONOS_TOKENIZER", os.path.join(KRONOS_HOME, "weights", "tokenizer-2k")
)
MODEL_PATH = os.environ.get(
    "KRONOS_MODEL", os.path.join(KRONOS_HOME, "weights", "kronos-mini")
)

# Default sampling knobs mirror the owner's existing nse_next_day_predict.py so the
# backtest reflects how Kronos would actually be run.
DEFAULT_LOOKBACK = 400
DEFAULT_T = 0.8
DEFAULT_TOP_P = 0.9
DEFAULT_SAMPLES = 10
DEFAULT_HORIZONS = (1, 3, 5, 10, 20)

_PRICE_COLS = ["open", "high", "low", "close"]
_ALL_COLS = _PRICE_COLS + ["volume", "amount"]


# ── Lazy singleton predictor ──────────────────────────────────────────────────

_PREDICTOR = None
_DEVICE = None


def get_predictor(max_context: int = DEFAULT_LOOKBACK):
    """Load (once) and return a KronosPredictor. Heavy: imports torch + weights."""
    global _PREDICTOR, _DEVICE
    if _PREDICTOR is not None:
        return _PREDICTOR
    from model import Kronos, KronosTokenizer, KronosPredictor  # noqa: E402

    tokenizer = KronosTokenizer.from_pretrained(TOKENIZER_PATH)
    model = Kronos.from_pretrained(MODEL_PATH)
    predictor = KronosPredictor(model, tokenizer, max_context=max_context)
    _PREDICTOR = predictor
    _DEVICE = getattr(predictor, "device", "cpu")
    return _PREDICTOR


def device() -> str:
    get_predictor()
    return str(_DEVICE)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _normalise_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Return a lowercase open/high/low/close/volume/amount frame, DatetimeIndex kept."""
    rename = {}
    for c in df.columns:
        lc = str(c).lower()
        if lc in ("open", "high", "low", "close", "volume", "amount"):
            rename[c] = lc
    out = df.rename(columns=rename).copy()
    missing = [c for c in _PRICE_COLS if c not in out.columns]
    if missing:
        raise ValueError("OHLCV frame missing required columns: %s" % missing)
    if "volume" not in out.columns:
        out["volume"] = 0.0
    if "amount" not in out.columns:
        out["amount"] = out["volume"] * out[_PRICE_COLS].mean(axis=1)
    out = out[_ALL_COLS].astype(float)
    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index)
    return out


def next_business_days(after: pd.Timestamp, n: int) -> pd.DatetimeIndex:
    """n future business days (Mon-Fri) strictly after `after`.

    Holidays are ignored: Kronos only uses weekday/day/month as calendar features, so an
    exact NSE holiday calendar is immaterial to the forecast.
    """
    start = pd.Timestamp(after) + pd.tseries.offsets.BDay(1)
    return pd.bdate_range(start=start, periods=n)


def make_window(df: pd.DataFrame, end_idx: int, lookback: int) -> Optional[pd.DataFrame]:
    """Slice a strictly point-in-time lookback window ending at bar `end_idx` (inclusive).

    Returns None if there is insufficient history. Uses only bars <= end_idx, so there is
    no look-ahead leakage.
    """
    if end_idx + 1 < lookback:
        return None
    win = df.iloc[end_idx + 1 - lookback: end_idx + 1]
    if len(win) != lookback:
        return None
    return win


# ── Core distribution summariser ──────────────────────────────────────────────

def _summarise_paths(
    last_close: float,
    paths: np.ndarray,
    horizons: Sequence[int],
) -> Dict:
    """Summarise an (n_samples, pred_len, 6) array of sample paths.

    Column order is open, high, low, close, volume, amount.
    Returns per-horizon prob_up / vote / expected move / predicted range, etc.
    """
    n_samples = paths.shape[0]
    close = paths[:, :, 3]  # (n, pred_len)
    high = paths[:, :, 1]
    low = paths[:, :, 2]

    by_h: Dict[int, Dict] = {}
    for h in horizons:
        step = h - 1
        c_h = close[:, step]
        moves = (c_h / last_close - 1.0) * 100.0
        # cumulative favourable / adverse excursion predicted over [1..h]
        run_high = np.max(high[:, :h], axis=1)
        run_low = np.min(low[:, :h], axis=1)
        votes = int(np.sum(c_h > last_close))
        by_h[h] = {
            "prob_up": float(votes) / n_samples,
            "votes": votes,
            "n_samples": n_samples,
            "exp_move_pct": float(np.mean(moves)),
            "median_move_pct": float(np.median(moves)),
            "move_std_pct": float(np.std(moves)),
            "pred_close": float(np.mean(c_h)),
            "pred_high": float(np.mean(run_high)),
            "pred_low": float(np.mean(run_low)),
            "exp_mfe_pct": float(np.mean((run_high / last_close - 1.0) * 100.0)),
            "exp_mae_pct": float(np.mean((run_low / last_close - 1.0) * 100.0)),
        }
    return {"last_close": float(last_close), "n_samples": n_samples, "by_h": by_h}


def _paths_from_pred_list(pred_list: List[pd.DataFrame]) -> np.ndarray:
    arr = np.stack([p[_ALL_COLS].values.astype(np.float32) for p in pred_list], axis=0)
    return arr  # (n_samples, pred_len, 6)


# ── Public forecast API ───────────────────────────────────────────────────────

def forecast(
    df: pd.DataFrame,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    lookback: int = DEFAULT_LOOKBACK,
    n_samples: int = DEFAULT_SAMPLES,
    T: float = DEFAULT_T,
    top_p: float = DEFAULT_TOP_P,
) -> Dict:
    """Forecast a single OHLCV frame. Uses the tail `lookback` bars as context.

    Returns {last_close, n_samples, by_h: {h: {...}}}.
    """
    win = _normalise_ohlcv(df).iloc[-lookback:]
    if len(win) < lookback:
        raise ValueError("Need at least %d bars, got %d" % (lookback, len(win)))
    pred_len = int(max(horizons))
    predictor = get_predictor(max_context=lookback)

    x_ts = win.index.to_series().reset_index(drop=True)
    y_ts = pd.Series(next_business_days(win.index[-1], pred_len))
    x_df = win.reset_index(drop=True)

    df_list = [x_df] * n_samples
    xs = [x_ts] * n_samples
    ys = [y_ts] * n_samples
    preds = predictor.predict_batch(
        df_list=df_list, x_timestamp_list=xs, y_timestamp_list=ys,
        pred_len=pred_len, T=T, top_p=top_p, sample_count=1, verbose=False,
    )
    paths = _paths_from_pred_list(preds)
    return _summarise_paths(float(win["close"].iloc[-1]), paths, horizons)


def forecast_windows(
    windows: "Dict[str, pd.DataFrame]",
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    lookback: int = DEFAULT_LOOKBACK,
    n_samples: int = DEFAULT_SAMPLES,
    T: float = DEFAULT_T,
    top_p: float = DEFAULT_TOP_P,
    chunk_size: int = 64,
) -> "Dict[str, Dict]":
    """Batch-forecast a cross-section of symbols for one formation date.

    `windows` maps symbol -> an *already point-in-time-sliced* OHLCV frame of exactly
    `lookback` rows. Each symbol is expanded into `n_samples` independent series and all
    are run through ``predict_batch`` in memory-bounded chunks (MPS-friendly). Results are
    regrouped per symbol.
    """
    pred_len = int(max(horizons))
    predictor = get_predictor(max_context=lookback)

    flat_df: List[pd.DataFrame] = []
    flat_x: List[pd.Series] = []
    flat_y: List[pd.Series] = []
    owners: List[str] = []
    last_closes: Dict[str, float] = {}

    for sym, raw in windows.items():
        win = _normalise_ohlcv(raw)
        if len(win) != lookback:
            continue
        x_ts = win.index.to_series().reset_index(drop=True)
        y_ts = pd.Series(next_business_days(win.index[-1], pred_len))
        x_df = win.reset_index(drop=True)
        last_closes[sym] = float(win["close"].iloc[-1])
        for _ in range(n_samples):
            flat_df.append(x_df)
            flat_x.append(x_ts)
            flat_y.append(y_ts)
            owners.append(sym)

    if not flat_df:
        return {}

    all_preds: List[pd.DataFrame] = []
    for i in range(0, len(flat_df), chunk_size):
        j = i + chunk_size
        chunk = predictor.predict_batch(
            df_list=flat_df[i:j], x_timestamp_list=flat_x[i:j],
            y_timestamp_list=flat_y[i:j], pred_len=pred_len,
            T=T, top_p=top_p, sample_count=1, verbose=False,
        )
        all_preds.extend(chunk)

    # Regroup contiguous n_samples blocks per symbol (owners preserves order).
    out: Dict[str, Dict] = {}
    idx = 0
    per_symbol_preds: Dict[str, List[pd.DataFrame]] = {}
    for owner in owners:
        per_symbol_preds.setdefault(owner, []).append(all_preds[idx])
        idx += 1
    for sym, preds in per_symbol_preds.items():
        paths = _paths_from_pred_list(preds)
        out[sym] = _summarise_paths(last_closes[sym], paths, horizons)
    return out


if __name__ == "__main__":
    # Tiny self-test: synthetic random-walk OHLCV, single-symbol forecast.
    rng = np.random.default_rng(0)
    n = DEFAULT_LOOKBACK
    price = 100 + np.cumsum(rng.normal(0, 1, n))
    idx = pd.bdate_range("2020-01-01", periods=n)
    demo = pd.DataFrame({
        "Open": price, "High": price + 1, "Low": price - 1,
        "Close": price, "Volume": rng.integers(1e5, 1e6, n),
    }, index=idx)
    print("device:", device())
    res = forecast(demo, n_samples=4)
    print("last_close=%.2f" % res["last_close"])
    for h, d in res["by_h"].items():
        print("  h=%2d prob_up=%.2f votes=%d/%d exp_move=%+.2f%%"
              % (h, d["prob_up"], d["votes"], d["n_samples"], d["exp_move_pct"]))
