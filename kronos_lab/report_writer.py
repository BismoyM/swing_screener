"""
report_writer.py — renders KRONOS_IMPLEMENTATION_REPORT.md from backtest results.

Pure formatting; no analysis logic lives here beyond table layout.
"""

import os
from datetime import datetime
from typing import Dict

import numpy as np
import pandas as pd


def _f(v, dp=2, suffix=""):
    if v is None:
        return "—"
    try:
        if isinstance(v, float) and (np.isnan(v) or not np.isfinite(v)):
            return "—"
    except TypeError:
        return str(v)
    if isinstance(v, (int, np.integer)):
        return "%d%s" % (v, suffix)
    return ("%." + str(dp) + "f%s") % (v, suffix)


def _pct(v, dp=2):
    return _f(v, dp, "%")


def _arm_table(per_h: Dict, arms=("baseline", "A", "B", "C")) -> str:
    names = {"baseline": "Baseline (all)", "A": "A · Technical",
             "B": "B · Kronos", "C": "C · Tech+Kronos"}
    lines = [
        "| Horizon | Arm | N sel | Mean % | Median % | Hit % | Dir.Acc % | RankIC | IC-IR | FPR % | MFE % | MAE % |",
        "|--:|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|",
    ]
    for h in sorted(per_h.keys()):
        block = per_h[h]
        for arm in arms:
            d = block[arm]
            if arm == "baseline":
                lines.append("| %dD | %s | %s | %s | %s | %s | — | — | — | — | — | — |" % (
                    h, names[arm], _f(d.get("n"), 0), _f(d.get("mean_ret_pct")),
                    _f(d.get("median_ret_pct")),
                    _f((d.get("hit_rate") or float("nan")) * 100 if d.get("hit_rate") is not None else None, 1)))
            else:
                hit = d.get("hit_rate")
                lines.append("| %dD | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    h, names[arm], _f(d.get("n"), 0), _f(d.get("mean_ret_pct")),
                    _f(d.get("median_ret_pct")),
                    _f(hit * 100 if hit is not None and np.isfinite(hit) else None, 1),
                    _f((d.get("dir_acc") or float("nan")) * 100 if d.get("dir_acc") is not None else None, 1),
                    _f(d.get("rankic_rank_ic"), 3), _f(d.get("rankic_ic_ir"), 2),
                    _f((d.get("fpr") or float("nan")) * 100 if d.get("fpr") is not None else None, 1),
                    _f(d.get("sel_mfe_pct")), _f(d.get("sel_mae_pct"))))
    return "\n".join(lines)


def _calib_table(df: pd.DataFrame) -> str:
    lines = ["| Bullish votes | N | Emp. P(up) | Mean fwd % | Median fwd % |",
             "|:--|--:|--:|--:|--:|"]
    for _, r in df.iterrows():
        lines.append("| %s | %s | %s | %s | %s |" % (
            r["votes"], _f(r["n"], 0),
            _f(r["emp_prob_up"], 3), _f(r["mean_fwd_ret_pct"]), _f(r["median_fwd_ret_pct"])))
    return "\n".join(lines)


def _regime_table(rows: pd.DataFrame) -> str:
    lines = ["| Regime | N | A mean % | A hit % | B mean % | B hit % | C mean % | C hit % |",
             "|:--|--:|--:|--:|--:|--:|--:|--:|"]
    for _, r in rows.iterrows():
        lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["regime"], _f(r["n"], 0),
            _f(r["A_mean"]), _f(r["A_hit"] * 100 if np.isfinite(r["A_hit"]) else None, 1),
            _f(r["B_mean"]), _f(r["B_hit"] * 100 if np.isfinite(r["B_hit"]) else None, 1),
            _f(r["C_mean"]), _f(r["C_hit"] * 100 if np.isfinite(r["C_hit"]) else None, 1)))
    return "\n".join(lines)


def write(out_md: str, results: Dict, ev: Dict, vd: Dict, perf: Dict = None) -> None:
    cfg = results["config"]
    obs = results["obs"]

    label_emoji = {"USEFUL": "✅", "PROMISING": "🟡", "NOT USEFUL": "❌"}.get(vd["label"], "")
    L = []
    L.append("# Kronos Forecast — Research Backtest Report")
    L.append("")
    L.append("> **RESEARCH ONLY.** Kronos is evaluated as a separate, forward-path "
             "confirmation experiment. **No live strategy weights, `decision_engine`, "
             "`config.CRITERIA`, or the Multibagger Radar were modified.** This report "
             "decides only whether Kronos *earns* a place in scoring later.")
    L.append("")
    L.append("Generated: %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    L.append("")
    L.append("## Verdict: %s %s" % (vd["label"], label_emoji))
    L.append("")
    L.append("- **Existing + Kronos (Arm C) beat Existing (Arm A)** on **%d / %d** horizons "
             "(validation split)." % (vd["c_beats_A"], vd["n_horizons"]))
    L.append("- **Kronos cross-sectional RankIC positive** on **%d / %d** horizons."
             % (vd["ic_positive"], vd["n_horizons"]))
    L.append("")
    L.append("Success criterion (declared before running): *Existing + Kronos must "
             "materially improve forward-selection metrics vs Existing on the unseen "
             "validation period.* Thresholds were fixed a-priori (tech ≥ %.0f, prob_up ≥ %.2f) "
             "and never tuned on validation." % (cfg["tech_min_score"], cfg["prob_up_min"]))
    L.append("")

    # Per-horizon verdict detail
    L.append("### Verdict detail (validation)")
    L.append("")
    L.append("| Horizon | A mean % | C mean % | A hit % | C hit % | Kronos RankIC | C beats A |")
    L.append("|--:|--:|--:|--:|--:|--:|:--:|")
    for d in vd["detail"]:
        L.append("| %dD | %s | %s | %s | %s | %s | %s |" % (
            d["h"], _f(d["A_mean"]), _f(d["C_mean"]),
            _f(d["A_hit"] * 100 if np.isfinite(d["A_hit"]) else None, 1),
            _f(d["C_hit"] * 100 if np.isfinite(d["C_hit"]) else None, 1),
            _f(d["B_rankic"], 3), "yes" if d["C_beats_A"] else "no"))
    L.append("")

    # Method / config
    L.append("## Method")
    L.append("")
    L.append("- **Point-in-time:** at each formation date *t*, only bars ≤ *t* feed Kronos "
             "and the technical arm; future bars label outcomes. No look-ahead.")
    L.append("- **Kronos signal:** %d independent sample paths (via `predict_batch`, "
             "`sample_count=1`) of length %d; `prob_up`/votes/expected move read per horizon."
             % (cfg["n_samples"], max(cfg["horizons"])))
    L.append("- **Arm A** = verbatim replica of `main.score_technical` on the real "
             "`technical.add_all` + `config.CRITERIA`.")
    L.append("- **Arms:** A = technical (select tech ≥ %.0f); B = Kronos (select prob_up ≥ %.2f); "
             "C = A ∧ B." % (cfg["tech_min_score"], cfg["prob_up_min"]))
    L.append("- **Validation:** last %.0f%% of formation dates held out; verdict computed there only."
             % (cfg["val_frac"] * 100))
    L.append("")
    L.append("### Configuration")
    L.append("")
    L.append("| Key | Value | | Key | Value |")
    L.append("|:--|:--|--|:--|:--|")
    L.append("| Universe | Nifty %s | | Symbols used | %d |" % (cfg["index"], cfg["max_symbols"] or cfg["n_symbols"]))
    L.append("| Period | %s → %s | | Formation dates | %d |" % (cfg["start"], cfg["end"], cfg["n_formation_dates"]))
    L.append("| Lookback | %d bars | | Date step | %d td |" % (cfg["lookback"], cfg["step"]))
    L.append("| Horizons | %s | | Samples/stock | %d |" % (
        ", ".join("%dD" % h for h in cfg["horizons"]), cfg["n_samples"]))
    L.append("| Sampling T | %.2f | | top_p | %.2f |" % (cfg["T"], cfg["top_p"]))
    L.append("| Validation dates | %d | | Device | %s |" % (cfg["n_val_dates"], cfg["device"]))
    L.append("| Total observations | %d | | Compute time | %.0f s |" % (len(obs), cfg["elapsed_sec"]))
    L.append("")

    # Validation tables
    L.append("## Results — Validation split (unseen)")
    L.append("")
    L.append("Metrics are for the *selected basket* per arm. RankIC/IC-IR are cross-sectional "
             "(per-date Spearman of signal vs forward return, averaged). FPR = share of "
             "bullish-flagged names that fell. MFE/MAE = realised favourable/adverse excursion.")
    L.append("")
    L.append(_arm_table(ev["by_split"].get("val", {})))
    L.append("")

    # Calibration
    if ev.get("calibration"):
        L.append("## Probability calibration (validation)")
        L.append("")
        L.append("Does *X/%d bullish* correspond to a higher realised hit rate?" % cfg["n_samples"])
        for h, df in ev["calibration"].items():
            L.append("")
            L.append("**Horizon %dD**" % h)
            L.append("")
            L.append(_calib_table(df))
        L.append("")

    # Regime
    if isinstance(ev.get("regime", {}).get("rows"), pd.DataFrame) and not ev["regime"]["rows"].empty:
        L.append("## Performance by market regime (validation, %dD)" % ev["regime"]["focus_h"])
        L.append("")
        L.append(_regime_table(ev["regime"]["rows"]))
        L.append("")

    # In-sample (reference)
    L.append("## Results — In-sample split (reference only)")
    L.append("")
    L.append(_arm_table(ev["by_split"].get("is", {})))
    L.append("")

    # Perf
    if perf:
        L.append("## Batch performance")
        L.append("")
        L.append("| Symbols | Wall s | Sec/symbol | Peak RAM MB | Device |")
        L.append("|--:|--:|--:|--:|:--|")
        for r in perf.get("rows", []):
            L.append("| %s | %s | %s | %s | %s |" % (
                _f(r["symbols"], 0), _f(r["wall_s"], 1), _f(r["sec_per_symbol"], 2),
                _f(r["peak_ram_mb"], 0), r.get("device", "")))
        L.append("")
        L.append("> Do **not** run Kronos inline in fast interactive screening until this "
                 "runtime is acceptable for the target universe.")
        L.append("")

    # Caveats
    L.append("## Caveats")
    L.append("")
    L.append("- **Model:** Kronos-mini (4.1M params, Tokenizer-2k) — the smallest release; "
             "results are a floor, not a ceiling. Larger Kronos variants may differ.")
    L.append("- **Survivorship:** universe is today's Nifty constituents; delisted names absent.")
    L.append("- **Adjusted data:** yfinance `auto_adjust=True` (split/div adjusted). Live path "
             "would use `fetch.get_ohlcv` (Angel→yfinance).")
    L.append("- **Holidays:** future timestamps use business days, not the exact NSE holiday "
             "calendar (Kronos only uses weekday/day/month features).")
    L.append("- **Single universe / period:** widen symbols, dates, and add a second "
             "validation window before trusting any positive result.")
    L.append("")
    L.append("## Next step")
    L.append("")
    if vd["label"] == "USEFUL":
        L.append("Kronos improved selection on unseen data. Consider a **low-weight, "
                 "flag-gated** confirmation layer — still separate from the Multibagger Radar "
                 "— and re-validate on a fresh out-of-sample window before touching "
                 "`config.CRITERIA`.")
    elif vd["label"] == "PROMISING":
        L.append("Signal is directionally positive but not decisive. Keep Kronos "
                 "**research-only**; expand the universe/period and test larger Kronos "
                 "variants before considering any scoring weight.")
    else:
        L.append("Kronos did not improve selection on unseen data. **Keep it research-only** "
                 "and do not force it into scoring. Revisit only with a larger model or a "
                 "different framing (e.g., multi-day path targets, not next-bar).")
    L.append("")
    L.append("_Artifacts: `KRONOS_BACKTEST_RESULTS.csv` (raw per-observation), this report._")
    L.append("")

    with open(out_md, "w") as fh:
        fh.write("\n".join(L))
