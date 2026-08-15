"""
backtest.py — point-in-time rolling forward-return backtest for Kronos.

RESEARCH ONLY. Proves (or disproves) whether Kronos adds *selection* value on top of the
existing technical screener, before it is ever allowed near live scoring. Nothing here
imports or mutates decision_engine, config.CRITERIA, the Multibagger Radar, or strategy
weights.

Design (no look-ahead)
----------------------
For each formation date t and symbol s:
  * Context fed to Kronos / Arm A uses ONLY bars with date <= t (a fixed `lookback`
    window). Future bars are used solely to *label* outcomes.
  * Kronos draws `n_samples` independent paths of length max(horizons); we read
    prob_up / votes / expected move at each horizon.
  * Arm A = the genuine technical score at t (technical_arm, a verbatim replica).
  * Outcomes: for horizon h, actual_ret = close[t+h]/close[t]-1; MFE/MAE from the
    realised high/low over (t, t+h].

Arms
----
  A  Existing technical screener          selected := tech_score >= TECH_MIN_SCORE
  B  Kronos alone                         selected := prob_up >= PROB_UP_MIN
  C  Technical + Kronos confirmation      selected := A_selected AND B_bullish

Validation
----------
Formation dates are split time-ordered into in-sample (early) and a genuinely unseen
validation tail. Thresholds are fixed a-priori and never tuned on the validation period.
The headline verdict is computed on the validation split only.
"""

import argparse
import os
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_THIS_DIR)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import data_cache
import metrics as M
import technical_arm
from technical_arm import TECH_MIN_SCORE

PROB_UP_MIN = 0.5  # a-priori; not tuned
HORIZONS = (1, 3, 5, 10, 20)


# ── Core rolling computation ──────────────────────────────────────────────────

def _formation_dates(bench: pd.DataFrame, ref_index: pd.DatetimeIndex,
                     lookback: int, max_h: int, step: int) -> List[pd.Timestamp]:
    """Trading dates usable as formation dates given lookback + horizon requirements."""
    cal = ref_index
    if bench is not None and not bench.empty:
        cal = bench.index
    cal = pd.DatetimeIndex(sorted(set(cal)))
    lo, hi = lookback, len(cal) - max_h - 1
    if hi <= lo:
        return []
    picks = list(range(lo, hi, step))
    return [cal[i] for i in picks]


def run(
    index: str = "100",
    start: str = "2021-01-01",
    end: Optional[str] = None,
    lookback: int = 400,
    horizons: Sequence[int] = HORIZONS,
    n_samples: int = 10,
    step: int = 15,
    max_symbols: Optional[int] = 25,
    val_frac: float = 0.35,
    T: float = 0.8,
    top_p: float = 0.9,
    chunk_size: int = 64,
    refresh: bool = False,
    use_fetch: bool = False,
    progress_csv: Optional[str] = None,
    verbose: bool = True,
) -> Dict:
    """Execute the rolling backtest; return {obs, benchmark, regimes, config}."""
    import kronos_forecast as KF  # lazy: pulls torch

    if end is None:
        end = datetime.today().strftime("%Y-%m-%d")
    max_h = int(max(horizons))

    data, bench = data_cache.load_universe(
        index=index, start=start, end=end, refresh=refresh, use_fetch=use_fetch)
    if max_symbols is not None:
        syms = sorted(data.keys())[:max_symbols]
        data = {s: data[s] for s in syms}
    regimes = data_cache.regime_series(bench)

    # union calendar for formation dates
    ref = bench.index if (bench is not None and not bench.empty) else \
        next(iter(data.values())).index
    fdates = _formation_dates(bench, ref, lookback, max_h, step)
    if verbose:
        print("[kronos-bt] %d symbols | %d formation dates | lookback=%d | "
              "horizons=%s | n_samples=%d | device=%s"
              % (len(data), len(fdates), lookback, list(horizons), n_samples, KF.device()),
              flush=True)

    rows: List[Dict] = []
    n_val = int(round(len(fdates) * val_frac))
    val_start_i = len(fdates) - n_val

    t0 = time.time()
    for di, fdate in enumerate(fdates):
        split = "val" if di >= val_start_i else "is"
        reg = data_cache.regime_asof(regimes, fdate)

        # Build aligned PIT windows for this date.
        windows: Dict[str, pd.DataFrame] = {}
        future: Dict[str, pd.DataFrame] = {}
        entries: Dict[str, float] = {}
        for sym, df in data.items():
            try:
                pos = df.index.get_loc(fdate)
            except KeyError:
                continue
            if isinstance(pos, slice) or not isinstance(pos, (int, np.integer)):
                continue
            if pos < lookback or pos + max_h >= len(df):
                continue
            win = df.iloc[pos + 1 - lookback: pos + 1]
            if len(win) != lookback:
                continue
            windows[sym] = win
            future[sym] = df.iloc[pos + 1: pos + 1 + max_h]
            entries[sym] = float(df["Close"].iloc[pos])
        if not windows:
            continue

        # Kronos cross-section forecast (batched).
        fc = KF.forecast_windows(
            windows, horizons=horizons, lookback=lookback, n_samples=n_samples,
            T=T, top_p=top_p, chunk_size=chunk_size)

        # Arm A technical scores + outcome labels.
        for sym, win in windows.items():
            tech = technical_arm.technical_score_for_window(win, sym)
            entry = entries[sym]
            fdf = future[sym]
            sym_fc = fc.get(sym)
            for h in horizons:
                if h > len(fdf):
                    continue
                fwd_close = float(fdf["Close"].iloc[h - 1])
                actual_ret = (fwd_close / entry - 1.0) * 100.0
                run_high = float(fdf["High"].iloc[:h].max())
                run_low = float(fdf["Low"].iloc[:h].min())
                mfe = (run_high / entry - 1.0) * 100.0
                mae = (run_low / entry - 1.0) * 100.0
                row = {
                    "symbol": sym,
                    "formation_date": pd.Timestamp(fdate),
                    "split": split,
                    "regime": reg,
                    "horizon": h,
                    "entry": round(entry, 2),
                    "tech_score": tech,
                    "actual_ret_pct": actual_ret,
                    "actual_mfe_pct": mfe,
                    "actual_mae_pct": mae,
                }
                if sym_fc is not None:
                    d = sym_fc["by_h"][h]
                    row.update({
                        "prob_up": d["prob_up"],
                        "votes": d["votes"],
                        "exp_move_pct": d["exp_move_pct"],
                        "median_move_pct": d["median_move_pct"],
                        "move_std_pct": d["move_std_pct"],
                        "pred_close": d["pred_close"],
                        "exp_mfe_pct": d["exp_mfe_pct"],
                        "exp_mae_pct": d["exp_mae_pct"],
                    })
                else:
                    row.update({k: np.nan for k in (
                        "prob_up", "votes", "exp_move_pct", "median_move_pct",
                        "move_std_pct", "pred_close", "exp_mfe_pct", "exp_mae_pct")})
                rows.append(row)

        if verbose:
            el = time.time() - t0
            print("  [%3d/%3d] %s split=%s regime=%-8s symbols=%3d rows=%6d (%.1fs)"
                  % (di + 1, len(fdates), pd.Timestamp(fdate).date(), split, reg,
                     len(windows), len(rows), el), flush=True)
        if progress_csv and rows and (di + 1) % 5 == 0:
            pd.DataFrame(rows).to_csv(progress_csv, index=False)

    obs = pd.DataFrame(rows)
    config = {
        "index": index, "start": start, "end": end, "lookback": lookback,
        "horizons": list(horizons), "n_samples": n_samples, "step": step,
        "max_symbols": max_symbols, "val_frac": val_frac, "T": T, "top_p": top_p,
        "tech_min_score": TECH_MIN_SCORE, "prob_up_min": PROB_UP_MIN,
        "n_symbols": len(data), "n_formation_dates": len(fdates),
        "device": KF.device(), "elapsed_sec": round(time.time() - t0, 1),
        "n_val_dates": n_val,
    }
    return {"obs": obs, "benchmark": bench, "regimes": regimes, "config": config}


# ── Evaluation ────────────────────────────────────────────────────────────────

def _arm_masks(sub: pd.DataFrame):
    a = sub["tech_score"] >= TECH_MIN_SCORE
    b = sub["prob_up"] >= PROB_UP_MIN
    c = a & b
    return a.fillna(False), b.fillna(False), c.fillna(False)


def _combined_signal(sub: pd.DataFrame) -> pd.Series:
    """Arm C continuous signal for RankIC: per-date mean of tech and prob ranks."""
    out = pd.Series(np.nan, index=sub.index)
    for _, g in sub.groupby("formation_date"):
        if len(g) < 3:
            continue
        rt = M.average_rank(g["tech_score"].fillna(g["tech_score"].min()).values)
        rp = M.average_rank(g["prob_up"].fillna(0.0).values)
        out.loc[g.index] = (rt + rp) / 2.0
    return out


def _arm_block(sub: pd.DataFrame) -> Dict:
    """All metrics for one horizon subframe, for arms A/B/C + baseline."""
    a_mask, b_mask, c_mask = _arm_masks(sub)
    ret = sub["actual_ret_pct"]
    out = {"n_obs": int(len(sub))}

    # Baseline (all)
    out["baseline"] = M.selection_metrics(ret.values)

    # Arm A
    out["A"] = {
        **M.selection_metrics(ret[a_mask].values),
        "dir_acc": M.directional_accuracy((sub["tech_score"] >= TECH_MIN_SCORE).astype(float), ret),
        "fpr": M.false_positive_rate(a_mask.values, ret.values),
        **{("rankic_" + k): v for k, v in
           M.cross_sectional_rankic(sub, "tech_score", "actual_ret_pct").items()},
        "sel_mfe_pct": M.safe_mean(sub.loc[a_mask, "actual_mfe_pct"].values),
        "sel_mae_pct": M.safe_mean(sub.loc[a_mask, "actual_mae_pct"].values),
    }
    # Arm B
    out["B"] = {
        **M.selection_metrics(ret[b_mask].values),
        "dir_acc": M.directional_accuracy(sub["prob_up"], ret),
        "fpr": M.false_positive_rate(b_mask.values, ret.values),
        **{("rankic_" + k): v for k, v in
           M.cross_sectional_rankic(sub, "exp_move_pct", "actual_ret_pct").items()},
        "sel_mfe_pct": M.safe_mean(sub.loc[b_mask, "actual_mfe_pct"].values),
        "sel_mae_pct": M.safe_mean(sub.loc[b_mask, "actual_mae_pct"].values),
    }
    # Arm C
    sub = sub.copy()
    sub["combo"] = _combined_signal(sub)
    out["C"] = {
        **M.selection_metrics(ret[c_mask].values),
        "dir_acc": M.directional_accuracy(c_mask.astype(float), ret),
        "fpr": M.false_positive_rate(c_mask.values, ret.values),
        **{("rankic_" + k): v for k, v in
           M.cross_sectional_rankic(sub, "combo", "actual_ret_pct").items()},
        "sel_mfe_pct": M.safe_mean(sub.loc[c_mask, "actual_mfe_pct"].values),
        "sel_mae_pct": M.safe_mean(sub.loc[c_mask, "actual_mae_pct"].values),
    }
    return out


def evaluate(obs: pd.DataFrame, n_samples: int) -> Dict:
    """Compute metric tables per split × horizon × arm, plus calibration and regime."""
    res: Dict = {"by_split": {}, "calibration": {}, "regime": {}}
    for split in ("is", "val"):
        sp = obs[obs["split"] == split]
        per_h = {}
        for h in sorted(obs["horizon"].unique()):
            sub = sp[sp["horizon"] == h]
            if len(sub):
                per_h[int(h)] = _arm_block(sub)
        res["by_split"][split] = per_h

    # Calibration (validation) for h=1 and h=5 if available
    val = obs[obs["split"] == "val"]
    for h in (1, 5):
        sub = val[val["horizon"] == h]
        if len(sub):
            res["calibration"][h] = M.calibration_by_votes(
                sub, "votes", "actual_ret_pct", n_samples)

    # Regime breakdown (validation) at h=5 (or the median horizon)
    horizons = sorted(obs["horizon"].unique())
    focus_h = 5 if 5 in horizons else horizons[len(horizons) // 2]
    sub = val[val["horizon"] == focus_h]
    reg_rows = []
    for reg, g in sub.groupby("regime"):
        a_mask, b_mask, c_mask = _arm_masks(g)
        reg_rows.append({
            "regime": reg, "n": int(len(g)),
            "A_mean": M.safe_mean(g.loc[a_mask, "actual_ret_pct"].values),
            "A_hit": M.hit_rate(g.loc[a_mask, "actual_ret_pct"].values),
            "B_mean": M.safe_mean(g.loc[b_mask, "actual_ret_pct"].values),
            "B_hit": M.hit_rate(g.loc[b_mask, "actual_ret_pct"].values),
            "C_mean": M.safe_mean(g.loc[c_mask, "actual_ret_pct"].values),
            "C_hit": M.hit_rate(g.loc[c_mask, "actual_ret_pct"].values),
        })
    res["regime"] = {"focus_h": focus_h, "rows": pd.DataFrame(reg_rows)}
    return res


# ── Verdict ───────────────────────────────────────────────────────────────────

def verdict(eval_res: Dict) -> Dict:
    """Decide USEFUL / PROMISING / NOT USEFUL from validation-split metrics.

    Fixed rule (declared before running): compare Arm C vs Arm A on the unseen
    validation split across horizons.
      * C_better := (C mean_ret > A mean_ret + 0.10pp) AND (C hit_rate >= A hit_rate).
      * B RankIC positive := mean exp_move IC > 0.
    Verdict:
      USEFUL       C beats A on a majority of horizons AND Kronos RankIC positive
                   on a majority of horizons.
      PROMISING    Some positive edge (C beats A on >=1 horizon OR RankIC positive
                   on a majority) but not decisive.
      NOT USEFUL   No consistent improvement.
    """
    val = eval_res["by_split"].get("val", {})
    horizons = sorted(val.keys())
    c_beats = 0
    ic_pos = 0
    detail = []
    for h in horizons:
        A = val[h]["A"]; B = val[h]["B"]; C = val[h]["C"]
        a_mean = A.get("mean_ret_pct", float("nan"))
        c_mean = C.get("mean_ret_pct", float("nan"))
        a_hit = A.get("hit_rate", float("nan"))
        c_hit = C.get("hit_rate", float("nan"))
        b_ic = B.get("rankic_rank_ic", float("nan"))
        better = (np.isfinite(c_mean) and np.isfinite(a_mean)
                  and c_mean > a_mean + 0.10
                  and (not np.isfinite(c_hit) or not np.isfinite(a_hit) or c_hit >= a_hit))
        icp = np.isfinite(b_ic) and b_ic > 0
        c_beats += int(better)
        ic_pos += int(icp)
        detail.append({"h": h, "A_mean": a_mean, "C_mean": c_mean,
                       "A_hit": a_hit, "C_hit": c_hit, "B_rankic": b_ic,
                       "C_beats_A": better, "B_ic_pos": icp})
    nH = max(1, len(horizons))
    maj = nH / 2.0
    if c_beats > maj and ic_pos > maj:
        label = "USEFUL"
    elif c_beats >= 1 or ic_pos > maj:
        label = "PROMISING"
    else:
        label = "NOT USEFUL"
    return {"label": label, "c_beats_A": c_beats, "ic_positive": ic_pos,
            "n_horizons": len(horizons), "detail": detail}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Kronos PIT forward-return backtest (research-only)")
    ap.add_argument("--index", default="100", choices=["50", "100"])
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--lookback", type=int, default=400)
    ap.add_argument("--n-samples", type=int, default=10)
    ap.add_argument("--step", type=int, default=15)
    ap.add_argument("--max-symbols", type=int, default=25)
    ap.add_argument("--val-frac", type=float, default=0.35)
    ap.add_argument("--chunk-size", type=int, default=64)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--use-fetch", action="store_true")
    ap.add_argument("--perf", action="store_true", help="also run the batch perf benchmark")
    ap.add_argument("--perf-counts", type=int, nargs="+", default=[50, 100, 200])
    ap.add_argument("--quick", action="store_true", help="tiny smoke run")
    ap.add_argument("--out-csv", default=os.path.join(_REPO_ROOT, "KRONOS_BACKTEST_RESULTS.csv"))
    ap.add_argument("--out-md", default=os.path.join(_REPO_ROOT, "KRONOS_IMPLEMENTATION_REPORT.md"))
    a = ap.parse_args()

    if a.quick:
        a.max_symbols = min(a.max_symbols, 6)
        a.step = max(a.step, 30)
        a.n_samples = min(a.n_samples, 6)

    out_dir = os.path.join(_THIS_DIR, "_out")
    os.makedirs(out_dir, exist_ok=True)
    progress = os.path.join(out_dir, "progress.csv")

    # Resilient overnight execution: periodic flush to progress.csv means a crash or
    # interrupt still leaves us with partial observations to report on.
    results = None
    try:
        results = run(
            index=a.index, start=a.start, end=a.end, lookback=a.lookback,
            n_samples=a.n_samples, step=a.step, max_symbols=a.max_symbols,
            val_frac=a.val_frac, chunk_size=a.chunk_size, refresh=a.refresh,
            use_fetch=a.use_fetch, progress_csv=progress)
        obs = results["obs"]
    except (KeyboardInterrupt, Exception) as exc:  # noqa: BLE001 — keep partial results
        print("\n[kronos-bt] run interrupted (%s: %s); finalizing partial results"
              % (type(exc).__name__, exc), flush=True)
        obs = pd.read_csv(progress) if os.path.exists(progress) else pd.DataFrame()
        if obs.empty:
            print("[kronos-bt] no observations captured; aborting.")
            sys.exit(1)
        obs["formation_date"] = pd.to_datetime(obs["formation_date"])
        results = {"obs": obs, "benchmark": pd.DataFrame(), "regimes": pd.Series(dtype=object),
                   "config": {"index": a.index, "start": a.start, "end": a.end or "",
                              "lookback": a.lookback, "horizons": list(HORIZONS),
                              "n_samples": a.n_samples, "step": a.step,
                              "max_symbols": a.max_symbols, "val_frac": a.val_frac,
                              "T": 0.8, "top_p": 0.9, "tech_min_score": TECH_MIN_SCORE,
                              "prob_up_min": PROB_UP_MIN,
                              "n_symbols": int(obs["symbol"].nunique()),
                              "n_formation_dates": int(obs["formation_date"].nunique()),
                              "device": "?", "elapsed_sec": 0.0,
                              "n_val_dates": int(round(obs["formation_date"].nunique() * a.val_frac))}}

    obs.to_csv(a.out_csv, index=False)
    print("\nWrote raw observations -> %s (%d rows)" % (a.out_csv, len(obs)))

    perf = None
    if a.perf:
        try:
            import perf_benchmark
            perf = perf_benchmark.run(counts=a.perf_counts, index=a.index,
                                      start="2022-01-01", lookback=a.lookback,
                                      n_samples=a.n_samples, chunk_size=a.chunk_size)
        except Exception as exc:  # noqa: BLE001
            print("[kronos-bt] perf benchmark failed: %s" % exc, flush=True)

    ev = evaluate(obs, a.n_samples)
    vd = verdict(ev)

    import report_writer
    report_writer.write(a.out_md, results, ev, vd, perf=perf)
    print("Wrote report -> %s" % a.out_md)
    print("\n=== VERDICT: %s === (C beats A on %d/%d horizons; Kronos RankIC positive on %d/%d)"
          % (vd["label"], vd["c_beats_A"], vd["n_horizons"], vd["ic_positive"], vd["n_horizons"]))
