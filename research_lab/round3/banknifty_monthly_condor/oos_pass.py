"""oos_pass.py -- the ONE out-of-sample pass (pre-registered in prereg.json).
ai_assisted: true

  * all 40 configs on OOS 2024-01-01..2026-09-18 at 1% and 2% slippage (reported, not used
    for selection)
  * own bar for the primary (pre-registered selection) and the secondary designated in
    prereg_addendum.json before this pass; baseline = live rule on monthly expiries
  * sensitivities (t+1 entry, one-leg exposure margin, paper sizing) for those three, IS + OOS
  * files: oos_results.csv, trades.csv (primary), trades_secondary.csv, trades_baseline.csv,
    trades_all_configs.csv, monthly.csv, yearly.csv, sensitivities.csv, oos_pass.out (stdout)

  --dry : runs every code path on the IS window only (no 2024+ data) to test the reporting.
"""
import json
import sys

import numpy as np
import pandas as pd

import bmc_engine as E
import bmc_lib as L
import configs

DRY = "--dry" in sys.argv
IS_FROM, IS_LAST = "2021-01-01", "2023-12-29"
OOS_FROM, OOS_LAST = ("2022-01-01", "2023-12-29") if DRY else ("2024-01-01", "2026-09-18")
PFX = "dry_" if DRY else ""

sel = json.load(open("selection.json"))
add = json.load(open("prereg_addendum.json"))
PRIMARY, SECONDARY, BASE = sel["selected"], add["secondary_designation"], configs.BASELINE
KEY = [PRIMARY, SECONDARY, BASE]
GRID = configs.grid()

datas = {s: L.MonthlyData(s) for s in ("BANKNIFTY", "NIFTY")}
if DRY:
    for D in datas.values():
        D.dates = [d for d in D.dates if d <= IS_LAST]


def leg_liquidity(tr):
    """min volume (lots) and min OI (lots) over the 4 legs on the entry day."""
    mv, mo = [], []
    for _, r in tr.iterrows():
        D = datas[r["symbol"]]
        vols, ois = [], []
        for part in r["legs"].split(";"):
            o = 0 if part[1] == "C" else 1
            k = float(part[2:].split("@")[0])
            lg = D.leg(r["entry_date"], r["expiry"], k, o)
            if lg is None:
                continue
            vols.append(lg[1])
            ois.append(lg[2] / r["lot_size"])
        mv.append(min(vols) if vols else np.nan)
        mo.append(min(ois) if ois else np.nan)
    return tr.assign(min_leg_vol_lots=mv, min_leg_oi_lots=mo)


def one(cid, d_from, d_last, slip, label, **kw):
    tr, eq, meta = E.run(datas, GRID[cid], d_from, d_last, slip, end_label=label, **kw)
    return tr, eq, meta, E.stats(tr, eq, d_from, d_last)


# ------------------------------------------------------------------ 1. all configs, OOS
is_res = pd.read_csv("is_results.csv").set_index("config")
rows, all_tr, keep = [], [], {}
for cid in GRID:
    r = {"config": cid}
    for slip in (1.0, 2.0):
        tr, eq, meta, st = one(cid, OOS_FROM, OOS_LAST, slip, "data_end")
        if not tr.empty:
            all_tr.append(tr.assign(config=cid, slippage=slip, split="OOS"))
        if slip == 1.0:
            keep[cid] = (tr, eq, meta, st)
            y = st["years"]
            r.update(trades=st["trades"], win=st["win"], pf=st["pf"], net=st["net"],
                     max_dd=st["max_dd"], worst_month=st["worst_month"], worst_trade=st["worst_trade"],
                     months_pos_pct=st["months_pos_pct"], months_pos_all_pct=st["months_pos_all_pct"],
                     stops=st["stops"], peak_margin=meta["peak_margin"], max_open=meta["max_open"],
                     skips=json.dumps(meta["skips"]))
            for yy in range(int(OOS_FROM[:4]), int(OOS_LAST[:4]) + 1):
                r[f"net_{yy}"] = y.get(str(yy), {}).get("net", 0.0)
        else:
            r["net_2pct"] = st["net"]
    r["IS_score"] = is_res.loc[cid, "score"]
    r["IS_net"] = is_res.loc[cid, "net"]
    r["IS_eligible"] = bool(is_res.loc[cid, "eligible"])
    rows.append(r)
oos = pd.DataFrame(rows)
oos.to_csv(PFX + "oos_results.csv", index=False)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)
print("=" * 120)
print(f"OUT-OF-SAMPLE {OOS_FROM}..{OOS_LAST}  (1% slippage unless noted; Rs at the Rs2L sizing)")
print("=" * 120)
ycols = [c for c in oos.columns if c.startswith("net_20")]
show = ["config", "IS_eligible", "IS_score", "IS_net", "trades", "win", "pf", "net", "net_2pct", "max_dd",
        "worst_month", "worst_trade", "months_pos_pct"] + ycols + ["max_open", "peak_margin"]
print(oos[show].round(2).to_string(index=False))
rk = oos[["IS_score", "net"]].rank()
print(f"\nSpearman rank corr (IS score vs OOS net) over 40 configs: {rk.corr().iloc[0, 1]:.2f}")
print("OOS net > 0 at 1%:", int((oos["net"] > 0).sum()), "/ 40 ;  among the 5 IS-eligible:",
      int((oos.loc[oos["IS_eligible"], "net"] > 0).sum()), "/", int(oos["IS_eligible"].sum()))


# ------------------------------------------------------------------ 2. own bar
def bar(cid):
    o = oos.set_index("config").loc[cid]
    yrs_oos = [c for c in ycols]
    years_span = (pd.Timestamp(OOS_LAST) - pd.Timestamp(OOS_FROM)).days / 365.25
    checks = {
        "B1 OOS net>0 at 2% slippage": o["net_2pct"] > 0,
        "B2 win>=65%": o["win"] >= 65.0,
        "B3 PF>=1.3": o["pf"] >= 1.3,
        "B4 every OOS calendar year >=0": all(o[c] >= 0 for c in yrs_oos),
        "B5 max DD >= -Rs40k": o["max_dd"] >= -40_000,
        "B6 trades>=20": o["trades"] >= 20,
        "B7 net >= 7%/yr of Rs2L": o["net"] >= 0.07 * E.CAPITAL * years_span,
    }
    return checks, all(checks.values())


print("\n" + "=" * 120)
print("OWN BAR (pre-registered) ")
print("=" * 120)
bars = {}
for cid in KEY:
    checks, ok = bar(cid)
    bars[cid] = (checks, ok)
    tag = {PRIMARY: "PRIMARY (pre-registered selection)", SECONDARY: "SECONDARY (BANKNIFTY-only, designated pre-OOS)",
           BASE: "BASELINE (live rule on monthly expiries)"}[cid]
    print(f"{cid:14s} {tag}: {'PASS' if ok else 'FAIL'}")
    for k, v in checks.items():
        print(f"     {'ok ' if v else 'NO '} {k}")

# ------------------------------------------------------------------ 3. full-period key configs
full = {}
for cid in KEY:
    tri, eqi, mi, sti = one(cid, IS_FROM, IS_LAST, 1.0, "split_end")
    tro, eqo, mo, sto = keep[cid]
    tr = pd.concat([tri.assign(split="IS"), tro.assign(split="OOS")], ignore_index=True)
    eqo2 = eqo + (eqi.iloc[-1] if len(eqi) else 0.0)
    eq = pd.concat([eqi, eqo2])
    full[cid] = (tr, eq, sti, sto, mi, mo)
    tr = leg_liquidity(tr)
    full[cid] = (tr, eq, sti, sto, mi, mo)
cols = ["split", "symbol", "entry_date", "exit_date", "expiry", "window", "dte_entry", "lots", "lot_size", "units",
        "net", "reason", "gross", "charges", "credit", "width", "max_loss", "margin", "legs", "spot_entry",
        "spot_exit", "settle_src", "iv", "rv", "vrp", "min_leg_vol_lots", "min_leg_oi_lots", "missing_marks"]
full[PRIMARY][0][cols].to_csv(PFX + "trades.csv", index=False)
full[SECONDARY][0][cols].to_csv(PFX + "trades_secondary.csv", index=False)
full[BASE][0][cols].to_csv(PFX + "trades_baseline.csv", index=False)
is_all = pd.read_csv("is_trades_all.csv")
pd.concat([is_all] + all_tr, ignore_index=True).to_csv(PFX + "trades_all_configs.csv", index=False)

# monthly + yearly
mon_rows, yr_rows = [], []
months = pd.period_range(IS_FROM[:7], OOS_LAST[:7], freq="M").astype(str)
for cid in KEY:
    tr = full[cid][0]
    m = tr.groupby(tr["exit_date"].str[:7])["net"].agg(["sum", "count"])
    for mm in months:
        mon_rows.append(dict(config=cid, month=mm, net=float(m["sum"].get(mm, 0.0)),
                             trades=int(m["count"].get(mm, 0))))
    for y, g in tr.groupby(tr["exit_date"].str[:4]):
        note = "partial: entries from late Jan (RV warm-up)" if y == "2021" else \
            ("partial: to 2026-09-18 (data end)" if y == "2026" else "")
        mm = g.groupby(g["exit_date"].str[:7])["net"].sum()
        yr_rows.append(dict(config=cid, year=y, trades=len(g), win=round(100 * (g["net"] > 0).mean(), 1),
                            net=float(g["net"].sum()), end_value_on_2L=E.CAPITAL + float(g["net"].sum()),
                            pos_months=int((mm > 0).sum()), neg_months=int((mm < 0).sum()),
                            worst_month=float(mm.min()), worst_trade=float(g["net"].min()), note=note))
pd.DataFrame(mon_rows).to_csv(PFX + "monthly.csv", index=False)
yr = pd.DataFrame(yr_rows)
yr.to_csv(PFX + "yearly.csv", index=False)
print("\n" + "=" * 120)
print("YEARLY (calendar year of exit; Rs2L + that year's net, not compounded; 1% slippage)")
print("=" * 120)
print(yr.to_string(index=False))

print("\n" + "=" * 120)
print("KEY CONFIGS: IS vs OOS (1%)")
print("=" * 120)
for cid in KEY:
    tr, eq, sti, sto, mi, mo = full[cid]
    stf = E.stats(tr, eq, IS_FROM, OOS_LAST)
    for nm, st, mt in (("IS", sti, mi), ("OOS", sto, mo), ("FULL", stf, None)):
        print(f"{cid:14s} {nm:4s} trades {st['trades']:3d} win {st['win']:5.1f} pf {st['pf']:5.2f} net {st['net']:9,.0f} "
              f"ret {st['return_pct']:6.1f}% maxDD {st['max_dd']:9,.0f} worst_month {st['worst_month']:9,.0f} "
              f"worst_trade {st['worst_trade']:9,.0f} months+ {st['months_pos_pct']:5.1f}% (all-months {st['months_pos_all_pct']:5.1f}%) "
              f"stops {st['stops']}" + (f"  peak_margin {mt['peak_margin']:,.0f} max_open {mt['max_open']} skips {mt['skips']}" if mt else ""))
    print(f"{'':14s} exit reasons: {tr['reason'].value_counts().to_dict()}  "
          f"entry-leg liquidity: min vol (lots) median {tr['min_leg_vol_lots'].median():,.0f} / min {tr['min_leg_vol_lots'].min():,.0f}, "
          f"min OI (lots) median {tr['min_leg_oi_lots'].median():,.0f} / min {tr['min_leg_oi_lots'].min():,.0f}")
    w = tr[tr["net"] > 0]["net"]
    lo = tr[tr["net"] <= 0]["net"]
    print(f"{'':14s} avg win {w.mean():,.0f}  avg loss {lo.mean():,.0f}  largest win {w.max():,.0f}  "
          f"largest loss {lo.min():,.0f}  by window: {tr.groupby('window')['net'].agg(['count', 'sum']).to_dict('index')}")

# ------------------------------------------------------------------ 4. sensitivities
print("\n" + "=" * 120)
print("SENSITIVITIES (pre-registered; not used for selection)")
print("=" * 120)
srows = []
for cid in KEY:
    for nm, kw in (("base", {}), ("t_plus_1", dict(entry_lag=1)), ("exposure_one_leg", dict(exposure_legs=1)),
                   ("paper_sizing", dict(sizing="paper")), ("slippage_2pct", None)):
        for split, (a, b, lab) in (("IS", (IS_FROM, IS_LAST, "split_end")), ("OOS", (OOS_FROM, OOS_LAST, "data_end"))):
            if kw is None:
                tr, eq, meta, st = one(cid, a, b, 2.0, lab)
            else:
                tr, eq, meta, st = one(cid, a, b, 1.0, lab, **kw)
            srows.append(dict(config=cid, variant=nm, split=split, trades=st["trades"], win=st["win"], pf=st["pf"],
                              net=st["net"], max_dd=st["max_dd"], worst_month=st["worst_month"],
                              worst_trade=st["worst_trade"], max_open=meta["max_open"],
                              peak_margin=round(meta["peak_margin"], 0)))
sens = pd.DataFrame(srows)
sens.to_csv(PFX + "sensitivities.csv", index=False)
print(sens.to_string(index=False))
print("\ndone")
