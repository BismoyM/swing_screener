"""
run_all.py -- every pre-registered portfolio configuration, run once (prereg.json).  ai_assisted: true
Needs momentum_runs.pkl (momentum_series.py). Writes CSVs + results.pkl into this folder only.
  cd research_lab/round3/portfolio
  HOME=/root/Bismoy_new/bismoy PYTHONDONTWRITEBYTECODE=1 ../../../venv/bin/python3 -B run_all.py
"""
import os
import pickle
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import condor_engine as ce      # noqa: E402
import portfolio_engine as pe   # noqa: E402

T0 = time.time()
END = "2026-09-19"              # options data end 2026-09-18 (exclusive bound)
W3 = ("2023-11", "2026-09")


def say(*a):
    print(f"[{time.time() - T0:6.1f}s]", *a, flush=True)


M = pickle.load(open(os.path.join(HERE, "momentum_runs.pkl"), "rb"))
MONTH_END = M["month_end"]
MOMS = {k: pe.Mom(v["mon"], MONTH_END, v["cost"]) for k, v in M["runs"].items() if k != "check_pitfo_020_nofix"}
PK = {}
for k, v in M["runs"].items():
    if v.get("pk") is not None:
        PK[k] = {(m, s): r for m, s, r in v["pk"][["month", "symbol", "ret"]].itertuples(index=False)}
data = ce.CondorData("BANKNIFTY")
say("data loaded")


# ------------------------------------------------------------------------------------------- helpers
def mom_trades_window(var, a_m, b_m, rebase_from=None):
    """Momentum round trips whose exit falls in months a_m..b_m. Return from the actual purchase, or from the
    window start for positions bought before `rebase_from` (a portfolio that starts mid-way buys them then)."""
    run = M["runs"].get(var)
    if run is None or run.get("tr") is None:
        return None
    tr, pk, cost = run["tr"], PK[var], run["cost"]
    rows = []
    for t in tr.itertuples():
        xm = str(pd.Timestamp(t.exit).to_period("M"))
        if not (a_m <= xm <= b_m):
            continue
        m0 = pe.month_add(str(pd.Timestamp(t.entry).to_period("M")))
        first = max(m0, rebase_from) if rebase_from is not None else m0
        g = 1.0
        for m in pe.months_between(first, xm):
            g *= 1 + pk.get((m, t.symbol), 0.0)
        r = g - 1
        nr = (1 + r) * (1 - cost) / (1 + cost) - 1
        rows.append(dict(symbol=t.symbol, entry=str(pd.Timestamp(t.entry).date()), exit=str(pd.Timestamp(t.exit).date()),
                         exit_month=xm, rebased=first > m0, ret=r, net_ret=nr, win=nr > 0))
    return pd.DataFrame(rows, columns=["symbol", "entry", "exit", "exit_month", "rebased", "ret", "net_ret", "win"])


def check_pk_products():
    tr, pk = M["runs"]["base"]["tr"], PK["base"]
    err = []
    for t in tr.itertuples():
        m0 = pe.month_add(str(pd.Timestamp(t.entry).to_period("M")))
        xm = str(pd.Timestamp(t.exit).to_period("M"))
        g = 1.0
        for m in pe.months_between(m0, xm):
            g *= 1 + pk.get((m, t.symbol), 0.0)
        err.append(abs((g - 1) - t.ret))
    return float(np.max(err)), len(err)


CONDOR_CACHE = {}


def get_condor(pid, mode, momvar, margin, slip):
    spec = pe.SPECS[pid]
    if spec["fc"] == 0 and spec["kind"] != "pot":
        return pd.DataFrame(), pd.DataFrame(), None
    mkey = momvar if spec["kind"] in ("pot", "sep_idle") else "-"
    key = (pid, mode, mkey, margin, slip)
    if key not in CONDOR_CACHE:
        periods = pe.calendar_periods() if mode == "cal" else pe.three_year_periods()
        start = "2021-01-01" if mode == "cal" else "2023-11-01"
        CONDOR_CACHE[key] = pe.condor_run(data, spec, MOMS[momvar], periods, start, END, margin_model=margin,
                                          slippage=slip)
    return CONDOR_CACHE[key]


def month_stats(recs):
    nets = np.array([r["net"] for r in recs])
    rets = np.array([r["net"] / r["V_start"] if r["V_start"] else 0.0 for r in recs])
    i = int(np.argmin(rets)) if len(rets) else 0
    return nets, rets, i


def evaluate(pid, momvar="base", margin="conservative", slip=1.0, cash_yield=0.0, want_daily=True):
    spec = pe.SPECS[pid]
    mom = MOMS[momvar]
    has_mom_detail = M["runs"].get(momvar, {}).get("dly") is not None
    out = dict(pid=pid, momvar=momvar, margin=margin, slip=slip, cash_yield=cash_yield)
    # ---------------- calendar years
    ctr, csk, cdl = get_condor(pid, "cal", momvar, margin, slip)
    cp = pe.cpnl_by_month(ctr)
    years = []
    allm = []
    for (a, b, v0) in pe.calendar_periods():
        recs = pe.roll(spec, mom, [(a, b, v0)], cp, cash_yield=cash_yield)
        allm += recs
        y = a[:4]
        nets, rets, iw = month_stats(recs)
        V_end = recs[-1]["V_end"]
        mt = mom_trades_window(momvar, a, b) if spec["fm"] > 0 else None
        if spec["fm"] > 0 and mt is None:
            mtr = mwin = np.nan
        else:
            mtr = 0 if mt is None else len(mt)
            mwin = 0 if mt is None else int(mt["win"].sum())
        if len(ctr):
            cy = ctr[ctr["exit_date"].str[:4] == y]
            ctn, cwn = len(cy), int((cy["net"] > 0).sum())
        else:
            ctn = cwn = 0
        if len(csk):
            sky = csk[(csk["date"].str[:4] == y) & (csk["why"].str.startswith("1 lot"))]
            nsk = len(sky)
        else:
            nsk = 0
        picks = sum(mom.picks.get(r["month"], 0) for r in recs) if spec["fm"] > 0 else 0
        pup = sum(mom.winners.get(r["month"], 0) for r in recs) if spec["fm"] > 0 else 0
        mdd_m = pe.maxdd([r["V_end"] for r in recs], v0)
        mdd_d = np.nan
        if want_daily and (has_mom_detail or spec["fm"] == 0):
            dv = pe.daily_values(spec, mom, recs, M["runs"][momvar]["dly"] if spec["fm"] > 0 else None,
                                 cdl, f"{y}-01-01")
            mdd_d = pe.maxdd(dv.values, v0)
        trades = (mtr if np.isfinite(mtr) else 0) + ctn
        wins = (mwin if np.isfinite(mwin) else 0) + cwn
        active = sum(1 for r in recs if (spec["fm"] > 0 and r["risk_on"]) or r["con_pnl"] != 0)
        coverage = sum(1 for r in recs if r["month"] in mom.ret) if spec["fm"] > 0 else len(recs)
        years.append(dict(year=y, months=len(recs), mom_months_covered=coverage, trades=trades if np.isfinite(mtr) else np.nan,
                          wins=wins if np.isfinite(mtr) else np.nan,
                          win_pct=(100 * wins / trades if trades else np.nan) if np.isfinite(mtr) else np.nan,
                          mom_trades=mtr, mom_wins=mwin, condor_trades=ctn, condor_wins=cwn,
                          condor_skipped_margin=nsk, picks=picks, picks_up=pup,
                          mom_pnl=sum(r["mom_pnl"] for r in recs), condor_pnl=sum(r["con_pnl"] for r in recs),
                          yield_pnl=sum(r["yield_pnl"] for r in recs), net=V_end - v0, end_value=V_end,
                          pos_months=int((nets > 0).sum()), active_months=active,
                          worst_month_pct=100 * float(rets[iw]), worst_month_rs=float(nets[iw]),
                          worst_month=recs[iw]["month"], maxdd_month_end=100 * mdd_m,
                          maxdd_daily=100 * mdd_d if np.isfinite(mdd_d) else np.nan))
    out["years"] = pd.DataFrame(years)
    out["cal_months"] = pd.DataFrame(allm)
    out["cal_condor_trades"] = ctr
    out["cal_condor_skipped"] = csk
    # ---------------- 3-year window (Rs2L at 2023-10-31 close, compounding, split restored each January)
    periods3 = pe.three_year_periods()
    ttr, tsk, tdl = get_condor(pid, "3y", momvar, margin, slip)
    cp3 = pe.cpnl_by_month(ttr)
    recs = pe.roll(spec, mom, periods3, cp3, cash_yield=cash_yield)
    mt = mom_trades_window(momvar, *W3, rebase_from=W3[0]) if spec["fm"] > 0 else None
    rows = []
    for r in recs:
        m = r["month"]
        mtm = mt[mt["exit_month"] == m] if mt is not None else None
        ctm = ttr[ttr["exit_date"].str[:7] == m] if len(ttr) else None
        mtn = 0 if mtm is None else len(mtm)
        mwn = 0 if mtm is None else int(mtm["win"].sum())
        ctn = 0 if ctm is None else len(ctm)
        cwn = 0 if ctm is None else int((ctm["net"] > 0).sum())
        held = mom.picks.get(m, 0) if (spec["fm"] > 0 and r["risk_on"]) else 0
        up = mom.winners.get(m, 0) if held else 0
        rows.append(dict(month=m, trades_closed=mtn + ctn, winning_trades=mwn + cwn, mom_trades_closed=mtn,
                         mom_trades_won=mwn, condor_trades=ctn, condor_wins=cwn, mom_positions_held=held,
                         mom_positions_up=up, momentum_rs=r["mom_pnl"], condor_rs=r["con_pnl"],
                         cash_yield_rs=r["yield_pnl"], net_rs=r["net"], ret_pct=100 * r["net"] / r["V_start"],
                         running_value=r["V_end"], risk_on=r["risk_on"]))
    tab = pd.DataFrame(rows)
    nets, rets, iw = month_stats(recs)
    mdd_m = pe.maxdd([r["V_end"] for r in recs], pe.CAP)
    mdd_d = np.nan
    if want_daily and (has_mom_detail or spec["fm"] == 0):
        dv = pe.daily_values(spec, mom, recs, M["runs"][momvar]["dly"] if spec["fm"] > 0 else None, tdl,
                             "2023-11-01")
        mdd_d = pe.maxdd(dv.values, pe.CAP)
        out["daily3"] = dv
    n_tr = int(tab["trades_closed"].sum())
    n_w = int(tab["winning_trades"].sum())
    endv = recs[-1]["V_end"]
    active = int(((tab["mom_positions_held"] > 0) | (tab["condor_rs"] != 0)).sum())
    pos = int((tab["net_rs"] > 0).sum())
    valid = mt is not None or spec["fm"] == 0
    out["w3"] = dict(months=len(tab), trades=n_tr if valid else np.nan, wins=n_w if valid else np.nan,
                     win_pct=(100 * n_w / n_tr if n_tr else np.nan) if valid else np.nan,
                     mom_trades=int(tab["mom_trades_closed"].sum()), mom_wins=int(tab["mom_trades_won"].sum()),
                     condor_trades=int(tab["condor_trades"].sum()), condor_wins=int(tab["condor_wins"].sum()),
                     pos_months=pos, pos_months_pct=100 * pos / len(tab), active_months=active,
                     pos_active_pct=100 * pos / active if active else np.nan, end_value=endv,
                     cagr=100 * ((endv / pe.CAP) ** (12 / len(tab)) - 1), worst_month_pct=100 * float(rets[iw]),
                     worst_month_rs=float(nets[iw]), worst_month=recs[iw]["month"], maxdd_month_end=100 * mdd_m,
                     maxdd_daily=100 * mdd_d if np.isfinite(mdd_d) else np.nan,
                     condor_skipped_margin=int((tsk["why"].str.startswith("1 lot")).sum()) if len(tsk) else 0,
                     mom_trades_valid=mt is not None or spec["fm"] == 0)
    out["w3_table"] = tab
    out["w3_condor_trades"] = ttr
    out["w3_condor_skipped"] = tsk
    out["w3_mom_trades"] = mt
    # ---------------- pooled calendar-year stats 2021..2026
    Ydf = out["years"]
    out["pool"] = dict(trades=Ydf["trades"].sum(min_count=1), wins=Ydf["wins"].sum(min_count=1),
                       win_pct=100 * Ydf["wins"].sum() / Ydf["trades"].sum() if Ydf["trades"].notna().all() and Ydf["trades"].sum() else np.nan,
                       profitable_years=int((Ydf["net"] > 0).sum()), years=len(Ydf),
                       avg_net=float(Ydf["net"].mean()), min_net=float(Ydf["net"].min()),
                       pos_months_pct=100 * float((out["cal_months"]["net"] > 0).mean()),
                       win_pct_2124=_wp(Ydf, ["2021", "2022", "2023"]), win_pct_2426=_wp(Ydf, ["2024", "2025", "2026"]),
                       win_pct_2526=_wp(Ydf, ["2025", "2026"]),
                       net_2526=float(Ydf[Ydf["year"].isin(["2025", "2026"])]["net"].sum()))
    return out


def _wp(Ydf, ys):
    x = Ydf[Ydf["year"].isin(ys)]
    if x["trades"].isna().any() or x["trades"].sum() == 0:
        return np.nan
    return 100 * x["wins"].sum() / x["trades"].sum()


# ------------------------------------------------------------------------------------------- runs
e, n = check_pk_products()
say(f"momentum trade return == product of monthly pick returns: max abs err {e:.2e} over {n} trades")

RESULTS = {}
CONFIGS = []
for pid in pe.SPECS:
    CONFIGS.append((pid, "base", "conservative", 1.0, 0.0, "BASE"))
for pid in ("P2", "P3", "P4", "P5"):
    CONFIGS.append((pid, "base", "light", 1.0, 0.0, "S2 light margin"))
for pid in ("P1", "P3", "P4", "P5"):
    for mv in ("pit150", "panel"):
        CONFIGS.append((pid, mv, "conservative", 1.0, 0.0, f"S1 momentum universe {mv}"))
    CONFIGS.append((pid, "cost020", "conservative", 1.0, 0.0, "S3 momentum cost 0.20%"))
CONFIGS.append(("P1", "int20k", "conservative", 1.0, 0.0, "S4 integer shares (Rs20k slots)"))
for pid in ("P3", "P5"):
    CONFIGS.append((pid, "int10k", "conservative", 1.0, 0.0, "S4 integer shares (Rs10k slots)"))
for pid in pe.SPECS:
    CONFIGS.append((pid, "base", "conservative", 1.0, 0.06, "S5 idle cash earns 6%"))
for pid in ("P2", "P3", "P4", "P5"):
    CONFIGS.append((pid, "base", "conservative", 2.0, 0.0, "S6 condor slippage 2%"))

for (pid, mv, mg, sl, cy, label) in CONFIGS:
    key = (pid, mv, mg, sl, cy)
    RESULTS[key] = evaluate(pid, mv, mg, sl, cy, want_daily=(mv != "panel"))
    RESULTS[key]["label"] = label
    w = RESULTS[key]["w3"]
    yv = RESULTS[key]["years"].set_index("year")["end_value"].round(-2).astype(int).to_dict()
    say(f"{label:34s} {pid} | years {yv} | 3y end {w['end_value']:,.0f} win {w['win_pct']:.1f}% "
        f"pos {w['pos_months_pct']:.0f}% ddM {w['maxdd_month_end']:.1f}% ddD {w['maxdd_daily']:.1f}%")

# ------------------------------------------------------------------------------------------- condor reconciliation
ref, _, _ = ce.run(data, "2021-01-01", "2026-11-01", risk_rs=15000)
fixes, _, _ = ce.run(data, "2021-01-01", END, risk_rs=15000, settle_src="fsp", vol_screen=True, ex_stt=True)
reallot, _, _ = ce.run(data, "2021-01-01", END, risk_rs=15000, settle_src="fsp", vol_screen=True, ex_stt=True,
                       lot_mode="real")
slip2_ref, _, _ = ce.run(data, "2021-01-01", "2026-11-01", risk_rs=15000, slippage=2.0)
rec = []
for name, t in (("C0 original simulate (lot 25, panel settle, Rs15k, no margin)", ref),
                ("+ FSP settle, traded-leg screen, exercise STT (lot 25)", fixes),
                ("+ real lot sizes (Rs15k target, no margin cap)", reallot),
                ("P2 portfolio (real lots, conservative margin cap on Rs2L)", RESULTS[("P2", "base", "conservative", 1.0, 0.0)]["cal_condor_trades"]),
                ("P2 portfolio, light margin", RESULTS[("P2", "base", "light", 1.0, 0.0)]["cal_condor_trades"]),
                ("C0 at 2% slippage", slip2_ref)):
    tt = t.copy()
    tt["year"] = tt["exit_date"].str[:4]
    for y, g in tt.groupby("year"):
        rec.append(dict(variant=name, year=y, trades=len(g), win_pct=round(100 * (g["net"] > 0).mean(), 1),
                        net=float(g["net"].sum()), median_units=float(g["units"].median()),
                        worst_trade=float(g["net"].min())))
    rec.append(dict(variant=name, year="all", trades=len(tt), win_pct=round(100 * (tt["net"] > 0).mean(), 1),
                    net=float(tt["net"].sum()), median_units=float(tt["units"].median()),
                    worst_trade=float(tt["net"].min())))
RECON = pd.DataFrame(rec)
say("condor reconciliation:\n" + RECON.pivot(index="variant", columns="year", values="net").round(0).to_string())
# trade-level differences caused by the data fixes only
a = ref.set_index("entry_date")
b = fixes.set_index("entry_date")
diff = a[["expiry", "reason", "net", "legs"]].join(b[["expiry", "reason", "net", "legs", "settle_used"]],
                                                    lsuffix="_c0", rsuffix="_fix", how="outer")
diff["delta"] = diff["net_fix"] - diff["net_c0"]
DIFF = diff[(diff["delta"].abs() > 0.5) | diff["delta"].isna()].reset_index()

# ------------------------------------------------------------------------------------------- write CSVs
base = {pid: RESULTS[(pid, "base", "conservative", 1.0, 0.0)] for pid in pe.SPECS}
ref.to_csv(os.path.join(HERE, "condor_trades_reference_C0.csv"), index=False)
DIFF.to_csv(os.path.join(HERE, "condor_fix_differences.csv"), index=False)
RECON.to_csv(os.path.join(HERE, "condor_reconciliation_by_year.csv"), index=False)
ct = []
for key, r in RESULTS.items():
    pid, mv, mg, sl, cy = key
    if cy != 0.0 or mv not in ("base",) and pe.SPECS[pid]["kind"] not in ("pot", "sep_idle"):
        continue
    for mode, t in (("calendar", r["cal_condor_trades"]), ("3y", r["w3_condor_trades"])):
        if t is None or len(t) == 0:
            continue
        x = t.copy()
        x.insert(0, "mode", mode)
        x.insert(0, "slippage", sl)
        x.insert(0, "margin_model", mg)
        x.insert(0, "momentum_variant", mv)
        x.insert(0, "portfolio", pid)
        ct.append(x)
CT = pd.concat(ct, ignore_index=True).drop_duplicates(subset=["portfolio", "momentum_variant", "margin_model",
                                                               "slippage", "mode", "entry_date"])
CT.to_csv(os.path.join(HERE, "condor_trades_by_portfolio.csv"), index=False)
sk = []
for key, r in RESULTS.items():
    pid, mv, mg, sl, cy = key
    if mv != "base" or cy != 0.0:
        continue
    for mode, t in (("calendar", r["cal_condor_skipped"]), ("3y", r["w3_condor_skipped"])):
        if t is None or len(t) == 0:
            continue
        x = t.copy()
        x.insert(0, "mode", mode)
        x.insert(0, "slippage", sl)
        x.insert(0, "margin_model", mg)
        x.insert(0, "portfolio", pid)
        sk.append(x)
if sk:
    pd.concat(sk, ignore_index=True).to_csv(os.path.join(HERE, "condor_skipped_signals.csv"), index=False)

mb = M["runs"]["base"]["mon"].copy()
mb = mb[mb.index >= "2021-01"]
mb["value_on_2L_continuous"] = (pe.CAP * (1 + mb["ret"]).cumprod()).round(0)
mb.to_csv(os.path.join(HERE, "momentum_monthly_base.csv"))
mtb = mom_trades_window("base", "2021-01", "2026-10")
mtb.to_csv(os.path.join(HERE, "momentum_trades_base.csv"), index=False)

yr = []
for key, r in RESULTS.items():
    pid, mv, mg, sl, cy = key
    y = r["years"].copy()
    y.insert(0, "label", r["label"])
    y.insert(1, "portfolio", pid)
    y.insert(2, "momentum_variant", mv)
    y.insert(3, "margin_model", mg)
    y.insert(4, "condor_slippage_pct", sl)
    y.insert(5, "cash_yield", cy)
    yr.append(y)
pd.concat(yr, ignore_index=True).round(2).to_csv(os.path.join(HERE, "portfolio_yearly_all_configs.csv"), index=False)

mt = []
for pid, r in base.items():
    t = r["w3_table"].copy()
    t.insert(0, "portfolio", pid)
    mt.append(t)
pd.concat(mt, ignore_index=True).round(2).to_csv(os.path.join(HERE, "portfolio_monthly_last3y.csv"), index=False)

sm = []
for key, r in RESULTS.items():
    pid, mv, mg, sl, cy = key
    row = dict(label=r["label"], portfolio=pid, momentum_variant=mv, margin_model=mg, condor_slippage_pct=sl,
               cash_yield=cy)
    row.update({f"w3_{k}": v for k, v in r["w3"].items()})
    row.update({f"y2021_26_{k}": v for k, v in r["pool"].items()})
    for _, yy in r["years"].iterrows():
        row[f"end_{yy['year']}"] = yy["end_value"]
    sm.append(row)
SUMMARY = pd.DataFrame(sm)
SUMMARY.round(2).to_csv(os.path.join(HERE, "portfolio_summary_all_configs.csv"), index=False)

# daily 3-year values for the base configs
dd = pd.DataFrame({pid: r.get("daily3") for pid, r in base.items() if r.get("daily3") is not None})
dd.round(0).to_csv(os.path.join(HERE, "portfolio_daily_last3y.csv"))

with open(os.path.join(HERE, "results.pkl"), "wb") as f:
    pickle.dump(dict(RESULTS=RESULTS, RECON=RECON, DIFF=DIFF, CONFIGS=CONFIGS, ref=ref, fixes=fixes,
                     reallot=reallot, w0=M["w0"]), f)
say("done; configs run:", len(CONFIGS))
