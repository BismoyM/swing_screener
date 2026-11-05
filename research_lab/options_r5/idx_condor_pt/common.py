"""
common.py -- shared constants, the pre-registered IS-eligibility test and the PASS-BAR evaluation.

ai_assisted: true
"""
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
IS_FROM, IS_TO = "2021-01-01", "2023-12-31"
OOS_FROM, OOS_TO = "2024-01-01", "2026-09-18"
CAPITAL = 200_000.0
DRY_FROM, DRY_TO = "2023-01-01", "2023-12-31"     # --dry: code-path test on IS dates only, files prefixed dry_


def oos_window(dry):
    return (DRY_FROM, DRY_TO) if dry else (OOS_FROM, OOS_TO)


def pfx(dry):
    return "dry_" if dry else ""


CODE_FILES =["icp_lib.py", "icp_engine.py", "configs.py", "common.py", "run_is.py", "run_oos_pick.py",
              "postpick.py", "make_report.py"]


def sha256_files():
    return {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest() for f in CODE_FILES}


def check_prereg():
    """Refuse to run P&L scripts unless prereg.json exists and the code is byte-identical to it."""
    p = os.path.join(HERE, "prereg.json")
    if not os.path.exists(p):
        raise SystemExit("prereg.json missing: write the pre-registration first")
    pre = json.load(open(p))
    cur = sha256_files()
    reg = dict(pre["code_sha256"])
    add = os.path.join(HERE, "prereg_addendum.json")
    if os.path.exists(add):
        reg.update(json.load(open(add)).get("code_sha256_update", {}))
    bad = [f for f in CODE_FILES if reg.get(f) != cur[f]]
    if bad:
        raise SystemExit(f"code differs from the pre-registered hashes: {bad}")
    return pre


def is_eligible(st1, st2):
    """Pre-registered IS eligibility (st1 = IS stats at 1x slippage, st2 = at 2x)."""
    yrs = [st1["years"].get(y, {}).get("net", 0.0) for y in ("2021", "2022", "2023")]
    e = dict(
        E1_win70=st1["win"] >= 70.0,
        E2_net10pct=st1["net"] >= 0.10 * CAPITAL * st1["years_span"],
        E3_net2x_pos=st2["net"] > 0,
        E4_dd_month=(st1["max_dd"] >= -40_000) and (st1["worst_month"] >= -20_000),
        E5_trades20=st1["trades"] >= 20.0 * st1["years_span"],
        E6_max1_losing_year=sum(1 for v in yrs if v <= 0) <= 1,
    )
    e["eligible"] = all(e.values())
    return e


def pass_bar(st_is, st_oos, st_oos2x, year_net, neigh_pos=None, neigh_n=None):
    """The pre-registered PASS BAR. year_net: {year: net} for 2021..2026 (IS run for 2021-23, OOS run for
    2024-26). neigh_pos / neigh_n: OOS-positive neighbours / neighbours (post-pick)."""
    c = {}
    c["1_win70_both"] = (st_is["win"] >= 70.0) and (st_oos["win"] >= 70.0)
    c["2_net10pct_both"] = (st_is["net"] >= 0.10 * CAPITAL * st_is["years_span"]) and \
                           (st_oos["net"] >= 0.10 * CAPITAL * st_oos["years_span"])
    c["3_years_pos_5of6"] = sum(1 for y in range(2021, 2027) if year_net.get(str(y), 0.0) > 0) >= 5
    c["4_dd_month_both"] = all(s["max_dd"] >= -40_000 and s["worst_month"] >= -20_000 for s in (st_is, st_oos))
    c["5_trades20_both"] = all(s["trades"] >= 20.0 * s["years_span"] for s in (st_is, st_oos))
    rob = st_oos2x["net"] > 0
    if neigh_n is not None:
        rob = rob and (neigh_pos > neigh_n / 2.0)
    c["6_robust"] = rob
    allok = all(c.values())
    near = c["1_win70_both"] and st_is["net"] > 0 and st_oos["net"] > 0
    verdict = "PASS" if allok else ("NEAR_MISS" if near else "FAIL")
    return c, verdict
