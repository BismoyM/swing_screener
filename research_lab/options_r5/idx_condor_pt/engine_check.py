"""
engine_check.py -- proves the round-5 code matches the validated round-3 code BEFORE anything changes.

ai_assisted: true

  1. data port   : IdxData('BANKNIFTY', spot_mode='panel', monthly_rule='bmc') == bmc_lib.MonthlyData('BANKNIFTY')
                   (every array, index, monthly list, front map, FSP, lot repair, spot, RV)
  2. engine      : icp_engine.run in compat mode reproduces round 3's BN-L-g5-s1 trades_baseline.csv
                   (34 trades) -- once on bmc_lib.MonthlyData, once on IdxData
  3. build2      : with put_extra = 0 equals bmc_lib.build on every gate-free attempt day of 2021-2026
  4. Black-76    : b76 == bmc_lib.bs_price when F = S e^{rT}, disc = e^{-rT}; iv_b76 inverts it
  5. charges     : bmc_lib.order_charges (entry order + exit order) == gamma_lab.costs.option_charges
                   (round trip) for dates before 2026-04-01 (gamma_lab omits the 2026-04 STT rise)
No P&L of any round-5 config is computed here.
"""
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402

BL = IL.BL
SS = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.dirname(SS))
sys.path.insert(0, SS)
from gamma_lab import costs as GC  # noqa: E402

COMPAT_BASE = dict(mode="compat", syms=["BANKNIFTY"], windows=[("W4", 2, 8)], win_unit="dte",
                   policy="while_flat", gate=0.05, short_sd=1.0, put_extra=0.0, wing_sd=0.5, pt=None,
                   stop_mult=2.0, sizing="budget", budget=20_000.0, budget_cap=25_000.0,
                   margin_cap=200_000.0, min_vol=50.0, min_oi_lots=50.0)
R3 = IL.R3


def check_data(a, b):
    bad = []
    for att in ("K", "X", "V", "OI", "LOT"):
        x, y = getattr(a, att), getattr(b, att)
        if len(x) != len(y) or not np.array_equal(np.nan_to_num(x, nan=-1), np.nan_to_num(y, nan=-1)):
            bad.append(att)
    for att in ("idx", "monthly", "front", "fsp", "lot_fix", "redate", "dates", "data_end"):
        if getattr(a, att) != getattr(b, att):
            bad.append(att)
    sa, sb = pd.Series(a.spot), pd.Series(b.spot)
    if not sa.equals(sb):
        bad.append("spot")
    ra, rb = pd.Series(a.rv).dropna(), pd.Series(b.rv).dropna()
    if not ra.equals(rb):
        bad.append("rv")
    return bad


def compare_trades(tr, ref, label):
    keys = ["split", "entry_date", "exit_date", "expiry", "lots", "units", "reason", "legs"]
    num = ["net", "gross", "charges", "credit", "width", "max_loss", "margin"]
    if len(tr) != len(ref):
        print(f"  {label}: trade count {len(tr)} vs {len(ref)} -> MISMATCH")
        return False
    a = tr[keys + num].reset_index(drop=True)
    b = ref[keys + num].reset_index(drop=True)
    k = (a[keys].astype(str).values == b[keys].astype(str).values).all(axis=1)
    dmax = float((a[num].astype(float) - b[num].astype(float)).abs().max(axis=1).max())
    ok = bool(k.all()) and dmax < 0.5
    print(f"  {label}: {len(tr)} trades, identical keys {int(k.sum())}/{len(a)}, max |num diff| {dmax:.4f}, "
          f"net {a['net'].sum():,.0f} vs {b['net'].sum():,.0f} -> {'MATCH' if ok else 'MISMATCH'}")
    return ok


def run_compat(datas):
    tri, eqi, mi = E.run(datas, COMPAT_BASE, "2021-01-01", "2023-12-29", slip=(1.0, 0.05), end_label="split_end")
    tro, eqo, mo = E.run(datas, COMPAT_BASE, "2024-01-01", "2026-09-18", slip=(1.0, 0.05), end_label="data_end")
    return pd.concat([tri.assign(split="IS"), tro.assign(split="OOS")], ignore_index=True), mi, mo


def main():
    ref = pd.read_csv(os.path.join(R3, "trades_baseline.csv"))
    print("=" * 100)
    print("1. DATA PORT: IdxData(BANKNIFTY, panel, bmc) vs bmc_lib.MonthlyData(BANKNIFTY)")
    A = BL.MonthlyData("BANKNIFTY")
    B = IL.IdxData("BANKNIFTY", spot_mode="panel", monthly_rule="bmc")
    bad = check_data(A, B)
    print("  identical" if not bad else f"  DIFFERENT: {bad}")

    print("=" * 100)
    print("2. ENGINE: icp_engine compat mode vs round-3 trades_baseline.csv (BN-L-g5-s1, 1% slippage)")
    tr1, mi, mo = run_compat({"BANKNIFTY": A})
    ok1 = compare_trades(tr1, ref, "on bmc_lib.MonthlyData")
    tr2, _, _ = run_compat({"BANKNIFTY": B})
    ok2 = compare_trades(tr2, ref, "on IdxData(panel,bmc) ")
    print("  skips IS:", mi["skips"], " OOS:", mo["skips"])

    print("=" * 100)
    print("3. build2(put_extra=0) vs bmc_lib.build on every front-monthly day 2021-2026 (BANKNIFTY, NIFTY)")
    nchk = ndiff = 0
    for sym in ("BANKNIFTY", "NIFTY"):
        D = IL.IdxData(sym, spot_mode="panel", monthly_rule="bmc")
        for d in D.dates[::3]:
            e = D.front.get(d)
            if e is None or d >= e:
                continue
            a = D.atm(d, e)
            if a is None:
                continue
            S = float(D.spot[d])
            sd = S * a[0] * math.sqrt(max(IL.dte(d, e), 1) / 365.0)
            for ssd, mv in ((1.0, 50.0), (1.25, 50.0), (1.0, 0.0)):
                r1 = D.build(d, e, S, sd, ssd, 0.5, mv, mv)
                r2 = D.build2(d, e, S, sd, ssd, 0.5, mv, mv, put_extra=0.0)
                nchk += 1
                ndiff += int(r1 != r2)
        del D
    print(f"  {nchk} builds compared, {ndiff} differences")

    print("=" * 100)
    print("4. BLACK-76 vs bmc_lib Black-Scholes; IV inversion (OTM/ATM options, as used: ATM IV only)")
    rng = np.random.default_rng(7)
    err_p = err_iv = 0.0
    for _ in range(400):
        S = rng.uniform(5000, 60000)
        K = S * rng.uniform(0.85, 1.15)
        T = rng.uniform(2, 40) / 252
        sig = rng.uniform(0.08, 0.6)
        ot = "CE" if rng.random() < 0.5 else "PE"
        p_bs = BL.bs_price(S, K, T, IL.RATE, sig, ot)
        disc = math.exp(-IL.RATE * T)
        p_76 = float(IL.b76(S / disc, K, T, sig, ot == "CE", disc))
        err_p = max(err_p, abs(p_bs - p_76) / max(p_bs, 1.0))
        otm = (ot == "CE" and K >= S) or (ot == "PE" and K <= S)
        if p_76 > 0.05 and otm:
            iv = float(IL.iv_b76(p_76, S / disc, K, T, ot == "CE", disc)[0])
            err_iv = max(err_iv, abs(iv - sig))
    print(f"  max relative price difference {err_p:.2e}; max |IV error| after inversion {err_iv:.2e}")
    print("  (deep in-the-money options with ~no time value have an ill-defined IV; they are never inverted)")

    print("=" * 100)
    print("5. CHARGES: bmc_lib.order_charges (2 orders) vs gamma_lab.costs.option_charges (round trip)")
    worst = 0.0
    for d1, d2 in (("2021-06-01", "2021-06-20"), ("2023-05-02", "2023-05-20"), ("2024-06-03", "2024-06-21"),
                   ("2024-11-04", "2024-11-20"), ("2025-08-01", "2025-08-20"), ("2026-02-02", "2026-02-20")):
        for px_in, px_out, side in ((120.0, 40.0, "SELL"), (35.0, 80.0, "BUY"), (300.0, 310.0, "SELL")):
            units = 75
            if side == "SELL":
                ours = BL.order_charges(px_in, units, d1, "SELL") + BL.order_charges(px_out, units, d2, "BUY")
            else:
                ours = BL.order_charges(px_in, units, d1, "BUY") + BL.order_charges(px_out, units, d2, "SELL")
            gl = GC.option_charges(px_in, px_out, units, d1, d2, side=side)["total"]
            worst = max(worst, abs(ours - gl))
    print(f"  max |difference| Rs {worst:.4f} (dates before 2026-04-01)")
    print("  from 2026-04-01 bmc_lib adds option-sale STT 0.15% (conservative), exercise STT 0.15%")
    print("=" * 100)
    allok = (not bad) and ok1 and ok2 and ndiff == 0 and err_p < 1e-9 and err_iv < 1e-5 and worst < 0.01
    print("ENGINE CHECK:", "ALL PASS" if allok else "SOMETHING FAILED")


if __name__ == "__main__":
    main()
