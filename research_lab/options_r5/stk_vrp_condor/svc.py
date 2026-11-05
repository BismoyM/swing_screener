"""
svc.py -- stock-option VRP iron condors on a point-in-time liquid F&O-stock portfolio (monthly).
ai_assisted: true
Stages (run in order): universe | struct | prereg | is | oos | post | report
"""
import hashlib, json, os, pickle, sys, gc, itertools
import numpy as np, pandas as pd
sys.path.insert(0, "/root/Bismoy_new/bismoy/swing_screener/research_lab/options_r5/kit")
import optkit as ok

HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda f: os.path.join(HERE, f)
CAP = 200_000.0
NS = (20, 40)
SIGNALS = ("r1.2", "r1.4", "d5", "d10")
SDS = (1.0, 1.25)
WINDOWS = {"w12_22": (12, 22), "w6_11": (6, 11)}
PTS = {"pt50": 0.5, "ptnone": None}
STOP = 2.0
WING = 0.5
CONFIGS = [dict(id=f"N{n}_{s}_sd{sd}_{w}_{p}", N=n, sig=s, sd=sd, win=w, pt=p)
           for n, s, sd, w, p in itertools.product(NS, SIGNALS, SDS, WINDOWS, PTS)]
PERIODS = {"IS": ok.IS_RANGE, "OOS": ok.OOS_RANGE}


def universe():
    rows = []
    for d in ok.data_dates(*ok.DATA_START and (ok.DATA_START, ok.DATA_END)):
        u = ok.liquid_universe(d, n=40)
        for s, r in zip(u.symbol, u["rank"]):
            rows.append((d, s, int(r)))
    df = pd.DataFrame(rows, columns=["date", "symbol", "rank"])
    df.to_parquet(P("universe_top40.parquet"))
    print(len(df), df.symbol.nunique())


def sig_pass(sig, iv, rv):
    if sig.startswith("r"):
        return iv / rv >= float(sig[1:])
    return (iv - rv) * 100 >= float(sig[1:])


def make_cands(ch, f, ranks, lo_d, hi_d):
    """loosest-filter candidates (rank<=40, 6..22 sessions, ratio>=1.2 or diff>=5) for both SD levels"""
    out = []
    f = f[(f.date >= lo_d) & (f.date <= hi_d)]
    for r in f.itertuples(index=False):
        d = r.date
        if d not in ranks or not isinstance(r.front, str):
            continue
        iv, rv, ns, F = r.iv_front, r.rv20, r.nsess_front, r.fwd_front
        if not (np.isfinite(iv) and np.isfinite(rv) and rv > 0 and np.isfinite(F) and np.isfinite(ns)):
            continue
        if not (6 <= ns <= 22) or not (iv / rv >= 1.2 or (iv - rv) * 100 >= 5):
            continue
        e = r.front
        # kit gotcha: also skip if a corporate action falls within +/-1 day of the life
        lo, hi = ok.shift_session(d, -1), ok.shift_session(e, 1)
        if any(lo <= c <= hi for c in ch.ca_dates(e)):
            continue
        day = ch.day(d, e)
        if day is None or len(day) == 0:
            continue
        s = iv * np.sqrt(ns / 252.0)
        for sd in SDS:
            sc = ok.pick_strike(day, 0, target_strike=F * np.exp(sd * s), beyond=F, direction=1)
            sp = ok.pick_strike(day, 1, target_strike=F * np.exp(-sd * s), beyond=F, direction=-1)
            if sc is None or sp is None:
                continue
            lc = ok.pick_strike(day, 0, target_strike=F * np.exp((sd + WING) * s), beyond=sc.K, direction=1)
            lp = ok.pick_strike(day, 1, target_strike=F * np.exp(-(sd + WING) * s), beyond=sp.K, direction=-1)
            if lc is None or lp is None:
                continue
            out.append(dict(entry_date=d, legs=[(e, float(sp.K), "PE", -1), (e, float(lp.K), "PE", 1),
                                                (e, float(sc.K), "CE", -1), (e, float(lc.K), "CE", 1)],
                            priority=-iv / rv, tag=f"sd{sd}",
                            meta=dict(sd=sd, rank=ranks[d], iv=iv, rv=rv, ratio=iv / rv,
                                      diff=(iv - rv) * 100, nsess=ns)))
    return out


def run_sims(period, slip=1.0, pts=PTS):
    lo_d, hi_d = PERIODS[period]
    U = pd.read_parquet(P("universe_top40.parquet"))
    U = U[(U.date >= lo_d) & (U.date <= hi_d)]
    res = {k: [] for k in pts}
    for sym, g in U.groupby("symbol"):
        if not os.path.exists(ok.chain_path(sym)):
            continue
        ranks = dict(zip(g.date, g["rank"]))
        ch = ok.Chain(sym)
        f = ok.load_features(sym)
        c = make_cands(ch, f, ranks, lo_d, hi_d)
        for cc in c:
            cc["symbol"] = sym
        for k, pt in pts.items():
            rs = ok.simulate(ch, c, dict(pt=pt, stop_mult=STOP, end_date=hi_d, slip_mult=slip, require_credit=True))
            for x in rs:
                x["symbol"] = sym
            res[k].extend([x for x in rs if x.get("ok")])
        print(period, sym, len(c), flush=True)
        del ch, f
        gc.collect()
    return res


def filt(sims, cfg):
    lo, hi = WINDOWS[cfg["win"]]
    out = []
    for s in sims:
        m = s.get("meta") or s
        if m["sd"] != cfg["sd"] or m["rank"] > cfg["N"] or not (lo <= m["nsess"] <= hi):
            continue
        if not sig_pass(cfg["sig"], m["iv"], m["rv"]):
            continue
        out.append(s)
    return out


def run_cfg(sims, cfg, period):
    lo, hi = PERIODS[period]
    tr, dl, _ = ok.allocate(filt(sims, cfg), lo, hi, sizing="max_loss", one_per_underlying=True, sector_cap=2)
    st = ok.stats(tr, dl, lo, hi)
    return tr, dl, st


def summ(st, tr, dl):
    yr = ok.yearly(tr, dl) if len(tr) else pd.DataFrame()
    return dict(trades=st["trades"], win=st["win_pct"], net=st["net"], pct_yr=st["pct_per_year"],
                max_dd=st["max_dd"], worst_month=min(st["worst_month_mtm"], st["worst_month_realized"]),
                tpy=st["trades_per_year"], years_span=st["years"],
                years={str(r["year"]): float(r["net"]) for _, r in yr.iterrows()} if len(yr) else {})


def eligible(s):
    return (s["win"] >= 70 and s["net"] >= 0.10 * CAP * s["years_span"] and s["max_dd"] >= -40000
            and s["worst_month"] >= -20000 and s["tpy"] >= 20)


def select(rows):
    """pre-registered: highest IS net among fully-eligible; else among win>=70; else highest IS net"""
    for pool in ([r for r in rows if eligible(r)], [r for r in rows if r["win"] >= 70], rows):
        if pool:
            return max(pool, key=lambda r: r["net"])["id"]


def neighbours(cid):
    c = next(x for x in CONFIGS if x["id"] == cid)
    axes = dict(N=NS, sig=SIGNALS, sd=SDS, win=tuple(WINDOWS), pt=tuple(PTS))
    out = []
    for a, vals in axes.items():
        vals = list(vals)
        i = vals.index(c[a])
        if a == "sig":   # two signal sub-axes: ratio levels and diff levels; neighbour = other level same type
            sub = [v for v in vals if v[0] == c[a][0]]
            js = [v for v in sub if v != c[a]]
        else:
            js = [vals[k] for k in (i - 1, i + 1) if 0 <= k < len(vals)]
        for v in js:
            d = dict(c); d[a] = v
            out.append(next(x["id"] for x in CONFIGS if all(x[k] == d[k] for k in axes)))
    return out


CODE = ["svc.py"]


def sha():
    return {f: hashlib.sha256(open(P(f), "rb").read()).hexdigest() for f in CODE}


def check_prereg():
    pre = json.load(open(P("prereg.json")))
    if pre["code_sha256"] != sha():
        raise SystemExit("code changed since prereg")
    return pre


def stage_struct():
    """no-outcome checks: signal frequency, candidate counts, credits/widths, margin per lot"""
    lo_d, hi_d = ok.IS_RANGE
    U = pd.read_parquet(P("universe_top40.parquet"))
    U = U[(U.date >= lo_d) & (U.date <= hi_d)]
    rows = []
    for sym in sorted(U.symbol.unique())[::6]:
        g = U[U.symbol == sym]
        ch = ok.Chain(sym); f = ok.load_features(sym)
        c = make_cands(ch, f, dict(zip(g.date, g["rank"])), lo_d, hi_d)
        rows.append((sym, len(g), len(c)))
        del ch, f; gc.collect()
    df = pd.DataFrame(rows, columns=["symbol", "univ_days", "cands"])
    df.to_csv(P("struct_sample.csv"), index=False)
    print(df.to_string(), df.sum(numeric_only=True))


def stage_prereg():
    pre = dict(ai_assisted=True, family="Stock-option VRP iron condors, liquid F&O-stock portfolio (monthly)",
               grid=dict(N=NS, signal=SIGNALS, sd=SDS, window=WINDOWS, pt=list(PTS), stop_mult=STOP, wing_sd=WING),
               configs=[c["id"] for c in CONFIGS], n_configs=len(CONFIGS),
               selection_rule=select.__doc__ + "; eligibility = IS win>=70, net>=10%/yr, maxDD>=-40k, worst month>=-20k, >=20 trades/yr",
               pass_bar="task PASS BAR criteria 1-6 verbatim; worst month = min(mtm, realized); years by exit date",
               IS=ok.IS_RANGE, OOS=ok.OOS_RANGE, code_sha256=sha(),
               kit_sha256=hashlib.sha256(open(os.path.join(ok.KIT_DIR, "optkit.py"), "rb").read()).hexdigest())
    json.dump(pre, open(P("prereg.json"), "w"), indent=1)


def stage_is():
    check_prereg()
    res = run_sims("IS")
    pickle.dump(res, open(P("is_sims.pkl"), "wb"))
    rows = []
    for c in CONFIGS:
        tr, dl, st = run_cfg(res[c["pt"]], c, "IS")
        rows.append(dict(id=c["id"], **{k: v for k, v in summ(st, tr, dl).items() if k != "years"}))
    df = pd.DataFrame(rows); df.to_csv(P("is_results.csv"), index=False)
    pick = select(rows)
    json.dump(dict(pick=pick), open(P("selection.json"), "w"))
    print(df.sort_values("net").to_string()); print("PICK", pick)


def stage_oos():
    check_prereg()
    if os.path.exists(P("oos_pass.started")):
        raise SystemExit("OOS pass already run")
    open(P("oos_pass.started"), "w").write("x")
    pick = json.load(open(P("selection.json")))["pick"]
    c = next(x for x in CONFIGS if x["id"] == pick)
    out = {}
    for slip in (1.0, 2.0):
        res = run_sims("OOS", slip, {c["pt"]: PTS[c["pt"]]})
        tr, dl, st = run_cfg(res[c["pt"]], c, "OOS")
        tr.to_csv(P(f"oos_pick_trades_{slip:g}x.csv"), index=False); dl.to_csv(P(f"oos_pick_daily_{slip:g}x.csv"), index=False)
        out[f"{slip:g}x"] = summ(st, tr, dl)
        if slip == 1.0:
            pickle.dump(res, open(P("oos_sims_pickpt.pkl"), "wb"))
    json.dump(out, open(P("oos_pick.json"), "w"), indent=1, default=float)
    print(json.dumps(out, indent=1, default=float))


def stage_post():
    """POST-PICK DIAGNOSTIC: whole grid on OOS, IS-vs-OOS rank corr, neighbours"""
    check_prereg()
    res = run_sims("OOS")
    rows = []
    for c in CONFIGS:
        tr, dl, st = run_cfg(res[c["pt"]], c, "OOS")
        rows.append(dict(id=c["id"], **{k: v for k, v in summ(st, tr, dl).items() if k != "years"}))
    df = pd.DataFrame(rows); df.to_csv(P("oos_grid_postpick.csv"), index=False)
    print(df.to_string())


def stage_report():
    pick = json.load(open(P("selection.json")))["pick"]
    c = next(x for x in CONFIGS if x["id"] == pick)
    is_sims = pickle.load(open(P("is_sims.pkl"), "rb"))
    tri, dli, sti = run_cfg(is_sims[c["pt"]], c, "IS")
    isum = summ(sti, tri, dli)
    tro = pd.read_csv(P("oos_pick_trades_1x.csv"), dtype={"entry_date": str, "exit_date": str})
    dlo = pd.read_csv(P("oos_pick_daily_1x.csv"), dtype={"date": str})
    tr = pd.concat([tri.assign(period="IS"), tro.assign(period="OOS")], ignore_index=True)
    dl = pd.concat([dli, dlo], ignore_index=True)
    tr.to_csv(P("trades.csv"), index=False)
    yr = ok.yearly(tr, dl); yr.to_csv(P("yearly.csv"), index=False)
    ok.monthly_last3y(tr, "2023-11", "2026-09").to_csv(P("monthly_last3y.csv"), index=False)
    oo = json.load(open(P("oos_pick.json")))
    isr = pd.read_csv(P("is_results.csv")); oor = pd.read_csv(P("oos_grid_postpick.csv"))
    m = isr.merge(oor, on="id", suffixes=("_is", "_oos"))
    rc = ok.spearman(m.net_is.values, m.net_oos.values)
    nb = neighbours(pick)
    npos = int((oor.set_index("id").loc[nb, "net"] > 0).sum())
    o1, o2 = oo["1x"], oo["2x"]
    yn = {str(r["year"]): float(r["net"]) for _, r in yr.iterrows()}
    crit = {
        "1": (isum["win"] >= 70 and o1["win"] >= 70, f"IS win {isum['win']:.1f}%, OOS win {o1['win']:.1f}%"),
        "2": (isum["net"] >= .1 * CAP * isum["years_span"] and o1["net"] >= .1 * CAP * o1["years_span"],
              f"IS {isum['pct_yr']:.2f}%/yr, OOS {o1['pct_yr']:.2f}%/yr (need 10)"),
        "3": (sum(yn.get(str(y), 0) > 0 for y in range(2021, 2027)) >= 5,
              "years net: " + ", ".join(f"{y}:{yn.get(str(y), 0):.0f}" for y in range(2021, 2027))),
        "4": (all(s["max_dd"] >= -40000 and s["worst_month"] >= -20000 for s in (isum, o1)),
              f"IS DD {isum['max_dd']:.0f} worstM {isum['worst_month']:.0f}; OOS DD {o1['max_dd']:.0f} worstM {o1['worst_month']:.0f}"),
        "5": (isum["tpy"] >= 20 and o1["tpy"] >= 20, f"trades/yr IS {isum['tpy']:.1f}, OOS {o1['tpy']:.1f}"),
        "6": (o2["net"] > 0 and npos > len(nb) / 2, f"OOS 2x-slip net {o2['net']:.0f}; neighbours OOS-positive {npos}/{len(nb)}"),
    }
    allok = all(v[0] for v in crit.values())
    near = crit["1"][0] and isum["net"] > 0 and o1["net"] > 0
    verdict = "PASS" if allok else ("NEAR_MISS" if near else "FAIL")
    out = dict(pick=pick, verdict=verdict, IS=isum, OOS=o1, OOS2x=o2, rank_corr=rc, neighbours=nb, neigh_pos=npos,
               crit={k: [bool(v[0]), v[1]] for k, v in crit.items()},
               yearly=yr.to_dict("records"), n_is_profitable=int((isr.net > 0).sum()), n_oos_profitable=int((oor.net > 0).sum()),
               is_win70=int((isr.win >= 70).sum()), is_eligible=int(sum(eligible(r) for r in isr.to_dict("records"))))
    json.dump(out, open(P("verdict.json"), "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    dict(universe=universe, struct=stage_struct, prereg=stage_prereg, **{"is": stage_is}, oos=stage_oos,
         post=stage_post, report=stage_report)[sys.argv[1]]()
