"""
validate_iv.py -- validation (b): IV solver round trips (synthetic grid incl. deep OTM and 1-2 session
expiries), repricing of real cached chains, agreement with bmc_lib.implied_vol (round-3 bisection,
imported read-only), and the calendar- vs trading-day clock effect on short expiries.  No P&L.

ai_assisted: true
"""
import math
import os
import sys
import time

import numpy as np
import pandas as pd

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KIT)
import optkit as ok                                          # noqa: E402

OUT = os.path.join(KIT, "validation")


def grid_test(lines):
    lines.append("1. SYNTHETIC ROUND TRIP  price = Black-76(sigma) -> b76_iv -> |iv - sigma|")
    lines.append("   F = 1000 (and 100 for tick-level prices); strikes at z = -6..+6 SD (z = ln(K/F)/(sigma sqrt T));")
    lines.append("   'meaningful' = time value >= 1e-6 of F (>= Rs0.0001 on a Rs100 stock, far below the Rs0.05 tick)")
    rows = []
    F = 1000.0
    for ns in (1, 2, 3, 5, 10, 21, 42, 63):
        T = ns / 252.0
        dc = math.exp(-ok.RATE * ns * 365 / 252 / 365)
        for sig in (0.05, 0.1, 0.2, 0.4, 0.8, 1.5, 3.0):
            z = np.linspace(-6, 6, 241)
            K = F * np.exp(z * sig * math.sqrt(T))
            for is_call in (True, False):
                p = ok.b76_price(F, K, T, sig, dc, is_call)
                tv = p - dc * np.maximum((F - K) if is_call else (K - F), 0)
                m = tv >= 1e-6 * F
                iv = ok.b76_iv(p, F, K, T, dc, is_call)
                rp = ok.b76_price(F, K, T, iv, dc, is_call)
                err = np.abs(iv - sig)[m]
                rows.append(dict(nsess=ns, sigma=sig, call=is_call, n=int(m.sum()), nan=int(np.isnan(iv[m]).sum()),
                                 max_abs_vol_err=float(np.nanmax(err)) if m.any() else np.nan,
                                 max_rel_price_err=float(np.nanmax(np.abs(rp - p)[m] / p[m])) if m.any() else np.nan,
                                 deepest_z=float(np.max(np.abs(z[m]))) if m.any() else np.nan))
    r = pd.DataFrame(rows)
    agg = r.groupby("nsess").agg(n=("n", "sum"), nan=("nan", "sum"), max_vol_err=("max_abs_vol_err", "max"),
                                 max_rel_price_err=("max_rel_price_err", "max"), deepest_z=("deepest_z", "max"))
    lines.append(agg.to_string())
    lines.append(f"   overall: {int(r['n'].sum())} meaningful prices, {int(r['nan'].sum())} NaN, max |vol err| "
                 f"{r['max_abs_vol_err'].max():.2e}, max relative repricing error {r['max_rel_price_err'].max():.2e}")
    # tick-level prices: 1-2 session expiries, Rs100 stock, premium 0.05 .. 0.50
    lines.append("   tick-level premiums on a Rs100 stock (F = 100):")
    for ns in (1, 2):
        T = ns / 252.0
        dc = math.exp(-ok.RATE * ns / 252)
        for K in (102.0, 105.0, 110.0):
            prem = np.array([0.05, 0.10, 0.20, 0.50])
            iv = ok.b76_iv(prem, 100.0, K, T, dc, True)
            back = ok.b76_price(100.0, K, T, iv, dc, True)
            lines.append(f"     nsess {ns} K {K:5.1f} call premium {list(prem)} -> iv {np.round(iv, 4).tolist()} "
                         f"reprice err {np.nanmax(np.abs(back - prem)):.1e}")
    # timing
    n = 500_000
    rng = np.random.default_rng(7)
    Fv = rng.uniform(50, 50000, n)
    Kv = Fv * np.exp(rng.uniform(-0.5, 0.5, n))
    Tv = rng.choice([1, 2, 5, 21, 63], n) / 252
    sg = rng.uniform(0.05, 1.5, n)
    cl = rng.random(n) < 0.5
    pv = ok.b76_price(Fv, Kv, Tv, sg, 0.99, cl)
    t0 = time.time()
    ok.b76_iv(pv, Fv, Kv, Tv, 0.99, cl)
    lines.append(f"   speed: {n:,} random options solved in {time.time() - t0:.2f}s")


def real_chain_test(lines):
    lines.append("")
    lines.append("2. REAL CHAINS: reprice every row with a finite IV and compare with its settle")
    for sym in ("SBIN", "BANKNIFTY", "RELIANCE", "NIFTY"):
        if not os.path.exists(ok.chain_path(sym)):
            continue
        c = ok.clean_chain(sym, columns=["d", "e", "K", "o", "settle", "fwd", "nsess", "dte", "iv", "mark", "vol"])
        m = np.isfinite(c["iv"].values)
        dc = np.exp(-ok.RATE * np.maximum(c["dte"].values, 1) / 365.0)
        Tv = np.maximum(c["nsess"].values, 1) / 252.0
        rp = ok.b76_price(c["fwd"].values[m], c["K"].values[m], Tv[m], c["iv"].values[m].astype(float), dc[m],
                          c["o"].values[m] == 0)
        err = np.abs(rp - c["settle"].values[m])
        mk = c["mark"].values
        intr = dc * np.where(c["o"].values == 0, np.maximum(c["fwd"].values - c["K"].values, 0),
                             np.maximum(c["K"].values - c["fwd"].values, 0))
        nan_mark = mk & ~m
        below = nan_mark & (c["settle"].values <= intr + 1e-9)
        lines.append(f"   {sym:10s} rows {len(c):,}  finite iv {m.mean():.3f}  max |reprice - settle| Rs{err.max():.4f} "
                     f"(iv stored float32)  | mark rows without iv {nan_mark.mean():.3f}, of which at/below "
                     f"discounted intrinsic {below.sum() / max(nan_mark.sum(), 1):.3f}")
        sub = c[m & mk & (c["nsess"].values <= 2) & (c["vol"].values > 0)]
        if len(sub):
            lines.append(f"     1-2 session rows with iv: {len(sub):,}; iv p50 {sub['iv'].median():.3f} p99 {sub['iv'].quantile(.99):.3f}")


def bmc_agreement(lines):
    lines.append("")
    lines.append("3. AGREEMENT WITH bmc_lib.implied_vol (round-3 bisection, BS on spot, calendar T) -- BANKNIFTY quotes")
    sys.path.insert(0, os.path.join(ok.SS, "research_lab", "round3", "banknifty_monthly_condor"))
    import bmc_lib                                       # read-only reference
    chain, meta = ok.build_chain("BANKNIFTY", profile="round3")
    c = chain[chain["mark"] & chain["monthly"] & (chain["vol"] > 0)]
    c = c.sample(3000, random_state=3)
    spot = meta["spot"]
    diffs, both_nan, one_nan = [], 0, 0
    odd = []
    for r in c.itertuples():
        S = spot[r.d]
        T = max(r.dte, 1) / 365.0
        a = bmc_lib.implied_vol(r.settle, S, r.K, T, ok.RATE, "CE" if r.o == 0 else "PE")
        b = float(ok.bs_iv_spot(r.settle, S, r.K, T, ok.RATE, r.o == 0, hi=5.0))
        if a is None and not np.isfinite(b):
            both_nan += 1
        elif a is None or not np.isfinite(b):
            one_nan += 1
            itm = (S - r.K) if r.o == 0 else (r.K - S)
            disc_intr = max(S - r.K * np.exp(-ok.RATE * T), 0) if r.o == 0 else max(r.K * np.exp(-ok.RATE * T) - S, 0)
            odd.append(dict(defined_by="kit" if a is None else "bmc", itm_pct=100 * itm / S,
                            time_value=r.settle - disc_intr, bmc_iv=a, kit_iv=b))
        else:
            diffs.append(abs(a - b))
    d = np.array(diffs)
    lines.append(f"   3000 random markable monthly quotes: both-defined {len(d)}, both undefined {both_nan}, "
                 f"one undefined {one_nan}; |kit - bmc| p50 {np.median(d):.1e} max {d.max():.1e} "
                 f"(bmc stops at |price err| < 1e-5 and rounds to 1e-6)")
    if odd:
        o = pd.DataFrame(odd)
        for who, g in o.groupby("defined_by"):
            lines.append(f"   only {who} defined: {len(g)} quotes, all in the money: {bool((g['itm_pct'] > 0).all())}; "
                         f"ITM % of spot p50 {g['itm_pct'].median():.1f} (min {g['itm_pct'].min():.1f}); time value over "
                         f"the discounted intrinsic p50 Rs{g['time_value'].median():.2f}; "
                         f"{'bmc iv p50 ' + format(g['bmc_iv'].median(), '.4f') if who == 'bmc' else 'kit iv p50 ' + format(g['kit_iv'].median(), '.3f')}")
        lines.append("   (kit uses the European bound: price above DISCOUNTED intrinsic -> IV defined; bmc requires price >= "
                     "undiscounted intrinsic and returns ~1e-4 for prices within Rs1e-5 of the zero-vol bound)")
    del chain


def clock_effect(lines):
    lines.append("")
    lines.append("4. CLOCK: trading-day vs calendar-day IV of the same NIFTY quotes, nearest expiry 2-6 calendar days out")
    if not os.path.exists(ok.chain_path("NIFTY")):
        lines.append("   (NIFTY cache missing)")
        return
    c = ok.clean_chain("NIFTY", columns=["d", "e", "K", "o", "settle", "fwd", "nsess", "dte", "iv", "mark", "vol"])
    c = c[c["mark"] & np.isfinite(c["iv"]) & (c["dte"].between(2, 6)) & (np.abs(np.log(c["K"] / c["fwd"])) < 0.01)]
    cal = np.sqrt(np.maximum(c["nsess"], 1) / 252.0 / (np.maximum(c["dte"], 1) / 365.0))
    c = c.assign(ratio_cal_over_td=cal, wd=pd.to_datetime(c["d"]).dt.day_name().str[:3])
    t = c.groupby("wd")["ratio_cal_over_td"].agg(["count", "median"]).reindex(["Mon", "Tue", "Wed", "Thu", "Fri"])
    lines.append("   IV_calendar / IV_trading (same total variance) by entry weekday, ATM +/-1%:")
    lines.append(t.round(3).to_string())


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = ["VALIDATION (b): implied-volatility solver", "ai_assisted: true", ""]
    grid_test(lines)
    real_chain_test(lines)
    bmc_agreement(lines)
    clock_effect(lines)
    txt = "\n".join(lines)
    with open(os.path.join(OUT, "iv_validation.txt"), "w") as fh:
        fh.write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
