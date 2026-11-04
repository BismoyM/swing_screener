"""make_report.py -- composes report.txt from the saved IS / OOS outputs (no new runs).
ai_assisted: true"""
import json

import pandas as pd

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 200)

pre = json.load(open("prereg.json"))
add = json.load(open("prereg_addendum.json"))
sel = json.load(open("selection.json"))
isr = pd.read_csv("is_results.csv").set_index("config")
oos = pd.read_csv("oos_results.csv").set_index("config")
yr = pd.read_csv("yearly.csv").fillna({"note": ""})
sens = pd.read_csv("sensitivities.csv")
tr_p = pd.read_csv("trades.csv")
started = open("oos_pass.started").read().strip()
P, S2, B = sel["selected"], add["secondary_designation"], pre["baseline_task1"]


def k(x):
    return f"{x/1000:+.1f}k"


def block(df):
    return df.to_string()


L = []
w = L.append
w("=" * 110)
w("ROUND 3 -- VRP-GATED IRON CONDOR ON MONTHLY EXPIRIES (BANKNIFTY; NIFTY sleeve)  --  Rs2,00,000 account")
w("folder: research_lab/round3/banknifty_monthly_condor/     ai_assisted: true")
w("=" * 110)
w("""
VERDICT (plain English)
  * The live paper rule, run on the instrument that exists today (BANKNIFTY monthly expiries only), trades
    about 6 times a year, wins 79% of trades, and over 2021-01..2026-09 turned Rs2L into Rs2L + Rs25.8k
    (about +2.3% a year). It LOST money in 2021-2023 (-Rs6.8k, 73% win) and made Rs32.5k in 2024-26.
    Two of six calendar years were negative (2021, 2023). Its worst month was -Rs33.7k. This is the realistic
    future of the current paper book: a high win rate and very little money.
  * More entries per monthly cycle (at about 28/21/14/7 days to expiry, each VRP-gated) can bring back
    frequency: about 8-20 trades a year instead of ~6. The extra money does not come with them reliably.
    Entries early in the cycle (22-35 days) LOST money on BANKNIFTY in both periods, and at the looser
    3-point gate every multi-entry BANKNIFTY config lost money in-sample (-Rs15k to -Rs61k).
  * The pre-registered pick (NIFTY monthly, early-cycle windows, gate 3 points) did well in-sample:
    +Rs82.0k, 87% win. Out of sample it decayed to +Rs22.6k over 2.7 years (76% win, PF 1.45, max DD
    -Rs29.2k), which is about 4.2% a year on Rs2L. It FAILS my own bar on one criterion: profit
    >= 7% a year, the fixed-deposit level. It passes the other six. Its OOS profit also disappears
    (-Rs12.2k) under the paper engine's sizing rule. It is not robust.
  * Selection did not predict out-of-sample: the rank correlation between IS score and OOS net was
    -0.09 over 40 configs. 2024-26 was a friendly period for selling monthly condors (34 of 40
    configs were profitable, against 17 of 40 in 2021-23). So the OOS profit of the selected config
    is weak evidence of skill.
  * THE TRADE-OFF, PLAINLY: the 73-92% win rate is real and comes almost free with this structure.
    It comes with average losses 2-3x the average win: the strategy needs ~65-75% wins just to break
    even. On Rs2L, only 1-2 condors fit inside the margin, and the money made was about 2-4.5% a year,
    below a fixed deposit. In a bad regime (2021-23) the live rule lost money despite winning 73% of
    trades. Do not add capital to this family on this evidence. Keep the paper book as data
    collection only.
""")

w("-" * 110)
w("1. WHAT WAS TESTED")
w("-" * 110)
w("""  Live rule (vrp_lab/vrp_paper.py): enter only if ATM implied vol of the traded expiry minus 20-day realized vol
  >= gate (live: 5 vol points); iron condor with shorts nearest spot +/- 1.0 SD and long wings a further 0.5 SD out
  (SD = S x IV x sqrt(DTE/365)); stop when the cost to close >= 3x credit (loss >= 2x credit), checked once a day
  at the close from the day after entry, never on expiry day; otherwise held to expiry and cash-settled at the
  official close (FSP). Only the MONTHLY contract of each month is used in 2021-2024 (weekly era), so the backtest
  sees the contract cycle BANKNIFTY has had since late 2024 (12 monthly expiries a year).
  Entry windows on the front monthly (days to expiry): W1 22-35, W2 15-21, W3 9-14, W4 2-8. Schedules:
    L = live rule today (W4 only, one open condor per index, re-entry while flat)
    A = W1+W2+W3+W4, one entry per window, overlapping;  B = W3+W4 overlapping (late cycle)
    C = W1+W2 overlapping (early cycle);  D = W1..W4 but one open condor per index at a time
  Grid: underlying {BN, NF, BOTH (shared Rs2L margin)} x schedule {L,A,B,C,D} x gate {3,5} x short SD {1.0, 1.25 (BN only)}
  = 40 configs, all pre-registered (prereg.json) before any P&L was computed.

  REALISM
  * EOD settles (settle = close for traded options); every entry leg must pass a no-arbitrage screen and a
    put-call-parity screen (ported from the validated research_lab/vrp_clean_check/vcc_lib.py) and have
    volume >= 50 lots and OI >= 50 lots that day. Stop marks must pass the same price screens.
  * Slippage 1% (base) and 2% of premium on every fill, minimum one tick. Expiry legs settle at FSP intrinsic.
  * Charges: Rs20/order, exchange fee, SEBI fee, stamp duty, GST, option-sale STT (dated 0.05% -> 0.0625% (2023-04)
    -> 0.10% (2024-10) -> 0.15% (2026-04, Budget-2026 rise applied conservatively, not independently verified)),
    and STT on EXERCISED in-the-money long legs at expiry (0.125% of intrinsic; 0.15% from 2026-04). Charges
    averaged ~Rs120-130 per condor.
  * Sizing: target max loss Rs20,000 per entry, never above Rs25,000 (lots reduced, or the entry skipped if one
    lot alone exceeds Rs25k). Margin per condor = worst-side width x units (SPAN proxy, credit not netted) +
    2% of notional exposure margin on EACH short leg. Total margin of open condors <= Rs2,00,000.
  * DATA FIXES (found while building the data layer): (a) NSE re-dated live contracts several times (expiry
    weekday changes 2024-03, 2025-01, 2025-09; holiday shifts e.g. 2023-06-29 -> 06-28); the data shows one
    contract under two labels -- merged; (b) the lot_size column is wrong on some quarterly contracts
    (BANKNIFTY 2023-09/12 show 5 instead of 15; NIFTY quarterlies 2021-2023 show 25 instead of 50) -- repaired;
    (c) expiry settles at FSP; the panel close for 2021-23 is a put-call-parity reconstruction (up to 152 points
    off FSP), so it is used only for spot/RV, as in the validated engine.""")

w("\n" + "-" * 110)
w("2. PROCEDURE / AUDIT TRAIL")
w("-" * 110)
w(f"""  prereg.json written {pre['written_at']} (code hashes inside) after structural checks only (gate frequency,
  widths, credits, margin, liquidity; explore_structure.out) and a no-outcome smoke test (smoke_test.out).
  IS run (run_is.out): 40 configs x 2 slippages on 2021-01-01..2023-12-29, no 2024+ data loaded.
  Selection rule -> {P} ({sel['note']}; {sel['n_eligible']} eligible: {', '.join(r['config'] for r in sel['eligible_ranked'])}).
  prereg_addendum.json written {add['written_at']}, BEFORE the OOS pass: because the rule picked a NIFTY config,
  the only IS-eligible BANKNIFTY config ({S2}) is designated as the secondary.
  ONE out-of-sample pass started {started} (oos_pass.out): all 40 configs + own bar + sensitivities.
  A dry run of the OOS script on IS dates only (dry_*.csv / dry_oos_pass.out) was used to test the code paths first.
  After the OOS pass bmc_engine.py gained one default-OFF diagnostic flag (no_reentry_on_stop_day);
  diag_reentry.py asserts the default still reproduces the stored IS results exactly.""")

w("\n" + "-" * 110)
w(f"3. TASK (1): THE LIVE RULE ON MONTHLY EXPIRIES ONLY  [{B}]  2021-01..2026-09")
w("-" * 110)
yb = yr[yr.config == B][["year", "trades", "win", "net", "end_value_on_2L", "worst_month", "worst_trade", "note"]]
w(yb.to_string(index=False))
w(f"""  IS 2021-23 : {int(isr.loc[B,'trades'])} trades, win {isr.loc[B,'win']}%, PF {isr.loc[B,'pf']}, net {k(isr.loc[B,'net'])}, max DD {k(isr.loc[B,'max_dd'])}
  OOS 2024-26: {int(oos.loc[B,'trades'])} trades, win {oos.loc[B,'win']}%, PF {oos.loc[B,'pf']}, net {k(oos.loc[B,'net'])}, max DD {k(oos.loc[B,'max_dd'])}
  Full: 34 trades, 79.4% win, PF 1.27, +Rs25.8k on Rs2L in 5.7 years, max DD -Rs49.1k, worst month -Rs33.7k,
  worst trade -Rs20.8k (full-width loss at expiry). Avg win Rs4.5k vs avg loss Rs13.9k -> break-even win rate ~75%.
  Entry one day later (t+1): IS -Rs38.2k, OOS +Rs17.1k -- the short-DTE entries depend on same-day timing,
  as the weekly-era clean check already found.
  Compare the weekly-era result (109 trades, every year positive): monthly-only leaves ~6 trades a year and
  yearly P&L of roughly +/-Rs10-15k.
  Live-timing check (post-hoc, diag_reentry.out): the backtest, like the validated engine, lets the live rule
  re-open on the day a stop closed it; the live engine cannot (its stop check runs at 15:25, after the entry
  window). Blocking that changes one IS trade: IS -Rs2.6k instead of -Rs6.8k (still negative); OOS unchanged.""")

w("\n" + "-" * 110)
w("4. TASK (2): RESTORING FREQUENCY -- BANKNIFTY SCHEDULES (1% slippage, Rs at the Rs2L sizing)")
w("-" * 110)
bn = [c for c in isr.index if c.startswith("BN-")]
t = pd.DataFrame({
    "IS_tr": isr.loc[bn, "trades"], "IS_win": isr.loc[bn, "win"], "IS_net": isr.loc[bn, "net"], "IS_dd": isr.loc[bn, "max_dd"],
    "OOS_tr": oos.loc[bn, "trades"], "OOS_win": oos.loc[bn, "win"], "OOS_net": oos.loc[bn, "net"], "OOS_dd": oos.loc[bn, "max_dd"],
    "OOS_2024": oos.loc[bn, "net_2024"], "OOS_2025": oos.loc[bn, "net_2025"], "OOS_2026": oos.loc[bn, "net_2026"]})
t["FULL_net"] = t.IS_net + t.OOS_net
t["tr_per_yr"] = ((t.IS_tr + t.OOS_tr) / 5.63).round(1)
w(t.round(1).to_string())
w("""  Reading: at the live 5-point gate the multi-entry schedules A/B/D add 25-90% more trades and were positive in
  both periods (full +Rs48k to +Rs56k = 4-5% a year), with drawdowns of -Rs12k to -Rs44k. At the 3-point
  gate the same schedules lost Rs55-61k in 2021-23 and made Rs34-67k in 2024-26: the extra trades are a bet on
  the regime, not an edge. The wider 1.25 SD shorts raised the win rate a little and lowered profit.
  BN-A-g5-s1 by window (IS / OOS net): W1 -12.7k / -23.7k, W2 +9.3k / -7.3k, W3 -0.5k / +23.1k, W4 +33.1k / +27.3k
  -> the early-cycle BANKNIFTY entries lose; the late-cycle (2-14 DTE) entries carry the result.""")

w("\n" + "-" * 110)
w("5. TASK (3): NIFTY MONTHLY SLEEVE AND THE COMBINED BOOK (1% slippage)")
w("-" * 110)
oth = [c for c in isr.index if not c.startswith("BN-")]
t2 = pd.DataFrame({
    "IS_tr": isr.loc[oth, "trades"], "IS_win": isr.loc[oth, "win"], "IS_net": isr.loc[oth, "net"], "IS_dd": isr.loc[oth, "max_dd"],
    "OOS_tr": oos.loc[oth, "trades"], "OOS_win": oos.loc[oth, "win"], "OOS_net": oos.loc[oth, "net"], "OOS_dd": oos.loc[oth, "max_dd"],
    "OOS_2024": oos.loc[oth, "net_2024"], "OOS_2025": oos.loc[oth, "net_2025"], "OOS_2026": oos.loc[oth, "net_2026"]})
t2["FULL_net"] = t2.IS_net + t2.OOS_net
w(t2.round(1).to_string())
w("""  NIFTY early-cycle entries (W1) were positive in both periods while NIFTY W4 entries lost in both
  (NF-A-g3: W1 +28.1k / +25.4k, W4 -29.7k / -20.3k) -- the opposite of BANKNIFTY. This window pattern is a
  POST-HOC observation, not a validated rule (see section 9).""")

w("\n" + "-" * 110)
w(f"6. THE SELECTED CONFIG  [{P}]  (pre-registered rule)  and the BANKNIFTY secondary [{S2}]")
w("-" * 110)
w(f"""  {P}: NIFTY monthly; entries in W1 (22-35 DTE) and W2 (15-21 DTE), at most one per window, overlapping allowed;
  gate ATM IV - RV20 >= 3 vol points; shorts 1.0 SD, wings +0.5 SD; stop at loss 2x credit (close, from day+1);
  hold to monthly expiry; size Rs20k target / Rs25k cap max loss; margin cap Rs2L.""")
for c in (P, S2):
    w(f"\n  {c}")
    w(f"    IS : {int(isr.loc[c,'trades'])} trades, win {isr.loc[c,'win']}%, PF {isr.loc[c,'pf']}, net {k(isr.loc[c,'net'])} "
      f"(2% slip {k(isr.loc[c,'net_2pct'])}), max DD {k(isr.loc[c,'max_dd'])}, worst month {k(isr.loc[c,'worst_month'])}, "
      f"worst trade {k(isr.loc[c,'worst_trade'])}, positive months {isr.loc[c,'months_pos_pct']}% of active")
    w(f"    OOS: {int(oos.loc[c,'trades'])} trades, win {oos.loc[c,'win']}%, PF {oos.loc[c,'pf']}, net {k(oos.loc[c,'net'])} "
      f"(2% slip {k(oos.loc[c,'net_2pct'])}), max DD {k(oos.loc[c,'max_dd'])}, worst month {k(oos.loc[c,'worst_month'])}, "
      f"worst trade {k(oos.loc[c,'worst_trade'])}, positive months {oos.loc[c,'months_pos_pct']}% of active "
      f"({oos.loc[c,'months_pos_all_pct']}% of all 33 months)")
    w(yr[yr.config == c][["year", "trades", "win", "net", "end_value_on_2L", "pos_months", "neg_months", "worst_month",
                          "worst_trade", "note"]].to_string(index=False))
w("""
  OWN BAR (pre-registered, OOS 2024-01..2026-09-18):
                                         NF-C-g3-s1   BN-A-g5-s1   BN-L-g5-s1 (baseline)
    B1 net > 0 at 2% slippage               ok           ok           ok
    B2 win rate >= 65%                      ok           ok           ok
    B3 profit factor >= 1.3                 ok           ok           ok
    B4 every OOS calendar year >= 0         ok           NO (2025)    ok
    B5 max drawdown no worse than -Rs40k    ok           NO           ok
    B6 >= 20 trades                         ok           ok           NO (12)
    B7 net >= 7% of Rs2L a year             NO (4.2%)    NO (3.6%)    NO (6.0%)
    RESULT                                  FAIL         FAIL         FAIL
  Note: the 1% / 2% slippage results are path-dependent (credit -> lots -> margin -> which later entries fit),
  so 2% can occasionally print slightly higher than 1% (NF-C-g3-s1 OOS: +22.6k at 1%, +23.6k at 2%).""")

w("\n" + "-" * 110)
w("7. SENSITIVITIES (pre-registered; not used for selection)")
w("-" * 110)
pv = sens.pivot_table(index=["config", "variant"], columns="split", values=["trades", "win", "net", "max_dd", "worst_trade"])
pv = pv.reindex(columns=["IS", "OOS"], level=1)
w(pv.round(1).to_string())
w("""  * t+1 entry: the selected NIFTY early-cycle config holds up (OOS +40.6k); the BANKNIFTY configs do not
    (baseline IS -38.2k; BN-A-g5 roughly flat) -- short-DTE entries live on same-day timing.
  * one-leg exposure margin (lighter margin, more overlap): no improvement anywhere; BN-A-g5 gets worse
    (more simultaneous condors in the same expiry = more correlated losses; worst month -49.2k IS).
  * paper-engine sizing (Rs15k, always at least one lot, no cap): the selected config's OOS profit turns into
    -12.2k and BN-A-g5's into -23.7k. Under the base rule, gate-passing NIFTY signals were skipped on 7 OOS days
    because one lot (75 units in 2025) already exceeded the Rs25k cap; the paper rule takes them (and sizes
    every trade differently) and the OOS result flips to -12.2k. It hangs on which handful of trades get
    taken -> fragile.""")

w("\n" + "-" * 110)
w("8. ALL 40 CONFIGS (1% slippage; IS = 2021-01..2023-12, OOS = 2024-01..2026-09-18)")
w("-" * 110)
allt = pd.DataFrame({
    "IS_elig": isr["eligible"], "IS_score": isr["score"].round(2), "IS_tr": isr["trades"], "IS_win": isr["win"],
    "IS_pf": isr["pf"], "IS_net": isr["net"], "IS_net2%": isr["net_2pct"], "IS_dd": isr["max_dd"],
    "OOS_tr": oos["trades"], "OOS_win": oos["win"], "OOS_pf": oos["pf"], "OOS_net": oos["net"],
    "OOS_net2%": oos["net_2pct"], "OOS_dd": oos["max_dd"], "OOS_wm": oos["worst_month"]})
w(allt.to_string())
w("""  IS net > 0: 17 / 40 configs.  OOS net > 0: 34 / 40.  Spearman(IS score, OOS net) = -0.09.
  Mean config net by gate: 3 pts IS -32.9k / OOS +30.1k;  5 pts IS +16.6k / OOS +16.2k (the live 5-point gate
  is the one setting that behaved the same in both periods).
  Annualised OOS net over the 40 configs: median 3.5% of Rs2L a year, mean 4.3%, best 17.1% (BOTH-D-g3-s1,
  which lost -31.6k in-sample).""")

w("\n" + "-" * 110)
w("9. POST-HOC OBSERVATIONS (not pre-registered, not validated -- hypotheses for paper trading only)")
w("-" * 110)
w("""  * Days-to-expiry matters in opposite directions on the two indices, and the same way in both periods:
    BANKNIFTY late-cycle entries (W3/W4, 2-14 DTE) were the positive part, early-cycle (W1) negative;
    NIFTY early-cycle entries (W1) were positive, NIFTY W4 negative. A BANKNIFTY-W3/W4 + NIFTY-W1 book was
    never tested as such and would need fresh data (paper) before any capital.
  * The 5-point gate (the live value) looked stable across regimes; the 3-point gate did not.""")

w("\n" + "-" * 110)
w("10. CAPITAL / MARGIN NOTE (Rs2L)")
w("-" * 110)
w("""  Margin per condor (assumption): worst-side width x units + 2% exposure on each short leg. A 1-lot monthly
  condor needs ~Rs80-110k in 2025-26 (BANKNIFTY lot 30-35 at ~55-60k: ~Rs86-106k; NIFTY lot 65-75 at ~24-26k:
  ~Rs76-103k) and ~Rs30-66k in 2021-24 (smaller lots). So Rs2L holds 1-2 condors at a time today.
  Selected config: 1-3 lots per entry (median max loss Rs20.1k, never above Rs25.0k), median margin Rs81k,
  peak margin Rs199k IS / Rs187k OOS, at most 2 open condors. Baseline: 1-5 lots (short-DTE condors are narrow),
  median margin Rs107k, 1 open condor. If the exposure margin is really charged on one leg only, more overlap
  fits but did not help (section 7). On expiry day NSE adds 2% ELM on short options -- not modelled.""")

w("\n" + "-" * 110)
w("11. CAVEATS")
w("-" * 110)
w("""  * EOD data only: entries at the settle (last-30-min VWAP), stops at the close; intraday spikes that would
    have hit a stop and reversed are invisible, as are gap-through-stop fills beyond the next close.
  * 2021-23 spot/RV come from a put-call-parity reconstructed close (noisier RV, fewer clean gate signals).
  * Settles of strikes with little volume can be stale even after the no-arb / parity screens; the
    50-lot volume / OI floor removes most of this (min leg volume in the selected config's trades: 61 lots).
  * Trade counts are small (selected config: 21 OOS trades); a few trades move the result (section 7).
  * Positions open at the data end (2026-09-18) were closed at that day's marks (2 trades, -2.1k net).""")

w("\n" + "-" * 110)
w("12. FILES (all in this folder)")
w("-" * 110)
w("""  prereg.json, prereg_addendum.json, selection.json   pre-registration, pre-OOS designation, IS selection
  trades.csv            selected config NF-C-g3-s1, IS+OOS, 1% slippage (entry_date, exit_date, lots, net Rs, reason, ...)
  trades_secondary.csv  BN-A-g5-s1;  trades_baseline.csv  BN-L-g5-s1 (live rule on monthly expiries)
  trades_all_configs.csv  every trade of every config, IS and OOS, 1% and 2% slippage
  monthly.csv / yearly.csv   monthly and calendar-year P&L of the three key configs
  is_results.csv, oos_results.csv, sensitivities.csv, run_is.out, oos_pass.out, diagnostics.out, diag_reentry.out
  code: bmc_lib.py (data, cleaning, costs), bmc_engine.py (engine, stats), configs.py, write_prereg.py,
        run_is.py, oos_pass.py, make_report.py, diag_reentry.py; checks: check_data.py, explore_structure.py,
        smoke_test.py (outputs *.out)""")
open("report.txt", "w").write("\n".join(L) + "\n")
print("report.txt written,", len(L), "blocks")
