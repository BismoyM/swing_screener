"""
explore_structure.py -- STRUCTURAL checks before pre-registration (no P&L, no exits, no outcomes).

ai_assisted: true

Per index (loaded one at a time), on every day with data whose front monthly is 4-21 sessions from expiry:
  * monthly-contract identification (schedule rule vs bmc_lib rule for FINNIFTY / MIDCPNIFTY)
  * data coverage: option days, spot days, RV20 availability
  * ATM IV on the trading-day clock (Black-76) vs round 3's calendar-clock IV; RV20; VRP; gate pass
    rates at 0 / 2 / 4 vol points
  * condor build at shorts {1.0, 1.25} SD x put skew {0, 0.25} SD, wings +0.5 SD, with the liquidity
    floor (every leg vol >= 50 lots, OI >= 50 lots, clean price screens) and without it (-> how many
    entries the liquidity screens drop)
  * width, credit (1% slippage), credit/width, 1-lot max loss (vs the Rs15,000 cap), margin per lot
    (base, expiry-day add-on) vs the Rs1,80,000 cap
Outputs: explore_structure.out (this stdout), explore_structure_days.csv
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import icp_engine as E  # noqa: E402
import icp_lib as IL  # noqa: E402

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 400)
SPLIT = "2024-01-01"
COMBOS = [(1.0, 0.0), (1.0, 0.25), (1.25, 0.0), (1.25, 0.25)]


def main():
    sess = IL.Sessions(IL.calendar())
    print(f"trading calendar: {len(sess.cal)} sessions incl. future weekdays; data end {IL.data_end()}")
    rows = []
    for sym in IL.INDICES:
        D = IL.IdxData(sym, spot_mode="r5")
        D.attach_calendar(sess)
        print("=" * 110)
        print(f"{sym}: monthly rule = {D.monthly_rule}; {len(D.monthly)} monthly expiries "
              f"{D.monthly[0]}..{D.monthly[-1]}; lot repairs {D.lot_fix}")
        if D.monthly_rule == "schedule":
            a = [e for e in D.monthly if e <= D.data_end]
            b = [e for e in D.monthly_bmc if e <= D.data_end]
            bym_a = {e[:7]: e for e in a}
            bym_b = {e[:7]: e for e in b}
            diff = [(ym, bym_b.get(ym), bym_a.get(ym)) for ym in sorted(set(bym_a) | set(bym_b))
                    if bym_a.get(ym) != bym_b.get(ym)]
            print(f"  months where the schedule rule differs from bmc_lib's rule (month, bmc, schedule): {len(diff)}")
            for x in diff:
                print("   ", x)
        yrs = sorted(set(d[:4] for d in D.all_dates))
        cov = []
        for y in yrs:
            od = [d for d in D.all_dates if d[:4] == y]
            sd = [d for d in od if d in D.dates_set]
            rd = [d for d in sd if d in D.rv_td]
            cal_y = [d for d in sess.cal if d[:4] == y and d <= D.data_end and d >= D.all_dates[0]]
            cov.append(dict(year=y, sessions=len(cal_y), option_days=len(od), spot_days=len(sd), rv_days=len(rd)))
        print(pd.DataFrame(cov).to_string(index=False))
        lots = {}
        for e in D.monthly:
            if e in D.lot_e:
                lots[e] = D.lot_for(e, D.lot_e[e])
        prev = None
        chg = []
        for e, l in lots.items():
            if l != prev:
                chg.append(f"{e}:{l:g}" if np.isfinite(l) else f"{e}:nan")
                prev = l
        print("  monthly lot (after repair) changes:", ", ".join(chg))

        for d in D.dates:
            e = D.front.get(d)
            if e is None or d >= e:
                continue
            n = sess.count(d, e)
            if not (4 <= n <= 21):
                continue
            rec = dict(sym=sym, d=d, e=e, n=n, period="IS" if d < SPLIT else "OOS",
                       window="L" if n <= 8 else "E", spot_src=D.close_source.get(d, "official"))
            a = D.atm_td(d, e, n)
            ac = D.atm(d, e)
            rv = D.rv_td.get(d, np.nan)
            rec.update(iv_td=a[0] if a else np.nan, iv_cal=ac[0] if ac else np.nan, rv=rv,
                       vrp=(a[0] - rv) if a else np.nan)
            if a is not None and np.isfinite(rv):
                S = float(D.spot[d])
                sd = S * a[0] * np.sqrt(n / IL.TD)
                rec["sd_pct"] = 100 * sd / S
                for ssd, pe in COMBOS:
                    tag = f"s{ssd:g}k{pe:g}"
                    legs, why = D.build2(d, e, S, sd, ssd, 0.5, 50.0, 50.0, put_extra=pe)
                    if legs is None:
                        legs0, _ = D.build2(d, e, S, sd, ssd, 0.5, 0.0, 0.0, put_extra=pe)
                        if legs0 is not None:
                            rec[tag + "_res"] = "liquidity"
                        else:
                            legs1, _ = D.build2(d, e, S, sd, ssd, 0.5, 50.0, 50.0, put_extra=pe, screens=False)
                            rec[tag + "_res"] = "screens" if legs1 is not None else why
                        continue
                    rec[tag + "_res"] = "ok"
                    px = [D.leg(d, e, k, o)[0] for k, o, s in legs]
                    vol = [D.leg(d, e, k, o)[1] for k, o, s in legs]
                    lot = D.lot_robust(d, e, legs)
                    sig = dict(legs=legs, px=px, lot=lot, S=S, e=e)
                    st = E.structure(sig, dict(expiry_extra=True), (1.0, 0.05))
                    rec.update({tag + "_width": st["width"], tag + "_credit": st["credit"],
                                tag + "_cw": st["credit"] / st["width"], tag + "_ml_lot": st["ml_lot"],
                                tag + "_mbase_lot": st["base_lot"], tag + "_mextra_lot": st["extra_lot"],
                                tag + "_lot": lot, tag + "_minvol": min(vol)})
            rows.append(rec)
        del D
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(HERE, "explore_structure_days.csv"), index=False)

    print("=" * 110)
    print("GATE PASS RATES on window days with an IV and an RV (share of days; IV_td - RV20 >= g)")
    v = df.dropna(subset=["vrp"])
    g = v.groupby(["sym", "period", "window"])
    out = pd.DataFrame({"days": g.size(), "iv_td": g["iv_td"].median(), "iv_cal": g["iv_cal"].median(),
                        "rv": g["rv"].median(), "vrp_med": g["vrp"].median(),
                        "g0": g["vrp"].apply(lambda x: (x >= 0.0).mean()),
                        "g2": g["vrp"].apply(lambda x: (x >= 0.02).mean()),
                        "g4": g["vrp"].apply(lambda x: (x >= 0.04).mean())})
    print(out.round(3).to_string())
    print("\nIV clock check: median IV_td / IV_cal by window:",
          (v["iv_td"] / v["iv_cal"]).groupby(v["window"]).median().round(3).to_dict())

    print("=" * 110)
    print("BUILD RESULTS on gate-0-passing days (shorts/skew combos; 'liquidity' = fails only because of the "
          "vol>=50 / OI>=50-lot floor; 'screens' = the raw chain has liquid strikes but the clean-price screens "
          "(no-arb, parity, vol>0) reject them; other = strikes absent / far from target even so)")
    p0 = v[v["vrp"] >= 0.0]
    for ssd, pe in COMBOS:
        tag = f"s{ssd:g}k{pe:g}"
        t = p0.groupby(["sym", "period", "window"])[tag + "_res"].value_counts().unstack(fill_value=0)
        print(f"\n-- shorts {ssd:g} SD, put skew +{pe:g} SD")
        print(t.to_string())

    print("=" * 110)
    print("STRUCTURE of buildable condors (shorts 1.0 SD, no skew; 1% slippage; Rs per lot)")
    tag = "s1k0"
    ok = p0[p0[tag + "_res"] == "ok"].copy()
    ok["fits_15k"] = ok[tag + "_ml_lot"] <= 15000
    ok["fits_margin"] = (ok[tag + "_mbase_lot"] + ok[tag + "_mextra_lot"]) <= 180000
    ok["yr"] = ok["d"].str[:4]
    g = ok.groupby(["sym", "yr", "window"])
    out = pd.DataFrame({"days": g.size(), "lot": g[tag + "_lot"].median(),
                        "sd_pct": g["sd_pct"].median(), "width": g[tag + "_width"].median(),
                        "credit": g[tag + "_credit"].median(), "cw": g[tag + "_cw"].median(),
                        "ml_lot": g[tag + "_ml_lot"].median(), "fits15k": g["fits_15k"].mean(),
                        "mbase_lot": g[tag + "_mbase_lot"].median(), "mextra_lot": g[tag + "_mextra_lot"].median(),
                        "fits_margin": g["fits_margin"].mean(), "minvol": g[tag + "_minvol"].median()})
    print(out.round(3).to_string())
    print("\nshare of buildable gate-0 days where ONE lot is within the Rs15k max-loss cap, by combo:")
    for ssd, pe in COMBOS:
        tg = f"s{ssd:g}k{pe:g}"
        o2 = p0[p0[tg + "_res"] == "ok"]
        r = (o2[tg + "_ml_lot"] <= 15000).groupby([o2["sym"], o2["period"], o2["window"]]).mean().unstack([1, 2])
        print(f"-- shorts {ssd:g}, skew {pe:g}")
        print(r.round(2).to_string())

    print("=" * 110)
    print("MONTHLY CYCLES with at least one ENTRY-FEASIBLE day (gate 0, shorts 1.0, skew 0: buildable, 1 lot <= Rs15k, "
          "1 lot margin <= Rs1.8L alone)")
    ok["feasible"] = ok["fits_15k"] & ok["fits_margin"]
    cyc = ok.groupby(["sym", "period", "window", "e"])["feasible"].any().reset_index()
    allc = v.groupby(["sym", "period", "window", "e"]).size().reset_index()
    t = allc.groupby(["sym", "period", "window"]).size().rename("cycles_with_window_days").to_frame()
    t["cycles_feasible"] = cyc[cyc["feasible"]].groupby(["sym", "period", "window"]).size()
    print(t.fillna(0).astype(int).to_string())


if __name__ == "__main__":
    main()
