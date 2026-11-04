"""
run_confirm.py -- prereg stage 2: the FROZEN pick (selection.json) on B = 2024-11-01..2026-11-03 once, the
pre-registered bar, then the diagnostics (never used to choose). Writes results.json, final_trades.csv,
final_monthly.csv, grid_all.csv, confirm.out (via tee).

  HOME=/root/Bismoy_new/bismoy ../../../../venv/bin/python3 run_confirm.py | tee confirm.out
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rs_core as rc  # noqa: E402

OUT = rc.HERE
A0, A1 = rc.A_PERIOD
B0, B1 = rc.B_PERIOD
STATE_NAME = {rc.UP: "UP", rc.DOWN: "DOWN", rc.NEUTRAL: "NEUTRAL", rc.UNDEF: "UNDEF"}


def bar_check(s, ytab):
    checks = {"net>0 & net_2x>0": bool(s["net"] > 0 and (s["net_2x"] or 0) > 0), "PF>=1.10": bool(s["pf"] >= 1.10),
              "t_day>=1.5": bool(s["t_day"] >= 1.5), "months_pos>=55": bool(s["months_pos"] >= 55.0),
              "each B 12m >= Rs1.90L": bool((ytab["end_on_2L"] >= 190_000).all() and len(ytab) == 2)}
    return all(checks.values()), checks


def select(g, cfgs):
    """The pre-registered selection rule applied to a metrics table g (index = name)."""
    def elig(nm):
        r = g.loc[nm]
        own = r["n"] >= 120 and r["net"] > 0 and r["net_2x"] > 0 and r["pf"] >= 1.10 and r["months_pos"] >= 55.0
        return bool(own and all(g.loc[x, "net"] > 0 for x in rc.neighbours(cfgs[nm])))
    el = [nm for nm in g.index if elig(nm)]
    if el:
        e = g.loc[el]
        hw = e[e["win"] >= 65.0]
        pool = hw if len(hw) else e
    else:
        pool = g[g["n"] >= 120]
    return pool.sort_values(["per_year", "t_day"], ascending=False).index[0], el


def random_bench(ctx, tr, side_of_day, pkg, draws=200, seed=11):
    """Same traded days, same side / exits / number of picks / size, random liquid names (guards only)."""
    rng = np.random.default_rng(seed)
    p = rc.PKG[pkg]
    days = sorted(tr["di"].unique())
    npick = tr.groupby("di")["n_picks"].first().to_dict()
    U = {}
    for d in days:
        side = side_of_day[d]
        sl = rc.SLEEVES[side]
        ok, _, _ = rc.universe_mask(ctx.data, d, sl["k"], side)
        U[d] = np.where(ok)[0] if ok is not None else np.array([], dtype=int)
    cache = {}
    res = []
    for _ in range(draws):
        net, wins, cnt = 0.0, 0, 0
        for d in days:
            u, n = U[d], int(npick[d])
            if len(u) == 0:
                continue
            side = side_of_day[d]
            sl = rc.SLEEVES[side]
            for s in rng.choice(u, size=min(n, len(u)), replace=False):
                key = (d, int(s), n)
                if key not in cache:
                    cache[key] = rc.trade(ctx, d, int(s), side, sl["k"], rc.kit.DEPLOY / n, p["katr"], p["tgt"])
                t = cache[key]
                if t is None:
                    continue
                net += t["net_0.0003"]
                wins += t["net_0.0003"] > 0
                cnt += 1
        res.append((net, 100.0 * wins / max(cnt, 1)))
    a = np.array(res)
    obs = float(tr["net_0.0003"].sum())
    return dict(rule_net=round(obs), random_mean_net=round(float(a[:, 0].mean())),
                random_p5=round(float(np.percentile(a[:, 0], 5))), random_p95=round(float(np.percentile(a[:, 0], 95))),
                random_mean_win=round(float(a[:, 1].mean()), 1), share_random_ge_rule=round(float((a[:, 0] >= obs).mean()), 3))


def main():
    t0 = time.time()
    selj = json.load(open(os.path.join(OUT, "selection.json")))
    pick, c = selj["pick"], selj["cfg"]
    band = selj["band_value"]
    data = rc.kit.load()
    dl = rc.kit.daily(data)
    ctx = rc.Ctx(data, dl)
    X = rc.regime_x(data, dl)
    days = rc.period_days(data, A0, B1)
    sleeves = {}
    for name in ("long", "short"):
        for pkg in ("T", "H"):
            for gate in (True, False):
                sleeves[(name, pkg, gate)] = rc.run_sleeve(ctx, name, pkg, gate, days)
    cfgs = {x["name"]: x for x in rc.grid()}
    allrows, trades = [], {}
    for x in rc.grid():
        st = rc.regime_state(X[x["ind"]], rc.BANDS[x["ind"]] if x["banded"] else 0.0)
        tr = rc.compose(sleeves[("long", x["pkg"], x["gate"])], sleeves[("short", x["pkg"], x["gate"])], st)
        trades[x["name"]] = tr
    for pkg in ("T", "H"):
        trades[f"NOREG_{pkg}"] = rc.compose_noreg(sleeves[("long", pkg, True)], sleeves[("short", pkg, True)])
    for nm, tr in trades.items():
        for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1)), ("ALL", (A0, B1))):
            s = rc.stats(rc.sel(tr, a, b))
            allrows.append(dict(name=nm, period=per, **s))
    G = pd.DataFrame(allrows)
    G.to_csv(os.path.join(OUT, "grid_all.csv"), index=False)

    # ---- frozen pick
    tr = trades[pick]
    trA, trB = rc.sel(tr, A0, A1), rc.sel(tr, B0, B1)
    sA, sB, sAll = rc.stats(trA), rc.stats(trB), rc.stats(tr)
    assert sA["n"] == selj["A"]["n"] and sA["net"] == selj["A"]["net"], "A result differs from selection run"
    yB = rc.year_table(trB, B0, B1)
    passed, checks = bar_check(sB, yB)
    tr.to_csv(os.path.join(OUT, "final_trades.csv"), index=False)
    mon = rc.kit.monthly(tr)
    mon.to_csv(os.path.join(OUT, "final_monthly.csv"))
    yAll = rc.year_table(tr, A0, B1)

    pd.set_option("display.width", 250, "display.max_rows", 200)
    print(f"FROZEN PICK {pick} (band {band}) -- {selj['selection']}")
    print(f"A   : {sA}")
    print(f"B   : {sB}")
    print(f"ALL : {sAll}")
    print(f"\nB BAR: {'PASS' if passed else 'FAIL'}  {checks}")
    print("\nPER 12 MONTHS (design, anchored 2022-11-01; Rs2L fresh each period, not compounded)")
    print(yAll.to_string(index=False))
    print("\nMONTHLY")
    print(mon.to_string())

    # ---- references and value-add
    ref = f"NOREG_{c['pkg']}"
    ref_rows = {}
    for nm in ("NOREG_T", "NOREG_H"):
        ref_rows[nm] = {per: rc.stats(rc.sel(trades[nm], a, b)) for per, (a, b) in
                        (("A", (A0, A1)), ("B", (B0, B1)), ("ALL", (A0, B1)))}
    value_add_B = sB["net"] - ref_rows[ref]["B"]["net"]
    print(f"\nREFERENCE {ref} (no regime, same exits):  A {ref_rows[ref]['A']}\n   B {ref_rows[ref]['B']}\n   ALL {ref_rows[ref]['ALL']}")
    print(f"regime value-add on B (pick net - {ref} net): {value_add_B:+,.0f};  on A: {sA['net'] - ref_rows[ref]['A']['net']:+,.0f}")
    print("\nREFERENCE per 12 months:")
    print(rc.year_table(trades[ref], A0, B1).to_string(index=False))
    long_live = sleeves[("long", "T", True)]
    print("\nLONG SLEEVE ALONE (live rule + frozen-bar guard, every day) per 12 months:")
    print(rc.year_table(long_live, A0, B1).to_string(index=False))

    # ---- grid-wide B (selection-luck check)
    gB = G[(G["period"] == "B") & ~G["name"].str.startswith("NOREG")].set_index("name")
    gA = G[(G["period"] == "A") & ~G["name"].str.startswith("NOREG")].set_index("name")
    n_pass_B = 0
    for nm in gB.index:
        ok, _ = bar_check(gB.loc[nm], rc.year_table(rc.sel(trades[nm], B0, B1), B0, B1))
        n_pass_B += ok
    print(f"\nGRID on B: {int((gB['net'] > 0).sum())} of {len(gB)} configs net > 0; {n_pass_B} pass the full B bar")
    show = gB[["n", "win", "net", "net_2x", "per_year", "months_pos", "pf", "t_day"]].sort_values("per_year", ascending=False)
    print(show.to_string())
    rev_pick, rev_el = select(gB, cfgs)
    print(f"\nREVERSE 2-FOLD: the rule applied on B picks {rev_pick} (eligible on B: {len(rev_el)}); "
          f"its A result: {gA.loc[rev_pick, ['n', 'win', 'net', 'pf', 't_day']].to_dict()}")

    # ---- per regime / side, counterfactual
    st = rc.regime_state(X[c["ind"]], band)
    side_rows = []
    for name in ("long", "short"):
        sl_tr = sleeves[(name, c["pkg"], c["gate"])]
        for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1)), ("ALL", (A0, B1))):
            t = rc.sel(sl_tr, a, b)
            if not len(t):
                continue
            stt = st[t["di"].values]
            for code, lab in STATE_NAME.items():
                tt = t[stt == code]
                if len(tt):
                    s = rc.stats(tt)
                    side_rows.append(dict(sleeve=name, period=per, regime=lab,
                                          taken=bool((name == "long" and code == rc.UP) or (name == "short" and code == rc.DOWN)),
                                          n=s["n"], win=s["win"], net=s["net"], net_2x=s["net_2x"], pf=s["pf"], t_day=s["t_day"]))
    sides = pd.DataFrame(side_rows)
    print("\nPER REGIME x SLEEVE (taken = traded by the frozen rule; others are the counterfactual):")
    print(sides.to_string(index=False))
    sd = pd.Series(st[days], index=[data.dates[d] for d in days])
    reg_days = {per: {STATE_NAME[k]: int(v) for k, v in sd[(sd.index >= a) & (sd.index <= b)].value_counts().items()}
                for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1)))}
    print("regime day counts:", reg_days)

    # ---- late entry, ex-top-5, reasons
    late = rc.compose(rc.run_sleeve(ctx, "long", c["pkg"], c["gate"], days, delay=1),
                      rc.run_sleeve(ctx, "short", c["pkg"], c["gate"], days, delay=1), st)
    late_s = {per: rc.stats(rc.sel(late, a, b)) for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1)))}
    ex5 = {per: round(float(rc.sel(tr, a, b)["net_0.0003"].sort_values().iloc[:-5].sum()))
           for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1)), ("ALL", (A0, B1)))}
    print(f"\nENTRY 5 MIN LATE: A {late_s['A']}\n                  B {late_s['B']}")
    print(f"net excluding the 5 best trades: {ex5}")
    print(f"exit reasons ALL: {tr['reason'].value_counts().to_dict()}")

    # ---- random-pick benchmark
    side_of_day = {int(d): ("long" if st[d] == rc.UP else "short") for d in tr["di"].unique()}
    rb = {}
    for per, (a, b) in (("A", (A0, A1)), ("B", (B0, B1))):
        rb[per] = random_bench(ctx, rc.sel(tr, a, b), side_of_day, c["pkg"])
        print(f"RANDOM-PICK benchmark {per}: {rb[per]}")

    res = dict(pick=pick, cfg=c, band=band, selection=selj["selection"], A=sA, B=sB, ALL=sAll, B_bar_pass=passed,
               B_checks=checks, years=yAll.to_dict("records"), B_years=yB.to_dict("records"),
               reference=ref, reference_stats=ref_rows, value_add_B=value_add_B,
               grid_B_net_pos=int((gB["net"] > 0).sum()), grid_B_pass=int(n_pass_B), reverse_pick=rev_pick,
               reverse_pick_A=gA.loc[rev_pick].to_dict(), per_regime=side_rows, regime_days=reg_days,
               late_entry=late_s, net_ex_top5=ex5, reasons=tr["reason"].value_counts().to_dict(), random_bench=rb,
               written_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1, default=float)
    print(f"\ndone in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
