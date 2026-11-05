"""
postpick.py -- POST-PICK DIAGNOSTICS (run after oos_pass.py; nothing here can change the pick):
  1. all 64 configs on OOS at 1x / 2x slippage           -> postpick_oos_results.csv
  2. the pick's 7 one-step neighbours (4 lie outside the half-fraction: run IS + OOS)
                                                          -> neighbours.csv
  3. pre-registered sensitivities of the pick: t+1 entry, entry-day margin (no expiry-day
     reservation), BANKNIFTY trend from its own panel history only, NIFTY-only / BANKNIFTY-only
                                                          -> sensitivities.csv
  4. filter value: every trend config vs its matched control (UP -> C-P, TS -> C-B), per-trade
     and total, IS and OOS; and inside the controls, with-trend vs counter-trend trades
                                                          -> filter_value.csv, with_vs_counter.csv
  5. IS-vs-OOS Spearman rank correlations; the PASS BAR verdict -> bar.json

ai_assisted: true
"""
import json
import time
from datetime import datetime

import numpy as np
import pandas as pd

import common as K
import configs as C
import its_engine as E
import its_lib as L

pre = K.check_prereg()
with open("selection.json") as fh:
    sel = json.load(fh)
P = K.PFX
W = K.oos_window()
with open(P + "oos_pick.json") as fh:
    oos = json.load(fh)
assert oos["pick"] == sel["pick"]
t0 = time.time()
mkt = L.Market()
tab_is = L.build_table(mkt, C.IS[0], C.IS[1])
tab_oos = L.build_table(mkt, W[0], W[1])
pick = C.BY_ID[sel["pick"]]
print(f"{'DRY (IS window as OOS) ' if K.DRY else ''}post-pick diagnostics for pick {pick['id']} "
      f"(tables {time.time() - t0:.0f}s)")


def run_both(cfg, period, slip=1.0, **kw):
    a, b = (C.IS if period == "IS" else W)
    tab = tab_is if period == "IS" else tab_oos
    tr, eq, m = E.run(mkt, tab, cfg, a, b, slip=slip,
                      end_label="data_end" if (period == "OOS" and not K.DRY) else "split_end", **kw)
    return tr, eq, m, E.stats(tr, eq, a, b)


# ---- 1. full grid OOS (post-pick diagnostic)
is_res = pd.read_csv("is_results.csv").set_index("config")
rows, trades = [], []
oos_stats = {}
for cfg in C.ALL:
    tr1, eq1, m1, s1 = run_both(cfg, "OOS", 1.0)
    tr2, eq2, m2, s2 = run_both(cfg, "OOS", 2.0)
    oos_stats[cfg["id"]] = s1
    r = K.row(cfg, s1, s2, prefix="OOS_")
    for k in ("trades", "win", "net", "pct_per_year", "max_dd", "worst_month", "trades_per_year", "net_2x",
              "score_worst_year", "eligible", "n_checks"):
        if k in is_res.columns:
            r["IS_" + k] = is_res.loc[cfg["id"], k]
    rows.append(r)
    if not tr1.empty:
        trades.append(tr1.assign(slip="1x"))
    print(f"{cfg['id']:32s} IS net {is_res.loc[cfg['id'], 'net']:10,.0f} | OOS tr {s1['trades']:4d} win {s1['win']:5.1f} "
          f"net {s1['net']:10,.0f} (2x {s2['net']:10,.0f}) %/yr {s1['pct_per_year']:6.2f} dd {s1['max_dd']:9,.0f}",
          flush=True)
grid = pd.DataFrame(rows)
grid.to_csv(P + "postpick_oos_results.csv", index=False)
pd.concat(trades, ignore_index=True).to_csv(P + "postpick_oos_trades_all.csv.gz", index=False)

# ---- 2. neighbours
nb_rows = []
for nb in C.neighbours(pick):
    in_grid = nb["id"] in C.BY_ID
    if in_grid:
        s_is = None
        s_oos = oos_stats[nb["id"]]
        is_net = float(is_res.loc[nb["id"], "net"])
        is_win = float(is_res.loc[nb["id"], "win"])
        is_tr = int(is_res.loc[nb["id"], "trades"])
    else:
        _, _, _, s_is = run_both(nb, "IS", 1.0)
        _, _, _, s_oos = run_both(nb, "OOS", 1.0)
        is_net, is_win, is_tr = s_is["net"], s_is["win"], s_is["trades"]
    nb_rows.append(dict(neighbour=nb["id"], in_half_fraction=in_grid, IS_trades=is_tr, IS_win=is_win,
                        IS_net=is_net, OOS_trades=s_oos["trades"], OOS_win=s_oos["win"], OOS_net=s_oos["net"],
                        OOS_pct_per_year=s_oos["pct_per_year"]))
nbr = pd.DataFrame(nb_rows)
nbr.to_csv(P + "neighbours.csv", index=False)
print("\nneighbours of the pick:\n" + nbr.to_string(index=False))

# ---- 3. sensitivities of the pick
sens_rows = []
variants = [("base", {}, None), ("slippage_2x", {"slip": 2.0}, None), ("t_plus_1", {"entry_lag": 1}, None),
            ("entry_day_margin", {"margin_mode": "entry"}, None), ("bn_own_history", {"bn_own_history": True}, None),
            ("NIFTY_only", {"syms": ("NIFTY",)}, None), ("BANKNIFTY_only", {"syms": ("BANKNIFTY",)}, None)]
pick_runs = {}
for name, kw, _ in variants:
    for period in ("IS", "OOS"):
        kw2 = dict(kw)
        slip = kw2.pop("slip", 1.0)
        tr, eq, m, s = run_both(pick, period, slip, **kw2)
        pick_runs[(name, period)] = (tr, eq, s)
        sens_rows.append(dict(variant=name, period=period, trades=s["trades"], win=s["win"], net=s["net"],
                              pct_per_year=s["pct_per_year"], max_dd=s["max_dd"], worst_month=s["worst_month"],
                              trades_per_year=s["trades_per_year"], worst_trade=s["worst_trade"]))
sens = pd.DataFrame(sens_rows)
sens.to_csv(P + "sensitivities.csv", index=False)
print("\nsensitivities of the pick:\n" + sens.to_string(index=False))
# determinism: base runs reproduce the stored IS selection stats and the OOS pass
assert abs(pick_runs[("base", "IS")][2]["net"] - sel["pick_is"]["net"]) < 1e-6
assert abs(pick_runs[("base", "OOS")][2]["net"] - oos["oos_1x"]["net"]) < 1e-6
pick_runs[("base", "IS")][0].to_csv(P + "pick_is_trades.csv", index=False)
pick_runs[("base", "IS")][1].rename("equity").to_csv(P + "pick_is_equity.csv")

# ---- 4. filter value
fv = []
is_tr_all = pd.read_csv("is_trades_all.csv.gz")
is_tr_all = is_tr_all[is_tr_all["slip"] == "1x"]
oos_tr_all = pd.concat(trades, ignore_index=True)
for cfg in C.TREND:
    ctl = C.matched_control(cfg)
    r = dict(config=cfg["id"], control=ctl["id"])
    for per, src in (("IS", is_res), ("OOS", grid.set_index("config"))):
        pfx = "" if per == "IS" else "OOS_"
        n_t, n_c = src.loc[cfg["id"], pfx + "trades"], src.loc[ctl["id"], pfx + "trades"]
        net_t, net_c = src.loc[cfg["id"], pfx + "net"], src.loc[ctl["id"], pfx + "net"]
        r.update({f"{per}_net": net_t, f"{per}_ctrl_net": net_c, f"{per}_d_net": net_t - net_c,
                  f"{per}_per_trade": net_t / n_t if n_t else np.nan,
                  f"{per}_ctrl_per_trade": net_c / n_c if n_c else np.nan})
        r[f"{per}_d_per_trade"] = r[f"{per}_per_trade"] - r[f"{per}_ctrl_per_trade"]
    r["adds_value_both_periods_per_trade"] = bool(r["IS_d_per_trade"] > 0 and r["OOS_d_per_trade"] > 0)
    r["adds_value_both_periods_total"] = bool(r["IS_d_net"] > 0 and r["OOS_d_net"] > 0)
    fv.append(r)
fv = pd.DataFrame(fv)
fv.to_csv(P + "filter_value.csv", index=False)
print(f"\nfilter adds value in BOTH periods: per trade {int(fv['adds_value_both_periods_per_trade'].sum())}/48, "
      f"total net {int(fv['adds_value_both_periods_total'].sum())}/48")

wc = []
for per, src in (("IS", is_tr_all), ("OOS", oos_tr_all)):
    for ctl in C.CONTROL:
        t = src[src["config"] == ctl["id"]]
        for st in C.STATES:
            for flag, lab in ((True, "with_trend"), (False, "counter_or_neutral")):
                g = t[t["with_" + st] == flag]
                wc.append(dict(period=per, control=ctl["id"], state=st, group=lab, trades=len(g),
                               win=round(100 * float((g["net"] > 0).mean()), 1) if len(g) else np.nan,
                               net=float(g["net"].sum()), per_trade=float(g["net"].mean()) if len(g) else np.nan))
wc = pd.DataFrame(wc)
wc.to_csv(P + "with_vs_counter.csv", index=False)
agg = wc.groupby(["period", "state", "group"]).agg(trades=("trades", "sum"), net=("net", "sum"))
agg["per_trade"] = agg["net"] / agg["trades"]
print("\ncontrols' trades split by agreement with each trend state (all 16 controls pooled):\n" + agg.round(0).to_string())

# ---- 5. rank correlations + pass bar
tg = grid[grid["kind"] == "trend"]
rho = dict(
    trend48_score_vs_oos_net=K.spearman(tg["IS_score_worst_year"], tg["OOS_net"]),
    trend48_is_net_vs_oos_net=K.spearman(tg["IS_net"], tg["OOS_net"]),
    all64_is_net_vs_oos_net=K.spearman(grid["IS_net"], grid["OOS_net"]),
    trend48_is_win_vs_oos_win=K.spearman(tg["IS_win"], tg["OOS_win"]))
is_s = pick_runs[("base", "IS")][2]
oos_s = oos["oos_1x"]
year_nets = {y: v["net"] for y, v in is_s["years"].items()}
year_nets.update({y: v["net"] for y, v in oos_s["years"].items()})
verdict, checks = K.pass_bar(is_s, oos_s, year_nets, oos["oos_2x"]["net"], list(nbr["OOS_net"]))
bar = dict(written_at=datetime.now().isoformat(timespec="seconds"), pick=pick["id"], verdict=verdict,
           checks={k: dict(passed=bool(v[0]), detail=v[1]) for k, v in checks.items()},
           rank_corr=rho, year_nets=year_nets,
           oos_configs_net_positive=int((grid["OOS_net"] > 0).sum()),
           oos_trend_configs_net_positive=int((tg["OOS_net"] > 0).sum()),
           is_trend_configs_net_positive=int((tg["IS_net"] > 0).sum()))
bar["dry"] = K.DRY
K.jdump(bar, P + "bar.json")
print("\nrank correlations:", {k: round(v, 3) for k, v in rho.items()})
print("\nPASS BAR for", pick["id"], "->", verdict)
for k, v in checks.items():
    print(f"  {k:34s} {'ok ' if v[0] else 'NO '} {v[1]}")
print(f"done in {time.time() - t0:.0f}s")
