"""
make_report.py -- assembles report.txt from the saved outputs (no new backtests).

ai_assisted: true
"""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def fmt(x):
    return f"{x:,.0f}"


def main():
    pk = json.load(open(os.path.join(HERE, "pick.json")))
    r = json.load(open(os.path.join(HERE, "oos_result.json")))
    g = pd.read_csv(os.path.join(HERE, "is_grid.csv"))
    go = pd.read_csv(os.path.join(HERE, "grid_full_oos_postpick.csv"))
    wfi = pd.read_csv(os.path.join(HERE, "is_walkforward.csv"))
    wfo = pd.read_csv(os.path.join(HERE, "wf_oos.csv"))
    yr = pd.DataFrame(r["yearly"])
    IS, OOS, S = r["IS"], r["OOS"], r["sensitivities"]
    L = []
    w = L.append
    w("NIFTY WEEKLY VRP-GATED IRON CONDOR -- round3/nifty_weekly_condor        (ai_assisted: true)")
    w("=" * 100)
    w("QUESTION  Can a NIFTY weekly defined-risk premium-selling rule give >=70% winning trades AND profit in")
    w("          (almost) every calendar year with >=~25 trades a year, judged by what Rs2,00,000 becomes?")
    w("")
    w("ANSWER    NO. Clean negative. A 70-84% win rate is easy to get from the STRUCTURE (shorts at 1.0-1.25 SD,")
    w("          50% profit-take) and it even persists out of sample, but it does not come with profit:")
    w(f"          * in-sample 2021-23, 0 of {len(g)} pre-registered configs met the bar; {int((g.win>=70).sum())} had >=70% wins, none of")
    w("            them was profitable in all three years. The only two configs profitable in every IS year won 59-60%.")
    w(f"          * the registered 'closest' config (60% wins, +Rs{fmt(IS['net'])} IS) lost Rs{fmt(-OOS['net'])} out of sample")
    w(f"            ({OOS['trades']} trades, {OOS['win']}% wins, PF {OOS['pf']}); Rs2L -> Rs{fmt(200000+yr.loc[yr.year=='2024','net'].iloc[0])} in 2024 alone.")
    w(f"          * post-pick diagnostic: {int((go.OOS_net<=0).sum())} of {len(go)} configs lost money 2024-01..2026-09; the 24 configs with")
    w(f"            >=75% IS wins kept a median {go[go.IS_win>=75].OOS_win.median()}% OOS win rate and still lost a median Rs{fmt(-go[go.IS_win>=75].OOS_net.median())}.")
    w("          * the VRP level (IV_td-RV20 or VIX-RV20) has ~zero correlation with condor P&L (IS ~0.00, OOS -0.06..-0.14).")
    w("          High win rate WITH real profit is not available on NIFTY weeklies with these tools; the high-win")
    w("          variants are break-even-to-losing after costs. Do not deploy.")
    w("")
    w("DATA / ENGINE (all local, EOD)")
    w("  options  ~/gamma_lab_data/parquet/by_symbol/NIFTY.parquet, settle (== close for traded strikes), 2021-01-01..2026-09-18")
    w("  spot     official NIFTY close (yahoo_daily.pkl 'nifty'; equals the published close 2024+, the panel close 2021-23 is a")
    w("           PCP reconstruction ~15 pts sd off); FSP for expiry = settle of expiring rows on expiry day")
    w("  VIX      yahoo_daily.pkl 'vix'; expiries: Thursday to 2025-08-28, Tuesday from 2025-09-02 (from the data)")
    w("  IV       ATM, PCP spot, two clocks: IV_cal (days/365, legacy) and IV_td (sessions/252, same unit as RV).")
    w("           On Mon-Wed the calendar clock inflates IV by x1.204 vs the trading clock -> the legacy 'VRP>=5' gate")
    w("           partly measures that artefact. Strike distances (SD) are clock-free.")
    w("  fills    entry at day-d settle, 1% adverse slippage per leg (2% sensitivity); early exits at that day's settle +-1%;")
    w("           expiry = FSP cash settlement (no slippage)")
    w("  charges  gamma_lab/costs.py dated schedule, Rs20/order with correct order counts (no exit order at expiry),")
    w("           exercise STT 0.125% on long legs finishing ITM, plus conservative STT 0.15% from 2026-04-01")
    w("  realism  liquidity filter: every leg >=100 lots traded on entry day (the pick's minimum was 45,007 lots);")
    w("           bad-print screen (wing must be cheaper than its short); lot size = the contract's own lot (75/50/25/75/65).")
    w("           STOPS ARE EOD-ONLY: intraday breaches are invisible, and no stop is checked on expiry day.")
    w("  check    engine reproduces the earlier clean-data replica (vrp_clean_check variant 2) on the 58 common entries:")
    w("           R sign agreement 100%, corr 0.994 (differences come from using the official close for RV).")
    w("")
    w("PRE-REGISTRATION (prereg.json, written before any P&L)")
    w("  IS = weekly cycles with expiry 2021-01-14..2023-12-28; OOS = 2024-01-04..2026-09-15, run ONCE for the pick.")
    w("  Stage A 29 configs: entry {E5 first session of cycle, E3 3 sessions before expiry, EF first passing day 2-5")
    w("  sessions out} x gate {G0 none, GL legacy IVcal-RV20>=5, T0/T1/T2 IVtd-RV20>=0/1/2, R2 IVtd-RV10>=2,")
    w("  X2/X3/X4 VIX-RV20>=2/3/4, P50 VIX percentile>=50%}; base: short 1.0 SD, wing +0.5 SD, 2x-credit EOD stop.")
    w(f"  Stage B 48 configs on the top-2 stage-A cells {pk['cells']}: short {{0.8,1.0,1.25}} SD x wing {{0.3,0.5}} SD x exit")
    w("  {X1 2x stop, X0 hold, XP 50% profit-take+2x stop, XS spot closes through a short strike} + event-week skip.")
    w("  Selection (IS only): eligible = >=75 trades & >=20 each year, win>=70%, net>0 in 2021, 2022 and 2023, PF>=1.2;")
    w("  score = worst IS year net. If none eligible: nominate the 'closest' (same score among trade-count-OK configs).")
    w(f"  Total configs tested: {len(g)} (+ 4 registered sensitivity runs of the pick + the registered walk-forward re-runs).")
    w("")
    w("IN-SAMPLE, STAGE A (net Rs over 2021-23 at the Rs2L sizing; trades; win%)")
    A = g[g.stage == "A"].copy()
    p = A.name.str.split("|", expand=True)
    A["entry"], A["gate"] = p[0], p[1]
    order = ["G0", "GL", "T0", "T1", "T2", "R2", "X2", "X3", "X4", "P50"]
    w(f"  {'gate':5s} | {'E5 net':>9s} {'n':>4s} {'win':>5s} | {'E3 net':>9s} {'n':>4s} {'win':>5s} | {'EF net':>9s} {'n':>4s} {'win':>5s}")
    for gt in order:
        cells = []
        for en in ("E5", "E3", "EF"):
            s = A[(A.entry == en) & (A.gate == gt)]
            cells.append("   (=E5 G0)         " if s.empty else f"{fmt(s.net.iloc[0]):>9s} {int(s.trades.iloc[0]):4d} {s.win.iloc[0]:5.1f}")
        w(f"  {gt:5s} | " + " | ".join(cells))
    w("")
    w("IN-SAMPLE, ALL CONFIGS (sorted by the selection score = worst IS year)")
    w(f"  {'config':28s} {'n':>4s} {'win%':>5s} {'PF':>5s} {'net':>9s} {'2021':>8s} {'2022':>8s} {'2023':>8s} {'maxDD':>8s} elig")
    gs = g.sort_values(["worst_year", "net"], ascending=False)
    for row in gs.itertuples():
        w(f"  {row.name:28s} {row.trades:4d} {row.win:5.1f} {row.pf:5.2f} {fmt(row.net):>9s} {fmt(row.net2021):>8s} "
          f"{fmt(row.net2022):>8s} {fmt(row.net2023):>8s} {fmt(row.maxdd):>8s} {'Y' if row.eligible else '-'}")
    w("")
    w("  Lever read-out (IS): profit-take XP raised win% (76%) but had the worst mean net; short 1.25 SD raised win% (79%)")
    w("  but lowered net; the spot stop XS was the only lever that raised net, by cutting tails, and it LOWERED win% to ~67%.")
    w("  Event-week skipping hurt slightly in both cells. Calendar-clock (legacy) and trading-clock VRP gates, RV10, VIX-RV and")
    w("  VIX percentile all left the unconditional condor's loss mostly intact (unconditional E5: Rs-73,811 on 153 trades).")
    w("")
    w(f"PICK  [{pk['status']}]")
    w(f"  {pk['name']}  =  every weekly cycle, at the close 3 trading sessions before the NIFTY weekly expiry (Monday close")
    w("  for Thursday expiries; Thursday close for Tuesday expiries), if India VIX - 20-day realized vol >= 3 vol points:")
    w("  sell the call and the put nearest spot +/- 0.8 SD (SD = spot x ATM IV x sqrt(days/365)), buy wings a further")
    w("  0.5 SD out; lots = floor(Rs20,000 / max loss per lot); exit at the close if NIFTY closes at/through either short")
    w("  strike, otherwise hold to the cash-settled expiry. One position at a time.")
    w("")
    w(f"  {'':10s} {'trades':>6s} {'win%':>6s} {'PF':>5s} {'net Rs':>9s} {'ret%2L':>7s} {'maxDD':>8s} {'worst mth':>9s} {'mths+%':>6s}")
    for lab, s in (("IS 21-23", IS), ("OOS 24-26", OOS)):
        w(f"  {lab:10s} {s['trades']:6d} {s['win']:6.1f} {s['pf']:5.2f} {fmt(s['net']):>9s} {s['return_pct']:7.1f} "
          f"{fmt(s['maxdd']):>8s} {fmt(s['worst_month']):>9s} {s['months_pos_pct']:6.1f}")
    w("  (months+% = share of months with a closed trade that ended positive; over ALL calendar months: "
      f"IS {r['months']['IS_months_pos_pct_all']}%, OOS {r['months']['OOS_months_pos_pct_all']}%)")
    w("")
    w("  sensitivities (registered)        IS net   PF   |  OOS net    PF")
    for k, lab in (("slip2", "2% slippage per fill"), ("lag1", "one-day delay (fill at t+1)")):
        w(f"    {lab:30s} {fmt(S[k]['IS']['net']):>8s} {S[k]['IS']['pf']:5.2f} | {fmt(S[k]['OOS']['net']):>8s} {S[k]['OOS']['pf']:5.2f}")
    w("")
    w("  YEAR BY YEAR (exit-date years, Rs2L each year on its own, not compounded)")
    w(f"  {'year':6s} {'trades':>6s} {'win%':>6s} {'net Rs':>9s} {'Rs2L ->':>9s} {'months+/traded':>15s} note")
    for row in yr.itertuples():
        per = "IS " if row.year <= "2023" else "OOS"
        w(f"  {row.year:6s} {row.trades:6d} {row.win:6.1f} {fmt(row.net):>9s} {fmt(row.end_value_on_2L):>9s} "
          f"{str(row.months_pos)+'/'+str(row.months_traded):>15s} {per} {row.note}")
    w("  last 3 years (2024-01..2026-09): Rs-87,130 on 51 trades -> the rule would have cost ~44% of Rs2L.")
    w("  OOS failure anatomy: gross Rs-79,608 BEFORE Rs7,525 charges (not a cost problem). Worst month May-2024 Rs-59,728:")
    w("  three narrow condors (7 lots x 25) finished beyond a wing during the election run-up; 2024-06-04 result day hit")
    w("  the spot stop. OOS trade count fell to ~19/yr (gate passed 51 of 142 cycles).")
    w("")
    w("WALK-FORWARD (registered)")
    for row in wfi.itertuples():
        w(f"  IS  [{row.set:7s}] train {row.train:9s} -> {row.test}: eligible {row.n_eligible}, pick {row.pick}, "
          f"test net Rs{fmt(row.test_net)} ({row.test_trades} trades)")
    for row in wfo.itertuples():
        w(f"  OOS train {row.train} -> {row.test}: eligible {row.n_eligible} -> flat (closest: {row.closest_not_eligible})")
    w("  The registered selection rule never finds an eligible NIFTY weekly config, so a walk-forward trader stays flat.")
    w("")
    w("POST-PICK DIAGNOSTICS (grid re-run on OOS after the pick's result was recorded; NOT used for any choice)")
    w(f"  configs with OOS net>0: {int((go.OOS_net>0).sum())}/{len(go)};  corr(IS net, OOS net) = {go[['IS_net','OOS_net']].corr().iloc[0,1]:.2f};"
      f"  median OOS net Rs{fmt(go.OOS_net.median())}")
    best = go.sort_values("OOS_net", ascending=False).head(2)
    for row in best.itertuples():
        w(f"  hindsight best: {row.name:24s} IS {row.IS_trades}tr {row.IS_win}% Rs{fmt(row.IS_net)} (worst IS yr Rs{fmt(row.IS_worst_year)}) | "
          f"OOS {row.OOS_trades}tr {row.OOS_win}% Rs{fmt(row.OOS_net)}")
    w("  -> the only config with a solid OOS (E3|P50, VIX percentile >= 50%) LOST in IS with a Rs-46k 2021; it can only be")
    w("     found with hindsight. At most it is a fresh hypothesis for forward paper-trading, not a validated rule.")
    hw = go[go.IS_win >= 75]
    w(f"  high-win variants (IS win >= 75%, n={len(hw)}): IS win median {hw.IS_win.median()}% -> OOS {hw.OOS_win.median()}%; "
      f"OOS net median Rs{fmt(hw.OOS_net.median())}; positive OOS: {int((hw.OOS_net>0).sum())}")
    w("  e.g. E3|X3|k1.25|w0.5|XP: IS 82.4% wins Rs+9,220 | OOS 84.3% wins Rs-3,339  -> an ~83% win rate that makes nothing.")
    w("  VRP buckets of the UNGATED condor (diag_vrp_buckets.out): no monotonic link between VRP at entry and P&L in either")
    w("  period; in OOS the negative-VRP bucket was the best one. The VRP gate has no reliable value on NIFTY weeklies.")
    w("")
    w("CAPITAL / SIZING (Rs2,00,000)")
    c = r["capital"]
    w("  risk budget Rs20,000 per trade (10% of capital), lots = floor(20000 / max loss per lot), never compounded.")
    w(f"  pick: lots 1-7 (median 3 in 2021-22 at lot 50/75, 5 in 2023, 7 in 2024 at lot 25, 2 in 2025-26 at lot 75/65);")
    w(f"  median max loss Rs{fmt(c['median_max_loss_rs'])}, largest Rs{fmt(c['max_loss_rs_max'])}. One position at a time, no overlaps.")
    w(f"  margin estimate (max loss + 2% of short notional): median Rs{fmt(c['median_margin_est'])}, peak Rs{fmt(c['max_margin_est'])}")
    w("  (2021-07-05: 7 lots x 75 on a 50-pt wing). With the extra 2% expiry-day ELM on short options (from 2024-11-20) the")
    w("  peak estimate is ~Rs2.43L -> a live version would need a margin cap on lots. Narrow wings buy cheap max-loss but")
    w("  large notional; with Rs2L this structure is margin-bound, not risk-bound.")
    w("")
    w("WHAT THIS MEANS FOR THE OWNER")
    w("  * 70% wins is a property of where you put the strikes and when you take profit, not of an edge. The break-even")
    w("    win rate moves up with it (IS): E3|X3 1.25SD+profit-take wins 82.4% but needs 81.1% (avg win Rs1,636 vs avg")
    w("    loss Rs7,018; its worst loss Rs15,235 = 9 average wins); 1.0SD wins 75.3% vs 74.5% needed; the unconditional")
    w("    weekly condor wins 68.6% vs 72.1% needed. High win rate here = thin wins paying for rare full-width losses.")
    w("  * Nothing here beats or complements the two robust pieces already found (monthly momentum rotation; BANKNIFTY")
    w("    monthly VRP condor). Do not add a NIFTY weekly condor book on these rules.")
    w("")
    w("FILES")
    for f in ("prereg.json", "trades.csv", "monthly.csv", "report.txt", "is_grid.csv", "is_all_trades.csv.gz",
              "is_walkforward.csv", "pick.json", "oos_result.json", "wf_oos.csv", "grid_full_oos_postpick.csv",
              "diag_vrp_buckets.out", "run_is.out", "run_oos.out", "run_wf_oos.out",
              "ncore.py", "nengine.py", "run_is.py", "run_oos.py", "run_wf_oos.py", "make_report.py"):
        w(f"  {os.path.join(HERE, f)}")
    w("  (_book_NIFTY.pkl is a regenerable data cache built by ncore.py)")
    with open(os.path.join(HERE, "report.txt"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
