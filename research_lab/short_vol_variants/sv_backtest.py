"""
sv_backtest.py -- short_vol_variants: defined-risk short-volatility structures on
NIFTY / BANKNIFTY weekly options, beyond the live VRP-gated BANKNIFTY iron condor.

ai_assisted: true

FAMILY (all defined-risk, all EOD settle based, see svlib.py for conventions)
  Structures
    fly100   iron butterfly: short ATM straddle, long wings +-1.0 SD
    dc25_10  delta condor:   short 25-delta call/put, long 10-delta wings
    dc16_05  delta condor:   short 16-delta call/put, long  5-delta wings
    cal050   double calendar: short front-week strangle at +-0.5 SD,
             long the NEXT expiry at the same strikes (debit = max loss)
  Timing gates (all evaluated on decision day t, data <= t)
    all      every weekly cycle
    noevent  skip "event weeks": front ATM IV / next-expiry ATM IV > 1.05
             (market-implied event premium in the front week)
    crush    post-spike vol crush: the 3d-median IV30 (India-VIX-style, monthly
             expiries) peaked >= 15% above its prior 60d median within the last 15
             days AND has since fallen >= 5% off that peak
  Index: NIFTY, BANKNIFTY (and BOTH at half risk each, for the sparse crush gate)
  Cycle: when flat, target the nearest expiry with 2-8 calendar days left at the
  fill day; fill at t+1 settle; hold to expiry (FSP intrinsic); credit structures
  also stop at a loss of 2x credit (checked on settle, executed next day).

VALIDATION
  stage 1 (--stage 1): IS 2021-01-01..2023-12-31 ONLY. Selection rule fixed in advance:
      highest IS Sharpe among configs with >= 30 IS trades, IS Sharpe > 0.5 and
      IS return > 0.  Writes chosen_config.json.  No OOS number is computed.
  stage 1b (--stage 1b): added after stage 1 found nothing on IS -- monthly tenor
      (dc16_05 / fly100 x NIFTY / BANKNIFTY x hold-to-expiry / 50% take-profit, 8 configs),
      IS only; the same selection rule is re-applied over stage 1 + 1b.
  stage 2 (--stage 2): reads chosen_config.json, runs pre-specified neighbours, reports
      IS + OOS (2024-01-01..2026-09-18), concentration, and correlation with the live
      BANKNIFTY VRP condor (original engine + a protocol-compliant replica).

RESULT (2026-10-29): 28 + 8 = 36 IS configs, none met the IS bar; best IS config
  NIFTY|dc16_05|crush (IS Sharpe 0.34, 27 trades) -> OOS Sharpe 0.42; + 7 neighbours = 43
  configs in total.  Verdict FAIL.  See stage1.out, stage1b.out, stage2.out, engine_check.out,
  cost_diag.out, timing_sens.out.

Run (order matters: 1 -> 1b -> 2):
  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 \
      sv_backtest.py --stage 1
"""
import os
import sys
import json
import time
import argparse
import functools

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np                                    # noqa: E402
import pandas as pd                                   # noqa: E402
import svlib as L                                     # noqa: E402

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)

BASE = dict(dte_min=2, dte_max=8, stop_mult=2.0, cal_stop=None,
            ts_max=1.05, crush_spike=0.15, crush_off=0.05, crush_look=15, crush_base=60,
            vrp_min=0.05, wing_sd=1.0, short_delta=0.25, wing_delta=0.10, cal_sd=0.5,
            short_sd=1.0, wing_add_sd=0.5, risk_scale=1.0)

STRUCTS = {
    "fly100": dict(struct="fly", wing_sd=1.0),
    "dc25_10": dict(struct="dcondor", short_delta=0.25, wing_delta=0.10),
    "dc16_05": dict(struct="dcondor", short_delta=0.16, wing_delta=0.05),
    "cal050": dict(struct="dcal", cal_sd=0.5),
}
GATES = {
    "all": dict(gate="all"),
    "noevent": dict(gate="noevent"),
    "crush": dict(gate="crush"),
}

# tenor: W = weekly cycle (stage 1); M = monthly cycle, next monthly expiry 21-40 days out,
# hold to expiry; Mtp50 = same + take profit at 50% of credit (stage 1b, added after stage 1
# found nothing on IS; selected by the same IS-only rule)
TENORS = {
    "W": {},
    "M": dict(cycle="monthly", dte_min=21, dte_max=40),
    "Mtp50": dict(cycle="monthly", dte_min=21, dte_max=40, tp=0.5),
}

_books = {}


def book(sym):
    if sym not in _books:
        _books[sym] = L.Book(sym)
    return _books[sym]


def make_cfg(struct, gate, idx, tenor="W", **over):
    c = dict(BASE)
    c.update(STRUCTS[struct])
    c.update(GATES[gate])
    c.update(TENORS[tenor])
    c.update(over)
    c["idx"] = idx
    c["tenor"] = tenor
    c["name"] = f"{idx}|{struct}|{gate}" + ("" if tenor == "W" else f"|{tenor}") + (
        "" if not over else "|" + ",".join(f"{k}={v}" for k, v in sorted(over.items())))
    return c


def evaluate(cfg):
    """Full-period run -> (daily pnl Series, trades DataFrame)."""
    if cfg["idx"] == "BOTH":
        parts, trs = [], []
        for sym in ("NIFTY", "BANKNIFTY"):
            c = dict(cfg, risk_scale=cfg.get("risk_scale", 1.0) * 0.5)
            p, t = L.run(book(sym), c)
            parts.append(p)
            if len(t):
                t = t.assign(sym=sym)
                trs.append(t)
        pnl = parts[0].add(parts[1], fill_value=0.0)
        tr = pd.concat(trs, ignore_index=True) if trs else pd.DataFrame()
        return pnl, tr
    p, t = L.run(book(cfg["idx"]), cfg)
    if len(t):
        t = t.assign(sym=cfg["idx"])
    return p, t


def row(cfg, pnl, tr, periods):
    r = dict(name=cfg["name"])
    for tag in periods:
        a, z = L.IS_RANGE if tag == "IS" else L.OOS_RANGE
        st = L.period_stats(pnl, tr, a, z)
        for k in ("trades", "ann_ret_pct", "sharpe", "maxdd_pct", "pf", "win_pct", "avgR",
                  "top2_share", "net_ex_top2", "months", "stops"):
            r[f"{tag}_{k}"] = st.get(k)
    return r


def base_grid():
    cfgs = []
    for st in STRUCTS:
        for g in GATES:
            for idx in ("NIFTY", "BANKNIFTY"):
                cfgs.append(make_cfg(st, g, idx))
            if g == "crush":
                cfgs.append(make_cfg(st, g, "BOTH"))
    return cfgs


def monthly_grid():
    return [make_cfg(st, "all", idx, tenor=tn) for st in ("dc16_05", "fly100")
            for idx in ("NIFTY", "BANKNIFTY") for tn in ("M", "Mtp50")]


def neighbours(chosen):
    """Pre-specified one-step neighbours of the chosen config."""
    st, g, idx = chosen["struct_key"], chosen["gate_key"], chosen["idx"]
    tn = chosen.get("tenor", "W")
    out = []
    s = STRUCTS[st]
    if s["struct"] == "fly":
        out += [dict(wing_sd=0.75), dict(wing_sd=1.25)]
    elif s["struct"] == "dcondor":
        sd, wd = s["short_delta"], s["wing_delta"]
        out += [dict(short_delta=round(sd - 0.05, 2)), dict(short_delta=round(sd + 0.05, 2))]
        if wd - 0.05 > 0:
            out.append(dict(wing_delta=round(wd - 0.05, 2)))
        if wd + 0.05 < sd:
            out.append(dict(wing_delta=round(wd + 0.05, 2)))
    elif s["struct"] == "dcal":
        out += [dict(cal_sd=0.25), dict(cal_sd=0.75)]
    if g == "noevent":
        out += [dict(ts_max=1.00), dict(ts_max=1.10)]
    elif g == "crush":
        out += [dict(crush_spike=0.10), dict(crush_spike=0.20), dict(crush_off=0.10)]
    if tn == "Mtp50":
        out += [dict(tp=0.35), dict(tp=0.65)]
    elif tn == "M":
        out += [dict(tp=0.5)]
    if s["struct"] == "dcal":
        out.append(dict(cal_stop=0.5))
    else:
        out.append(dict(stop_mult=None))
    return [make_cfg(st, g, idx, tenor=tn, **o) for o in out]


def stage1():
    t0 = time.time()
    rows = []
    cfgs = base_grid()
    for c in cfgs:
        pnl, tr = evaluate(c)
        r = row(c, pnl, tr, ["IS"])
        r["struct_key"], r["gate_key"], r["idx"] = c["name"].split("|")[1], c["name"].split("|")[2], c["idx"]
        rows.append(r)
        print(f"  [{time.time()-t0:6.1f}s] {c['name']:<28} IS trades={r['IS_trades']:>4} "
              f"ann={r['IS_ann_ret_pct']:>6}% sharpe={r['IS_sharpe']:>5} maxdd={r['IS_maxdd_pct']:>6}% "
              f"pf={r['IS_pf']}", flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "stage1_is_grid.csv"), index=False)
    print("\nIS grid sorted by IS Sharpe:")
    print(df.sort_values("IS_sharpe", ascending=False)[
        ["name", "IS_trades", "IS_ann_ret_pct", "IS_sharpe", "IS_maxdd_pct", "IS_pf", "IS_win_pct",
         "IS_avgR", "IS_top2_share", "IS_stops"]].to_string(index=False))
    elig = df[(df["IS_trades"] >= 30) & (df["IS_sharpe"] > 0.5) & (df["IS_ann_ret_pct"] > 0)]
    if elig.empty:
        print("\nNO config meets the IS selection bar (>=30 trades, Sharpe>0.5, return>0).")
        best = df.sort_values("IS_sharpe", ascending=False).iloc[0]
        chosen = dict(best[["name", "struct_key", "gate_key", "idx"]])
        chosen["eligible"] = False
    else:
        best = elig.sort_values("IS_sharpe", ascending=False).iloc[0]
        chosen = dict(best[["name", "struct_key", "gate_key", "idx"]])
        chosen["eligible"] = True
    chosen["IS_sharpe"] = float(best["IS_sharpe"])
    chosen["n_configs_stage1"] = len(df)
    with open(os.path.join(HERE, "chosen_config.json"), "w") as fh:
        json.dump(chosen, fh, indent=2)
    print(f"\nCHOSEN (IS only): {chosen}")


def select(df):
    """Pre-set IS rule: >= 30 IS trades, IS Sharpe > 0.5, IS return > 0; max IS Sharpe."""
    elig = df[(df["IS_trades"] >= 30) & (df["IS_sharpe"] > 0.5) & (df["IS_ann_ret_pct"] > 0)]
    pool = elig if not elig.empty else df
    best = pool.sort_values("IS_sharpe", ascending=False).iloc[0]
    chosen = dict(best[["name", "struct_key", "gate_key", "idx", "tenor"]])
    chosen["eligible"] = not elig.empty
    chosen["IS_sharpe"] = float(best["IS_sharpe"])
    chosen["IS_trades"] = int(best["IS_trades"])
    return chosen


def stage1b():
    t0 = time.time()
    rows = []
    for c in monthly_grid():
        pnl, tr = evaluate(c)
        r = row(c, pnl, tr, ["IS"])
        r["struct_key"], r["gate_key"], r["idx"], r["tenor"] = c["name"].split("|")[1], "all", c["idx"], c["tenor"]
        rows.append(r)
        print(f"  [{time.time()-t0:6.1f}s] {c['name']:<30} IS trades={r['IS_trades']:>4} "
              f"ann={r['IS_ann_ret_pct']:>6}% sharpe={r['IS_sharpe']:>5} maxdd={r['IS_maxdd_pct']:>6}% "
              f"pf={r['IS_pf']} win={r['IS_win_pct']} months={r['IS_months']}", flush=True)
    df_b = pd.DataFrame(rows)
    df_b.to_csv(os.path.join(HERE, "stage1b_is_grid.csv"), index=False)
    df_a = pd.read_csv(os.path.join(HERE, "stage1_is_grid.csv"))
    df_a["tenor"] = "W"
    df = pd.concat([df_a, df_b], ignore_index=True)
    print("\nStage 1 + 1b, top 10 by IS Sharpe:")
    print(df.sort_values("IS_sharpe", ascending=False).head(10)[
        ["name", "IS_trades", "IS_ann_ret_pct", "IS_sharpe", "IS_maxdd_pct", "IS_pf", "IS_win_pct",
         "IS_top2_share"]].to_string(index=False))
    chosen = select(df)
    chosen["n_configs_stage1"] = int(len(df_a))
    chosen["n_configs_stage1b"] = int(len(df_b))
    with open(os.path.join(HERE, "chosen_config.json"), "w") as fh:
        json.dump(chosen, fh, indent=2)
    if not chosen["eligible"]:
        print("\nNO config in stage 1 + 1b meets the IS selection bar.")
    print(f"\nCHOSEN (IS only, stage 1 + 1b): {chosen}")


# --------------------------------------------------------------------------- stage 2

def live_condor_original():
    """Trade P&L of the live rule via the ORIGINAL engine (imported, unmodified):
    BANKNIFTY iron_condor, VRP>=0.05, stop 2x, 1% slippage, Rs5000 risk/trade."""
    import vrp_lab.vrp_backtest as vb  # noqa
    vb.load_spot = functools.lru_cache(None)(vb.load_spot)
    vb.load_options = functools.lru_cache(None)(vb.load_options)
    cfg = dict(date_from="2021-01-01", date_to="2026-09-19", vrp_min=0.05, stop_mult=2.0,
               slippage=1.0, risk_rs=5000.0)
    return vb.simulate("BANKNIFTY", "iron_condor", cfg)


def corr_block(name, a, b):
    out = {}
    for tag, (x, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE), ("FULL", (L.IS_RANGE[0], L.OOS_RANGE[1]))):
        aa = a[(a.index >= x) & (a.index <= z)]
        bb = b[(b.index >= x) & (b.index <= z)]
        j = pd.concat([aa, bb], axis=1).fillna(0.0)
        out[tag] = round(float(j.corr().iloc[0, 1]), 3) if len(j) > 3 else np.nan
    print(f"  corr {name}: {out}")
    return out


def stage2():
    t0 = time.time()
    chosen = json.load(open(os.path.join(HERE, "chosen_config.json")))
    print(f"chosen (from stage 1, IS only): {chosen}")
    tn = chosen.get("tenor", "W")
    cc = make_cfg(chosen["struct_key"], chosen["gate_key"], chosen["idx"], tenor=tn)
    pnl_c, tr_c = evaluate(cc)
    res = [dict(row(cc, pnl_c, tr_c, ["IS", "OOS"]), role="CHOSEN")]
    nbs = neighbours(chosen)
    for c in nbs:
        p, t = evaluate(c)
        res.append(dict(row(c, p, t, ["IS", "OOS"]), role="neighbour"))
    # other index, same struct/gate (robustness, not a parameter neighbour)
    for idx in ("NIFTY", "BANKNIFTY", "BOTH"):
        if idx != chosen["idx"]:
            c = make_cfg(chosen["struct_key"], chosen["gate_key"], idx, tenor=tn)
            p, t = evaluate(c)
            res.append(dict(row(c, p, t, ["IS", "OOS"]), role="other_index"))
    rdf = pd.DataFrame(res)
    cols = ["role", "name"] + [f"{p}_{k}" for p in ("IS", "OOS") for k in
                               ("trades", "ann_ret_pct", "sharpe", "maxdd_pct", "pf", "win_pct",
                                "top2_share", "net_ex_top2")]
    print("\nChosen + neighbours (IS and OOS):")
    print(rdf[cols].to_string(index=False))
    rdf.to_csv(os.path.join(HERE, "stage2_chosen_neighbours.csv"), index=False)

    # ---- transparency: OOS of the full base grid (selection already locked)
    allrows = []
    for c in base_grid() + monthly_grid():
        p, t = evaluate(c)
        allrows.append(row(c, p, t, ["IS", "OOS"]))
    adf = pd.DataFrame(allrows)
    adf.to_csv(os.path.join(HERE, "stage2_full_grid_is_oos.csv"), index=False)
    print("\nFull base grid, IS vs OOS (selection was made on IS only):")
    print(adf[["name", "IS_trades", "IS_sharpe", "IS_ann_ret_pct", "OOS_trades", "OOS_sharpe",
               "OOS_ann_ret_pct", "OOS_maxdd_pct"]].sort_values("IS_sharpe", ascending=False)
          .to_string(index=False))

    # ---- chosen: trades, daily pnl, yearly, concentration
    tr_c.to_csv(os.path.join(HERE, "chosen_trades.csv"), index=False)
    pnl_c.rename("pnl_rs").to_csv(os.path.join(HERE, "chosen_daily_pnl.csv"))
    yr = (pnl_c / L.CAPITAL * 100).groupby(pnl_c.index.str[:4]).sum().round(2)
    print(f"\nChosen yearly return % of capital (2% max-loss risk per trade): {yr.to_dict()}")
    if len(tr_c):
        print("\nChosen top-5 / bottom-5 trades:")
        cols_t = ["sym", "entry_date", "exit_date", "reason", "legs", "cash_u", "maxloss", "net", "R"]
        print(tr_c.nlargest(5, "net")[cols_t].to_string(index=False))
        print(tr_c.nsmallest(5, "net")[cols_t].to_string(index=False))
        for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
            t = tr_c[(tr_c.entry_date >= a) & (tr_c.entry_date <= z)]
            if len(t):
                srt = t["net"].sort_values(ascending=False)
                print(f"  {tag}: n={len(t)} net={srt.sum():,.0f}  ex-top1={srt.iloc[1:].sum():,.0f}  "
                      f"ex-top2={srt.iloc[2:].sum():,.0f}  ex-top5={srt.iloc[5:].sum():,.0f}  "
                      f"worst={srt.iloc[-1]:,.0f}  missing-price-days={int(t['missing'].sum())}")

    # ---- correlation with the live BANKNIFTY VRP condor
    print("\nCorrelation with the live BANKNIFTY VRP condor:")
    rep_cfg = make_cfg("dc16_05", "all", "BANKNIFTY")
    rep_cfg.update(struct="sdcondor", gate="vrp", short_sd=1.0, wing_add_sd=0.5, vrp_min=0.05,
                   stop_mult=2.0, name="BANKNIFTY|sdcondor(1.0/+0.5)|vrp>=0.05 (replica, t+1 fills)")
    p_rep, t_rep = evaluate(rep_cfg)
    rr = row(rep_cfg, p_rep, t_rep, ["IS", "OOS"])
    print("  replica stats:", {k: v for k, v in rr.items() if k.split("_")[0] in ("IS", "OOS") and
                               k.split("_", 1)[1] in ("trades", "ann_ret_pct", "sharpe", "maxdd_pct")})
    c_daily = corr_block("daily, chosen vs replica", pnl_c, p_rep)
    wk = lambda s: s.groupby(pd.to_datetime(s.index).to_period("W").astype(str)).sum()
    c_week = corr_block("weekly, chosen vs replica", wk(pnl_c), wk(p_rep))
    mo = lambda s: s.groupby(s.index.str[:7]).sum()
    try:
        orig = live_condor_original()
        o = orig.groupby(orig["exit_date"].str[:7])["net"].sum()
        o.index.name = None
        c_mon_orig = corr_block("monthly, chosen vs ORIGINAL vrp_backtest condor", mo(pnl_c), o)
    except Exception as ex:                       # pragma: no cover
        print("  original engine failed:", ex)
        c_mon_orig = None
    c_mon_rep = corr_block("monthly, chosen vs replica", mo(pnl_c), mo(p_rep))
    # combined book (equal risk) vs replica alone
    for tag, (a, z) in (("IS", L.IS_RANGE), ("OOS", L.OOS_RANGE)):
        comb = (pnl_c + p_rep)
        s_c = L.period_stats(comb, None, a, z)
        s_r = L.period_stats(p_rep, None, a, z)
        print(f"  {tag}: replica alone sharpe={s_r['sharpe']} ann={s_r['ann_ret_pct']}% | "
              f"replica+chosen sharpe={s_c['sharpe']} ann={s_c['ann_ret_pct']}% maxdd={s_c['maxdd_pct']}%")
    summ = dict(chosen=chosen, corr_daily=c_daily, corr_weekly=c_week, corr_monthly_replica=c_mon_rep,
                corr_monthly_original=c_mon_orig, n_neighbours=len(nbs),
                n_configs_stage2=len(nbs) + 2 + 1)
    with open(os.path.join(HERE, "stage2_summary.json"), "w") as fh:
        json.dump(summ, fh, indent=2, default=str)
    print(f"\n[stage 2 done in {time.time()-t0:.0f}s]")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["1", "1b", "2"])
    a = ap.parse_args()
    {"1": stage1, "1b": stage1b, "2": stage2}[a.stage]()
