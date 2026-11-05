"""
common.py -- shared helpers for the run scripts (hash check, result rows, pass bar).

ai_assisted: true
"""
import hashlib
import json
import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
# DRY mode (env ITS_DRY=1): the 'OOS' scripts run on the IS window and write dry_* files -- used
# only to exercise the code paths after the IS selection, before the real OOS pass.
DRY = os.environ.get("ITS_DRY") == "1"
PFX = "dry_" if DRY else ""
CODE_FILES = ["its_lib.py", "its_engine.py", "configs.py", "common.py", "run_is.py", "oos_pass.py",
              "postpick.py"]
YEARS = ("2021", "2022", "2023", "2024", "2025", "2026")


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def code_hashes():
    return {f: sha256(os.path.join(HERE, f)) for f in CODE_FILES}


def check_prereg():
    """Abort unless prereg.json exists and every frozen code file is unchanged."""
    p = os.path.join(HERE, "prereg.json")
    if not os.path.exists(p):
        raise SystemExit("prereg.json missing -- pre-register before computing P&L")
    with open(p) as fh:
        pre = json.load(fh)
    now = code_hashes()
    bad = [f for f, h in pre["code_sha256"].items() if now.get(f) != h]
    if bad:
        raise SystemExit(f"code changed since pre-registration: {bad}")
    return pre


def row(cfg, s1, s2=None, prefix=""):
    r = dict(config=cfg["id"], kind=cfg.get("kind"), state=cfg.get("state", ""), side=cfg.get("side", ""),
             ctrl=cfg.get("ctrl", ""), k=cfg["k"], win=cfg["win"],
             pt="none" if cfg["pt"] is None else cfg["pt"], gate="none" if cfg["gate"] is None else cfg["gate"])
    for key in ("trades", "wins", "win", "net", "pct_per_year", "trades_per_year", "max_dd", "worst_month",
                "worst_month_realized", "worst_month_mtm", "pf", "avg_win", "avg_loss", "worst_trade",
                "stops", "pts", "pos_months", "active_months"):
        r[prefix + key] = s1[key]
    for y in YEARS:
        if y in s1["years"]:
            r[prefix + "net_" + y] = s1["years"][y]["net"]
            r[prefix + "tr_" + y] = s1["years"][y]["trades"]
    if s2 is not None:
        r[prefix + "net_2x"] = s2["net"]
        r[prefix + "win_2x"] = s2["win"]
    return r


def spearman(a, b):
    a = pd.Series(a, dtype=float).rank().to_numpy()
    b = pd.Series(b, dtype=float).rank().to_numpy()
    if np.std(a) == 0 or np.std(b) == 0:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def pass_bar(is_s, oos_s, year_nets, oos_net_2x, nbr_oos_nets):
    """The pre-registered PASS BAR (identical for every family).  Returns (verdict, checks)."""
    pos_years = sum(1 for y in YEARS if year_nets.get(y, 0.0) > 0)
    n_pos_nbr = sum(1 for v in nbr_oos_nets if v > 0)
    checks = {
        "1_win>=70%_IS_and_OOS": (is_s["win"] >= 70.0 and oos_s["win"] >= 70.0,
                                  f"IS {is_s['win']:.1f}% / OOS {oos_s['win']:.1f}%"),
        "2_net>=10%/yr_IS_and_OOS": (is_s["pct_per_year"] >= 10.0 and oos_s["pct_per_year"] >= 10.0,
                                     f"IS {is_s['pct_per_year']:.2f}%/yr (Rs{is_s['net']:,.0f}) / OOS "
                                     f"{oos_s['pct_per_year']:.2f}%/yr (Rs{oos_s['net']:,.0f})"),
        "3_profitable_years>=5of6": (pos_years >= 5, f"{pos_years} of 6 positive: " + ", ".join(
            f"{y} {year_nets.get(y, 0.0):,.0f}" for y in YEARS)),
        "4_maxDD<=40k_worstMonth>=-20k": (
            is_s["max_dd"] >= -40_000 and oos_s["max_dd"] >= -40_000 and is_s["worst_month"] >= -20_000
            and oos_s["worst_month"] >= -20_000,
            f"maxDD IS {is_s['max_dd']:,.0f} / OOS {oos_s['max_dd']:,.0f}; worst month IS "
            f"{is_s['worst_month']:,.0f} / OOS {oos_s['worst_month']:,.0f}"),
        "5_trades>=20/yr_each_period": (is_s["trades_per_year"] >= 20 and oos_s["trades_per_year"] >= 20,
                                        f"IS {is_s['trades_per_year']:.1f}/yr ({is_s['trades']}) / OOS "
                                        f"{oos_s['trades_per_year']:.1f}/yr ({oos_s['trades']})"),
        "6_robust_2x_and_neighbours": (oos_net_2x > 0 and n_pos_nbr > len(nbr_oos_nets) / 2.0,
                                       f"OOS net at 2x slippage Rs{oos_net_2x:,.0f}; neighbours OOS net>0: "
                                       f"{n_pos_nbr} of {len(nbr_oos_nets)}"),
    }
    if all(v[0] for v in checks.values()):
        verdict = "PASS"
    elif checks["1_win>=70%_IS_and_OOS"][0] and is_s["net"] > 0 and oos_s["net"] > 0:
        verdict = "NEAR_MISS"
    else:
        verdict = "FAIL"
    return verdict, checks


def oos_window():
    import configs as C
    return C.IS if DRY else C.OOS


def jdump(obj, path):
    def conv(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not math.isfinite(float(o)) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, float) and not math.isfinite(o):
            return None
        raise TypeError(type(o))
    with open(path, "w") as fh:
        json.dump(obj, fh, indent=1, default=conv)
