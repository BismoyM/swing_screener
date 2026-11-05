"""
make_report.py -- formats the frozen outputs into yearly.csv, monthly_last3y.csv and report.md.
Computes no new P&L (only aggregates trades.csv / equity_pick.csv). If narrative.md exists (plain-English
prose written after the results) it is inserted after the literal verdict.

ai_assisted: true
"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as CM  # noqa: E402
import configs as C  # noqa: E402


DRY = "--dry" in sys.argv                         # code-path test: reads/writes dry_ files
P = CM.pfx(DRY)


def rd(p, **kw):
    return pd.read_csv(os.path.join(HERE, (P if p != "is_results.csv" else "") + p), **kw)


def md_table(df, floatfmt="{:,.0f}"):
    cols = list(df.columns)
    out = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            if isinstance(v, (float, np.floating)):
                cells.append("" if not np.isfinite(v) else (floatfmt.format(v) if abs(v) >= 100 else f"{v:,.2f}".rstrip("0").rstrip(".")))
            else:
                cells.append(str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def main():
    sel = json.load(open(os.path.join(HERE, "selection.json")))
    pk = json.load(open(os.path.join(HERE, P + "oos_pick.json")))
    pp = json.load(open(os.path.join(HERE, P + "postpick.json")))
    pre = json.load(open(os.path.join(HERE, "prereg.json")))
    isr = rd("is_results.csv")
    tr = rd("trades.csv")
    eqp = rd("equity_pick.csv")
    grid = rd("oos_grid_postpick.csv")
    nb = rd("neighbours_postpick.csv")
    sens = rd("sensitivities_postpick.csv")
    drops = rd("screens_drops.csv")
    eff = rd("axis_effects_postpick.csv")
    pick = pk["pick"]
    S = pk["stats"]
    st_is, st_is2, st_oos, st_oos2 = S["IS_1x"], S["IS_2x"], S["OOS_1x"], S["OOS_2x"]
    checks, verdict = CM.pass_bar(st_is, st_oos, st_oos2, pk["year_net"], pp["neighbours_pos"], pp["neighbours_n"])

    # ------------------------------------------------------------------ yearly.csv
    tr["exit_month"] = tr["exit_date"].str[:7]
    tr["exit_year"] = tr["exit_date"].str[:4]
    yrows = []
    for y in range(2021, 2027):
        g = tr[tr["exit_year"] == str(y)]
        m = g.groupby("exit_month")["net"].sum()
        note = "IS; entries from Jan (RV warm-up for BANKNIFTY/FINNIFTY)" if y == 2021 else \
            ("IS" if y < 2024 else ("OOS; partial year to 2026-09-18 (data end)" if y == 2026 else "OOS"))
        yrows.append(dict(year=y, trades=len(g), wins=int((g["net"] > 0).sum()),
                          win_pct=round(100.0 * (g["net"] > 0).mean(), 1) if len(g) else 0.0,
                          net=float(g["net"].sum()), start_value=CM.CAPITAL, end_value=CM.CAPITAL + float(g["net"].sum()),
                          positive_months=int((m > 0).sum()), negative_months=int((m < 0).sum()),
                          worst_month=float(m.min()) if len(m) else 0.0, note=note))
    yearly = pd.DataFrame(yrows)
    yearly.to_csv(os.path.join(HERE, P + "yearly.csv"), index=False)

    # ------------------------------------------------------------------ monthly_last3y.csv
    months = pd.period_range("2023-11", "2026-09", freq="M").astype(str)
    eqp["month"] = eqp["date"].str[:7]
    me = eqp.groupby(["split", "month"])["equity_in_split"].last()
    is_oct = float(eqp[(eqp["split"] == "IS") & (eqp["date"] <= "2023-10-31")]["equity_in_split"].iloc[-1])
    is_end = float(eqp[eqp["split"] == "IS"]["equity_in_split"].iloc[-1])
    run = CM.CAPITAL
    mrows = []
    for mm in months:
        g = tr[tr["exit_month"] == mm]
        net = float(g["net"].sum())
        run += net
        if mm < "2024-01":
            mtm = CM.CAPITAL + float(me.get(("IS", mm), np.nan)) - is_oct
        else:
            mtm = CM.CAPITAL + (is_end - is_oct) + float(me.get(("OOS", mm), np.nan))
        mrows.append(dict(month=mm, trades_closed=len(g), wins=int((g["net"] > 0).sum()), net=net,
                          running_value=run, mtm_value_month_end=round(mtm, 0)))
    monthly = pd.DataFrame(mrows)
    monthly.to_csv(os.path.join(HERE, P + "monthly_last3y.csv"), index=False)

    # ------------------------------------------------------------------ report.md
    L = []
    w = L.append
    w("# Round 5 -- index MONTHLY iron-condor book with profit-taking (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY)")
    w("")
    w("folder: `research_lab/options_r5/idx_condor_pt/` -- ai_assisted: true -- Rs2,00,000 account, EOD data, paper research only")
    w("")
    w(f"## Verdict: **{verdict}**  (pre-registered pick `{pick}`)")
    w("")
    nar = os.path.join(HERE, "narrative.md")
    if os.path.exists(nar) and not DRY:
        w(open(nar).read().strip())
        w("")
    bar_rows = [
        ("1 win rate >= 70% in IS and OOS", f"IS {st_is['win']}% / OOS {st_oos['win']}%", checks["1_win70_both"]),
        ("2 net >= 10%/yr on Rs2L in IS and OOS", f"IS {st_is['pct_per_year']}%/yr (Rs{st_is['net']:,.0f}) / OOS "
         f"{st_oos['pct_per_year']}%/yr (Rs{st_oos['net']:,.0f})", checks["2_net10pct_both"]),
        ("3 profitable in >= 5 of 6 calendar years", ", ".join(f"{y}: {pk['year_net'].get(str(y), 0):,.0f}"
                                                              for y in range(2021, 2027)), checks["3_years_pos_5of6"]),
        ("4 max DD <= Rs40k and worst month >= -Rs20k, each period",
         f"IS DD {st_is['max_dd']:,.0f}, worst month {st_is['worst_month']:,.0f}; OOS DD {st_oos['max_dd']:,.0f}, "
         f"worst month {st_oos['worst_month']:,.0f}", checks["4_dd_month_both"]),
        ("5 >= 20 trades/yr in each period", f"IS {st_is['trades']} ({st_is['trades_per_year']}/yr) / OOS "
         f"{st_oos['trades']} ({st_oos['trades_per_year']}/yr)", checks["5_trades20_both"]),
        ("6 OOS net > 0 at 2x slippage AND majority of neighbours OOS net > 0",
         f"OOS 2x net Rs{st_oos2['net']:,.0f}; neighbours positive {pp['neighbours_pos']}/{pp['neighbours_n']}",
         checks["6_robust"]),
    ]
    w(md_table(pd.DataFrame([dict(criterion=a, numbers=b, result="pass" if c else "FAIL") for a, b, c in bar_rows])))
    w("")
    w("NEAR_MISS would need criterion 1 and net > 0 in both periods; anything else is FAIL. The bar, the grid, "
      "the selection rule and the code hashes were fixed in `prereg.json` before any P&L of the grid was computed.")
    w("")
    w("## 1. What was tested")
    w("")
    w("* Defined-risk iron condors on the MONTHLY contract of NIFTY, BANKNIFTY, FINNIFTY and MIDCPNIFTY (weekly-era "
      "weeklies ignored), at most one open condor per index, all four sharing one Rs1.8L margin budget; index "
      "priority NIFTY > BANKNIFTY > FINNIFTY > MIDCPNIFTY when margin is short.")
    w("* Entry at the day's settle on the first day inside the entry window (sessions before expiry) on which "
      "the gate passes, the four legs pass the screens, one lot's max loss is <= Rs15,000 and the margin fits. "
      "Gate: ATM implied vol on the TRADING-DAY clock (Black-76, sessions/252) minus 20-session realised vol.")
    w("* Shorts at spot +/- short SD (SD = spot x IV_td x sqrt(sessions/252)), the put short optionally 0.25 SD "
      "further out (skew), long wings a further 0.5 SD out. Profit-take (if any) and stop checked at the close from "
      "the day after entry, never on expiry day; otherwise cash-settled at the final settlement price.")
    w("* Grid (60 of 240 lattice points, fractional design in `configs.py`): exit {hold, PT 50%, PT 70%} x "
      "re-entry after a profit-take {no, yes} x window {9-21, 4-8 sessions} x gate {0, 2, 4 vol pts} x "
      "shorts {1.0, 1.25 SD} x put skew {0, +0.25 SD} x stop {2x, 3x credit}.")
    w("* Realism: settle fills with adverse slippage max(1% of premium, Rs0.05) per leg per fill (2x: 2%, Rs0.10); "
      "dated charges per order (Rs20 brokerage, exchange, SEBI, stamp, GST, option-sale STT 0.05% -> 0.0625% -> "
      "0.10% -> 0.15% from 2026-04-01) and STT on exercised in-the-money long legs at expiry; every entry leg passes "
      "the round-3/vcc no-arbitrage + put-call-parity screens with volume >= 50 lots and OI >= 50 lots; exit and "
      "stop marks must pass the price screens (else the next clean day decides); the contract's own lot (round-3 lot "
      "repair); sizing lots = floor(Rs15,000 / max loss per lot), skip if one lot exceeds; margin per condor = "
      "worst-side width x units + 2% of notional per short leg, +2% per short leg on its expiry day for expiries "
      "from 2024-11-20, projected peak of all open condors <= Rs1,80,000.")
    w("")
    w("## 2. Engine reproduction (before anything changed)")
    w("")
    for line in open(os.path.join(HERE, "engine_check.out")).read().splitlines():
        if "MATCH" in line or "identical" in line or "differences" in line or "ENGINE CHECK" in line or "max |" in line:
            w("    " + line.strip())
    w("")
    w("Round 3's validated engine (bmc_lib/bmc_engine, imported read-only) reproduces BN-L-g5-s1 exactly "
      "(repro_baseline.out), and this folder's engine in round-3 mode reproduces the same 34 trades to the rupee.")
    w("")
    w("## 3. In-sample (2021-01..2023-12): all 60 configs, selection")
    w("")
    w(f"Selection: **{sel['selected']}** -- {sel['note']}. IS-eligible configs: {sel['n_eligible']} of {len(isr)}. "
      f"Eligibility flag counts: {sel['flag_counts']}.")
    w("")
    cols = ["config", "trades", "trades_per_year", "win", "net", "pct_per_year", "net_2x", "max_dd", "worst_month",
            "net_2021", "net_2022", "net_2023", "eligible"]
    w(md_table(isr.sort_values("net", ascending=False)[cols].head(20)))
    w("")
    w(f"(top 20 of 60 by IS net; full table in is_results.csv). IS net > 0: {(isr['net'] > 0).sum()}/60; "
      f"IS win >= 70%: {(isr['win'] >= 70).sum()}/60; IS >= 20 trades/yr: {(isr['E5_trades20']).sum()}/60.")
    w("")
    w("## 4. The pick, IS vs OOS")
    w("")
    rows = []
    for nm, s in (("IS 1x", st_is), ("IS 2x", st_is2), ("OOS 1x", st_oos), ("OOS 2x", st_oos2)):
        rows.append(dict(period=nm, trades=s["trades"], per_year=s["trades_per_year"], win_pct=s["win"],
                         net=s["net"], pct_per_year=s["pct_per_year"], pf=s["pf"], max_dd=s["max_dd"],
                         worst_month=s["worst_month"], worst_trade=s["worst_trade"], avg_win=s["avg_win"],
                         avg_loss=s["avg_loss"], pt=s["pts"], stops=s["stops"], expiry=s["expiries"]))
    w(md_table(pd.DataFrame(rows)))
    w("")
    w("Calendar years (each year starting from Rs2L, exit-date basis; yearly.csv):")
    w("")
    w(md_table(yearly))
    w("")
    w("Last 35 months (monthly_last3y.csv; running value from Rs2L at 31-Oct-2023; fixed-rupee sizing, so the "
      "running value is Rs2L + cumulative net):")
    w("")
    w(md_table(monthly))
    w("")
    w("Trades by index (1x):")
    w("")
    bi = tr.groupby(["split", "symbol"]).agg(trades=("net", "size"), wins=("net", lambda x: int((x > 0).sum())),
                                              net=("net", "sum")).reset_index()
    w(md_table(bi))
    w("")
    w("## 5. Sensitivities of the pick (post-pick, not used for selection)")
    w("")
    w(md_table(sens))
    w("")
    w("## 6. Post-pick diagnostics: the whole grid out of sample")
    w("")
    w(f"Spearman rank correlation, IS net vs OOS net over 60 configs: **{pp['spearman_is_oos_net']:.2f}** "
      f"(IS win vs OOS win: {pp['spearman_is_oos_win']:.2f}). IS net > 0: {pp['is_net_pos']}/60, OOS net > 0: "
      f"{pp['oos_net_pos']}/60.")
    w("")
    gcols = ["config", "is_trades", "is_win", "is_net", "oos_trades", "oos_win", "oos_net", "oos_net_2x", "oos_dd",
             "oos_wm"]
    w(md_table(grid.sort_values("oos_net", ascending=False)[gcols]))
    w("")
    w("Per-axis main effects (mean over the configs at each level):")
    w("")
    w(md_table(eff))
    w("")
    w(f"Lattice neighbours of the pick (one step on one axis), OOS 1x: {pp['neighbours_pos']}/{pp['neighbours_n']} "
      f"net-positive.")
    w("")
    w(md_table(nb))
    w("")
    w("## 7. Entries the screens drop (pick; per index; counts of entry-window days)")
    w("")
    w(md_table(drops))
    w("")
    w("`dropped_vol_oi_floor` = buildable on clean prices but a leg trades < 50 lots or has OI < 50 lots; "
      "`dropped_price_screens` = the raw chain has liquid strikes but the no-arbitrage / put-call-parity / "
      "volume>0 screens reject them; `dropped_structure` = no suitable strikes at all (absent or far from target).")
    w("")
    w("## 8. Caveats")
    w("")
    for c in pre.get("caveats", []):
        w(f"* {c}")
    w("")
    w("## 9. Files")
    w("")
    w("prereg.json (written before any grid P&L), selection.json, oos_pass.started, oos_pick.json, postpick.json; "
      "trades.csv (pick, IS+OOS, 1x), trades_2x.csv, yearly.csv, monthly_last3y.csv, equity_pick.csv; "
      "is_results.csv, is_trades_all.csv, oos_grid_postpick.csv, oos_trades_all_postpick.csv.gz, "
      "neighbours_postpick.csv, sensitivities_postpick.csv, screens_drops.csv, axis_effects_postpick.csv; "
      "logs *.out; code icp_lib.py, icp_engine.py, configs.py, common.py, run_is.py, run_oos_pick.py, postpick.py, "
      "make_report.py; checks repro_baseline.py, engine_check.py, explore_structure.py, smoke_test.py, write_prereg.py.")
    open(os.path.join(HERE, P + "report.md"), "w").write("\n".join(L) + "\n")
    json.dump(dict(verdict=verdict, checks=checks), open(os.path.join(HERE, P + "verdict.json"), "w"), indent=1)
    print("verdict:", verdict, checks)


if __name__ == "__main__":
    main()
