"""
daily_engine.kronos_confirm — fail-safe bridge to the Kronos (torch) model.

Kronos runs in a SEPARATE virtualenv (torch/MPS) so we invoke it as a subprocess and
exchange JSON. This module runs in the swing_screener venv and turns raw forecasts into
a categorical confirmation state — FAVORABLE / NEUTRAL / UNFAVORABLE — never a blended
numeric score.

Hard requirement: Kronos failure (missing venv, import error, timeout, crash) MUST NOT
break the pipeline. Any failure ⇒ every symbol gets ``unavailable_state()`` and the
caller continues.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from typing import Dict, Optional

import pandas as pd

from daily_engine import settings

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_WORKER = os.path.join(_REPO_ROOT, "daily_engine", "_kronos_worker.py")

# Kronos venv + home are configurable via env; defaults match the local install.
_DEFAULT_KRONOS_HOME = os.path.join(os.path.dirname(_REPO_ROOT), "Kronos")
KRONOS_HOME = os.environ.get("KRONOS_HOME", _DEFAULT_KRONOS_HOME)
KRONOS_VENV_PYTHON = os.environ.get(
    "KRONOS_VENV_PYTHON", os.path.join(KRONOS_HOME, ".venv", "bin", "python")
)

# Confirmation states
FAVORABLE = "FAVORABLE"
NEUTRAL = "NEUTRAL"
UNFAVORABLE = "UNFAVORABLE"
UNAVAILABLE = "unavailable"


def unavailable_state() -> Dict:
    """Canonical 'Kronos said nothing' record — safe default that blocks nothing."""
    return {
        "state": UNAVAILABLE,
        "score": None,
        "by_h": {},
        "favorable_horizons": 0,
        "contradictory": False,
        "reason": "kronos_unavailable",
    }


def is_available() -> bool:
    """True if the Kronos venv python and worker script are present."""
    return os.path.exists(KRONOS_VENV_PYTHON) and os.path.exists(_WORKER)


def _frame_to_record(df: pd.DataFrame) -> Optional[Dict]:
    """Serialise an OHLCV frame to JSON-friendly lists (index + o/h/l/c/v)."""
    try:
        if "date" in df.columns:
            idx = pd.to_datetime(df["date"])
        else:
            idx = pd.to_datetime(df.index)
        cols = {c.lower(): c for c in df.columns}

        def col(name):
            src = cols.get(name)
            return [float(x) for x in df[src].tolist()] if src is not None else None

        close = col("close")
        if close is None:
            return None
        vol = col("volume")
        return {
            "index": [d.isoformat() for d in idx],
            "open": col("open") or close,
            "high": col("high") or close,
            "low": col("low") or close,
            "close": close,
            "volume": vol if vol is not None else [0.0] * len(close),
        }
    except Exception:
        return None


def run_forecasts(
    frames: Dict[str, pd.DataFrame],
    horizons=None,
    lookback: int = None,
    n_samples: int = None,
    timeout: int = None,
) -> Dict[str, Dict]:
    """
    Forecast a batch of symbols via the Kronos subprocess.

    Returns {symbol: raw_forecast_dict}. On ANY failure returns ``{}`` (never raises) —
    the caller then treats every symbol as ``unavailable``.
    """
    horizons = horizons or settings.KRONOS_HORIZONS
    lookback = lookback or settings.KRONOS_LOOKBACK
    n_samples = n_samples or settings.KRONOS_SAMPLES
    timeout = timeout or settings.KRONOS_TIMEOUT_S

    if not frames or not is_available():
        return {}

    payload = {}
    for sym, df in frames.items():
        if df is None or len(df) < lookback:
            continue
        rec = _frame_to_record(df.iloc[-lookback:])
        if rec is not None:
            payload[sym] = rec
    if not payload:
        return {}

    env = dict(os.environ)
    env["KRONOS_HOME"] = KRONOS_HOME
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = _REPO_ROOT + (os.pathsep + existing_pp if existing_pp else "")

    in_fd, in_path = tempfile.mkstemp(suffix="_kin.json", prefix="kronos_")
    out_fd, out_path = tempfile.mkstemp(suffix="_kout.json", prefix="kronos_")
    os.close(in_fd)
    os.close(out_fd)
    try:
        with open(in_path, "w") as fh:
            json.dump(payload, fh)
        cmd = [
            KRONOS_VENV_PYTHON,
            _WORKER,
            in_path,
            out_path,
            str(lookback),
            str(n_samples),
            ",".join(str(h) for h in horizons),
        ]
        proc = subprocess.run(
            cmd, env=env, cwd=_REPO_ROOT, timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if proc.returncode != 0:
            sys.stderr.write(
                "[kronos_confirm] worker exit %s: %s\n"
                % (proc.returncode, proc.stderr.decode("utf-8", "replace")[-500:])
            )
            return {}
        with open(out_path) as fh:
            results = json.load(fh)
        if "__error__" in results:
            sys.stderr.write("[kronos_confirm] worker error: %s\n" % results["__error__"])
            return {}
        return results
    except subprocess.TimeoutExpired:
        sys.stderr.write("[kronos_confirm] timeout after %ss\n" % timeout)
        return {}
    except Exception as exc:
        sys.stderr.write("[kronos_confirm] bridge failure: %s\n" % exc)
        return {}
    finally:
        for p in (in_path, out_path):
            try:
                os.remove(p)
            except OSError:
                pass


def to_state(raw: Optional[Dict], horizons=None) -> Dict:
    """
    Translate one raw Kronos forecast into a categorical confirmation record.

    Categorical (no blended score): a horizon 'leans up' if prob_up >= FAVORABLE_MIN,
    'leans down' if prob_up <= UNFAVORABLE_MAX.
        FAVORABLE   — >= 2 of the 3 horizons lean up
        UNFAVORABLE — >= 2 of the 3 horizons lean down
        NEUTRAL     — otherwise
    ``contradictory`` = strongly bearish path (used only to *deny/weaken* entry, never
    to create one).
    """
    horizons = horizons or settings.KRONOS_HORIZONS
    if not raw or "by_h" not in raw or not raw["by_h"]:
        return unavailable_state()

    by_h_in = raw["by_h"]
    by_h = {}
    up = down = 0
    for h in horizons:
        cell = by_h_in.get(str(h)) or by_h_in.get(h)
        if not cell:
            continue
        prob = float(cell.get("prob_up", 0.0))
        by_h[h] = {
            "prob_up": round(prob, 3),
            "exp_move_pct": round(float(cell.get("exp_move_pct", 0.0)), 2),
            "pred_high": cell.get("pred_high"),
            "pred_low": cell.get("pred_low"),
            "move_std_pct": round(float(cell.get("move_std_pct", 0.0)), 2),
        }
        if prob >= settings.KRONOS_FAVORABLE_MIN:
            up += 1
        elif prob <= settings.KRONOS_UNFAVORABLE_MAX:
            down += 1

    if not by_h:
        return unavailable_state()

    if up >= 2:
        state = FAVORABLE
    elif down >= 2:
        state = UNFAVORABLE
    else:
        state = NEUTRAL

    probs = [c["prob_up"] for c in by_h.values()]
    contradictory = (down >= 2) and (min(probs) <= 0.3)
    # A compact 0..1 confidence-of-up (telemetry only, NOT a decision score).
    score = round(sum(probs) / len(probs), 3)

    return {
        "state": state,
        "score": score,
        "by_h": by_h,
        "favorable_horizons": up,
        "contradictory": contradictory,
        "reason": None,
    }


def confirm_batch(frames: Dict[str, pd.DataFrame], horizons=None) -> Dict[str, Dict]:
    """
    High-level: forecast a batch and return {symbol: confirmation_state_dict}.

    Symbols that Kronos could not score (or all symbols, if Kronos is unavailable)
    map to ``unavailable_state()``. Never raises.
    """
    horizons = horizons or settings.KRONOS_HORIZONS
    raw = run_forecasts(frames, horizons=horizons)
    out = {}
    for sym in frames:
        out[sym] = to_state(raw.get(sym), horizons=horizons)
    return out
